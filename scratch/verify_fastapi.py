import sys
import os
import tempfile
import shutil

# Ensure workspace root is on PYTHONPATH
workspace_dir = r"c:\Users\dt588\OneDrive\Desktop\DRISHTI"
if workspace_dir not in sys.path:
    sys.path.insert(0, workspace_dir)

os.environ["LOKY_MAX_CPU_COUNT"] = "4"

# Use an isolated temporary SQLite database so existing drishti.db records are never touched
_temp_dir = tempfile.mkdtemp(prefix="geoshield_test_db_")
_isolated_db_path = os.path.join(_temp_dir, "test_drishti_isolated.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_isolated_db_path}"
os.environ["APP_ENV"] = "development"
os.environ["DEV_ADMIN_PASSWORD"] = "TestDevAdmin#2026!"

print(f"Using isolated test database: {_isolated_db_path}", flush=True)
print("Importing local FastAPI app...", flush=True)

from fastapi.testclient import TestClient
from backend.main import app


def sanitize_body(body):
    """Redact sensitive tokens/secrets before printing."""
    if isinstance(body, dict):
        sanitized = {}
        for k, v in body.items():
            if k in ("access_token", "token", "password", "password_hash", "secret", "reset_token"):
                sanitized[k] = "<REDACTED>"
            else:
                sanitized[k] = sanitize_body(v)
        return sanitized
    if isinstance(body, list):
        return [sanitize_body(item) for item in body]
    return body


def print_result(name, resp, expected_statuses=(200, 201)):
    status = resp.status_code
    try:
        body = sanitize_body(resp.json())
    except Exception:
        body = resp.text
    outcome = "PASS" if status in expected_statuses else "FAIL"
    print(f"{name}: {outcome} (status={status})", flush=True)
    print(f"Response body: {str(body)[:500]}\n", flush=True)
    return outcome, status, body


def main():
    results = {}
    try:
        with TestClient(app) as client:
            print("TestClient lifespan started (isolated DB initialized & seeded).", flush=True)

            # 1. Health
            print("-> GET /health", flush=True)
            resp = client.get("/health", timeout=10)
            results["health"] = print_result("Health endpoint", resp)

            # 2. Authentication (valid dev/test admin credential from env)
            print("-> POST /auth/login (valid dev/test admin)", flush=True)
            resp = client.post(
                "/auth/login",
                json={"username": "admin", "password": os.environ["DEV_ADMIN_PASSWORD"]},
                timeout=10,
            )
            results["auth_valid"] = print_result("Auth login (valid)", resp)
            token = resp.json().get("access_token") if resp.status_code == 200 else None

            if token:
                headers = {"Authorization": f"Bearer {token}"}
                # 2b. Privileged endpoint blocked before password change
                print("-> GET /auth/users (blocked before password change)", flush=True)
                resp_blk = client.get("/auth/users", headers=headers, timeout=10)
                results["auth_forced_change_block"] = print_result(
                    "Forced password change guard", resp_blk, expected_statuses=(403,)
                )

                # 2c. Change password
                print("-> POST /auth/change-password", flush=True)
                resp_chg = client.post(
                    "/auth/change-password",
                    headers=headers,
                    json={
                        "current_password": os.environ["DEV_ADMIN_PASSWORD"],
                        "new_password": "RotatedAdmin#2026!",
                    },
                    timeout=10,
                )
                results["auth_change_password"] = print_result("Change password", resp_chg)

                # 2d. Privileged endpoint allowed after password change
                print("-> GET /auth/users (allowed after password change)", flush=True)
                resp_usr = client.get("/auth/users", headers=headers, timeout=10)
                results["auth_users_after_change"] = print_result("Admin users list", resp_usr)

                # 2e. Logout revokes token
                print("-> POST /auth/logout", flush=True)
                resp_out = client.post("/auth/logout", headers=headers, timeout=10)
                results["auth_logout"] = print_result("Auth logout", resp_out)

                print("-> GET /auth/users (revoked token check)", flush=True)
                resp_rev = client.get("/auth/users", headers=headers, timeout=10)
                results["auth_revoked_token"] = print_result(
                    "Revoked token rejected", resp_rev, expected_statuses=(401,)
                )

            # 3. Authentication (invalid)
            print("-> POST /auth/login (invalid)", flush=True)
            resp = client.post(
                "/auth/login",
                json={"username": "admin", "password": "invalid_password_check"},
                timeout=10,
            )
            results["auth_invalid"] = print_result(
                "Auth login (invalid)", resp, expected_statuses=(401,)
            )

            # 4. Setup status
            print("-> GET /auth/setup-status", flush=True)
            resp = client.get("/auth/setup-status", timeout=10)
            results["setup_status"] = print_result("Setup status", resp)

            # 5. Risk prediction (sample payload)
            print("-> POST /risk/predict", flush=True)
            payload = {
                "rainfall": 85.0,
                "soil_moisture": 78.0,
                "slope": 48.0,
                "elevation": 1650.0,
                "vegetation_loss": 40.0,
                "terrain_instability": 75.0,
                "soil_composition": 60.0,
            }
            resp = client.post("/risk/predict", json=payload, timeout=10)
            results["risk"] = print_result("Risk prediction", resp)

            # 6. Incident creation (writes only to isolated temp DB)
            print("-> POST /incidents/", flush=True)
            inc_payload = {
                "title": "Test incident",
                "description": "Verification test payload",
                "disaster_type": "Landslide",
                "location": "Test Sector",
                "latitude": 0.0,
                "longitude": 0.0,
                "severity": "HIGH",
                "affected_people": 1,
                "reporter_name": "Tester",
                "reporter_role": "Emergency Responder",
            }
            resp = client.post("/incidents/", json=inc_payload, timeout=10)
            inc_result = print_result("Incident creation", resp)
            results["incident_create"] = inc_result

            if resp.status_code in (200, 201):
                inc_id = resp.json().get("id")
                # 7. Incident retrieval (list)
                print("-> GET /incidents/", flush=True)
                resp = client.get("/incidents/", timeout=10)
                results["incident_list"] = print_result("Incident list", resp)
                # 8. Incident analysis
                print(f"-> POST /incidents/{inc_id}/analyze", flush=True)
                resp = client.post(f"/incidents/{inc_id}/analyze", timeout=10)
                results["incident_analyze"] = print_result("Incident analysis", resp)
            else:
                results["incident_list"] = ("SKIPPED", None, None)
                results["incident_analyze"] = ("SKIPPED", None, None)

        print("--- SUMMARY ---", flush=True)
        for step, (outcome, status, _) in results.items():
            print(f"{step}: {outcome} (status={status})", flush=True)
    finally:
        shutil.rmtree(_temp_dir, ignore_errors=True)
        print("Cleaned up isolated test database directory.", flush=True)


if __name__ == "__main__":
    main()
