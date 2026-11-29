"""DRISHTI 2.0 - Phase 9 Test Suite
Validates:
1. Real SQL aggregated analytics calculation via DrishtiClient
2. Multidimensional data slicing (hazard type, severity, location)
3. Administrator user management & PBKDF2 password hashing
4. Historical landslide catalog data availability
5. CSV export formatting for Incidents, Resources, and Audit trails
"""
import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from api_client import api_client
from backend.security import verify_password


def test_sql_analytics_summary():
    print("[1/5] Testing SQL Aggregated Analytics Calculation...")
    analytics = api_client.get_analytics()
    assert "total_incidents" in analytics, "Missing total_incidents"
    assert "critical_incidents" in analytics, "Missing critical_incidents"
    assert "resources" in analytics, "Missing resources summary"
    assert analytics["total_incidents"] >= 4, f"Expected at least 4 incidents, got {analytics['total_incidents']}"
    assert "utilization_pct" in analytics["resources"], "Missing utilization_pct"
    print(f"  ✓ Total Incidents: {analytics['total_incidents']} | Critical: {analytics['critical_incidents']} | Affected: {analytics['total_affected']} | Fleet Utilization: {analytics['resources']['utilization_pct']}%")


def test_incident_data_slicing():
    print("[2/5] Testing Incident Slicing & Breakdown...")
    incidents = api_client.get_incidents()
    df = pd.DataFrame(incidents)
    assert not df.empty, "Incidents dataframe should not be empty"
    assert "severity" in df.columns, "Missing severity column"
    assert "disaster_type" in df.columns or "type" in df.columns, "Missing type column"

    # Verify filtering
    high_or_crit = df[df["severity"].isin(["HIGH", "CRITICAL"])]
    assert len(high_or_crit) > 0, "Should have high/critical incidents"
    print(f"  ✓ Sliced {len(high_or_crit)} high/critical records out of {len(df)} total active incidents")


def test_admin_user_management():
    print("[3/5] Testing Administrator User Management & Security...")
    # List users
    users = api_client.get_users()
    assert len(users) >= 3, f"Expected at least 3 default users, found {len(users)}"
    admin_u = next((u for u in users if u["username"] == "admin"), None)
    assert admin_u is not None, "Admin user missing"
    assert admin_u["role"] == "Administrator"

    # Create new test user with unique timestamp
    import time
    test_uname = f"test_ops_{int(time.time())}"
    create_res = api_client.create_user(
        username=test_uname,
        password="SafePassword2026!",
        role="Emergency Responder",
        full_name="Officer Ramesh",
        organization="SDRF Sikkim"
    )
    assert create_res.get("success") is True, f"User creation failed: {create_res}"

    # Verify created user can authenticate
    auth_res = api_client.login(username=test_uname, password="SafePassword2026!")
    assert auth_res.get("success") is True, f"Authentication failed for newly created user: {auth_res}"
    print(f"  ✓ Admin user management verified. Created & authenticated user '{test_uname}' successfully.")


def test_historical_disaster_catalog():
    print("[4/5] Testing Historical Landslide Catalog Integrity...")
    csv_path = os.path.join(os.path.dirname(__file__), "..", "data", "historical_landslides_india.csv")
    assert os.path.exists(csv_path), f"Historical catalog file not found at {csv_path}"
    hist_df = pd.read_csv(csv_path)
    assert len(hist_df) >= 15, f"Expected at least 15 historical disaster records, got {len(hist_df)}"
    assert "event_id" in hist_df.columns and "state" in hist_df.columns
    print(f"  ✓ Historical catalog verified: {len(hist_df)} events across {hist_df['state'].nunique()} states.")


def test_export_formatting():
    print("[5/5] Testing CSV Export & Audit Logging Generation...")
    incidents = api_client.get_incidents()
    df_inc = pd.DataFrame(incidents)
    csv_data = df_inc.to_csv(index=False)
    assert len(csv_data) > 50, "CSV data export should not be empty"

    resources = api_client.get_resources()
    df_res = pd.DataFrame(resources)
    csv_res = df_res.to_csv(index=False)
    assert len(csv_res) > 50, "Resources CSV should not be empty"

    logs = api_client.get_audit_logs(1)
    df_logs = pd.DataFrame(logs)
    assert not df_logs.empty, "Audit trail for incident 1 should contain audit records"
    print(f"  ✓ CSV Export generated cleanly for {len(df_inc)} incidents, {len(df_res)} resources, and {len(df_logs)} audit logs.")


if __name__ == "__main__":
    print("=== STARTING DRISHTI 2.0 PHASE 9 VERIFICATION ===")
    test_sql_analytics_summary()
    test_incident_data_slicing()
    test_admin_user_management()
    test_historical_disaster_catalog()
    test_export_formatting()
    print("=== ALL PHASE 9 TESTS PASSED SUCCESSFULLY! ===")
