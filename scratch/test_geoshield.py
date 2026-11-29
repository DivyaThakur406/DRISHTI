"""GEOSHIELD End-to-End Verification Test Suite
Tests:
1. Strict Role-less Authentication (User true role extracted from SQLite DB)
2. Brute-Force Rate Limiting (Lockout after 5 failed attempts)
3. Password Reset Workflow (Token issuance and secure password update)
4. Multi-Source Ingestion Pipeline (Open-Meteo, IMD/GSI Baselines, USGS Seismic Feed)
5. Machine Learning Landslide Prediction & Explainability
6. Incident Lifecycle, Resource Allocation, and Immutable Audit Trails
"""
import os
import sys

os.environ["LOKY_MAX_CPU_COUNT"] = "4"

# Ensure workspace root is in sys.path
workspace_dir = r"c:\Users\dt588\OneDrive\Desktop\DRISHTI"
if workspace_dir not in sys.path:
    sys.path.insert(0, workspace_dir)

from api_client import api_client
from backend.services.ingestion import (
    ingest_all_monitoring_hubs,
    ingest_live_seismic_feed,
    get_ingestion_pipeline_health
)
from backend.ml.ml_predictor import predict_landslide_risk
from backend.services.nlp_analyzer import analyze_incident


def test_authentication_and_roles():
    print("--> 1. Testing Role-less Authentication & Role Resolution from DB...")
    
    # Administrator login without role input
    admin_auth = api_client.login("admin", "1234")
    assert admin_auth is not None, "Admin login failed"
    assert admin_auth["user"]["role"] == "Administrator", f"Expected Administrator, got {admin_auth['user']['role']}"
    print(f"    ✓ Admin authenticated successfully with resolved role: {admin_auth['user']['role']}")

    # Responder login without role input
    resp_auth = api_client.login("responder", "1234")
    assert resp_auth is not None, "Responder login failed"
    assert resp_auth["user"]["role"] == "Emergency Responder", f"Expected Emergency Responder, got {resp_auth['user']['role']}"
    print(f"    ✓ Responder authenticated successfully with resolved role: {resp_auth['user']['role']}")

    # Citizen login without role input
    cit_auth = api_client.login("citizen", "1234")
    assert cit_auth is not None, "Citizen login failed"
    assert cit_auth["user"]["role"] == "Citizen", f"Expected Citizen, got {cit_auth['user']['role']}"
    print(f"    ✓ Citizen authenticated successfully with resolved role: {cit_auth['user']['role']}")


def test_rate_limiting():
    print("\n--> 2. Testing Brute-Force Rate Limiting...")
    dummy_user = "brute_test_user"
    
    # 5 failed attempts
    for i in range(1, 6):
        res = api_client.login(dummy_user, "WrongPassword")
        assert res.get("success") is False, f"Expected failed login on attempt {i}"
    
    # 6th attempt must trigger rate limit
    lockout_attempt = api_client.login(dummy_user, "WrongPassword")
    assert lockout_attempt.get("success") is False
    assert "Security Lockout" in lockout_attempt.get("error", "")

    from backend.security import is_rate_limited
    locked, remaining_mins = is_rate_limited(dummy_user)
    assert locked, "Expected brute_test_user to be locked out after 5 failed attempts"
    print(f"    ✓ Rate limiting verified: Account successfully locked out for {remaining_mins} minutes")


def test_password_reset_workflow():
    print("\n--> 3. Testing Self-Service Password Reset Workflow...")
    # Request reset token for citizen
    forgot_res = api_client.forgot_password("citizen")
    assert forgot_res.get("success"), f"Forgot password failed: {forgot_res}"
    token = forgot_res.get("reset_token")
    assert token, "Reset token was not returned"
    print("    ✓ Reset token generated successfully")

    # Reset password with token
    new_pw = "GeoshieldResetPass#2026"
    reset_res = api_client.reset_password(token, new_pw)
    assert reset_res.get("success"), f"Password reset failed: {reset_res}"
    print("    ✓ Password successfully reset")

    # Authenticate with new password
    auth_new = api_client.login("citizen", new_pw)
    assert auth_new.get("success") is True, f"Failed to authenticate with new password: {auth_new}"
    print("    ✓ Authenticated successfully with new password")

    # Restore password back to 1234 for consistency
    forgot_res2 = api_client.forgot_password("citizen")
    reset_res2 = api_client.reset_password(forgot_res2["reset_token"], "1234")
    assert reset_res2.get("success"), "Failed to restore password"
    auth_restored = api_client.login("citizen", "1234")
    assert auth_restored.get("success") is True, "Failed to authenticate with restored password"
    print("    ✓ Password restored to baseline test passphrase")


def test_ingestion_pipeline():
    print("\n--> 4. Testing Multi-Source Environmental & Disaster Ingestion Pipeline...")
    hubs = ingest_all_monitoring_hubs()
    assert len(hubs) == 8, f"Expected 8 monitoring hubs, got {len(hubs)}"
    
    for hub in hubs:
        reg = hub["region"]
        coords = hub["coordinates"]
        metrics = hub["metrics"]
        assert 15.0 <= coords["latitude"] <= 38.0, f"Invalid latitude for {reg}"
        assert 68.0 <= coords["longitude"] <= 98.0, f"Invalid longitude for {reg}"
        assert "rainfall_24h_mm" in metrics, f"Missing rainfall metric for {reg}"
        assert "soil_moisture_pct" in metrics, f"Missing soil moisture for {reg}"
        assert hub.get("provenance_badge"), f"Missing provenance badge for {reg}"
    print(f"    ✓ Monitored all {len(hubs)} Himalayan & Northeast hubs successfully with physical telemetry")

    # Seismic feed
    seismic_events = ingest_live_seismic_feed(min_magnitude=3.0)
    assert len(seismic_events) >= 1, "Expected at least 1 seismic event"
    print(f"    ✓ Ingested {len(seismic_events)} seismic events from USGS / Himalayan Tectonic Feed")

    # Pipeline health
    health = get_ingestion_pipeline_health()
    assert health["status"] == "OPERATIONAL"
    print(f"    ✓ Ingestion pipeline health check passed: {health['status']}")


def test_ml_prediction_and_nlp():
    print("\n--> 5. Testing Machine Learning Engine & AI Incident NLP...")
    pred = predict_landslide_risk(
        rainfall=75.0,
        soil_moisture=72.0,
        slope=42.0,
        elevation=1600.0,
        vegetation_loss=38.0,
        terrain_instability=65.0,
        soil_composition=60.0
    )
    assert 0.0 <= pred["risk_score"] <= 100.0, f"Invalid risk score {pred['risk_score']}"
    assert pred["risk_level"] in ["LOW", "MODERATE", "HIGH", "CRITICAL"], f"Invalid risk level {pred['risk_level']}"
    assert "preventive_actions" in pred, "Missing preventive actions"
    print(f"    ✓ Landslide risk predicted: {pred['risk_score']}/100 ({pred['risk_level']})")

    # NLP incident analyzer with context & negation
    nlp_res = analyze_incident("Severe landslide near Gangtok highway. Road blocked, but no people are trapped.")
    assert nlp_res["trapped_negated"] is True, "Negation failed: 'no people are trapped' was not recognized as negated"
    assert "Gangtok" in nlp_res["location"] or "gangtok" in str(nlp_res["location"]).lower(), "Failed to extract location Gangtok"
    print(f"    ✓ NLP Context & Negation Analyzer verified: Negation correctly identified ({nlp_res['trapped_negated']})")


def test_incident_lifecycle_and_dispatch():
    print("\n--> 6. Testing Persistent Incident Lifecycle, Resource Allocation & Audit Trail...")
    # Create incident
    inc_data = {
        "title": "Automated Test Landslide Sector Alpha",
        "description": "Debris fall blocking arterial highway. Rapid response needed.",
        "incident_type": "Landslide",
        "severity": "HIGH",
        "latitude": 27.3389,
        "longitude": 88.6065,
        "affected_count": 25,
        "reporter_name": "GEOSHIELD Test Suite",
        "reporter_role": "Emergency Responder"
    }
    created = api_client.create_incident(inc_data)
    assert created is not None, "Failed to create incident"
    inc_id = created.get("id") or created.get("db_id")
    print(f"    ✓ Persistent incident created with DB ID: {inc_id}")

    # Corroborate incident
    corr_res = api_client.verify_incident(inc_id, "CORROBORATED", "TestResponder", "Citizen photo corroborated")
    assert corr_res is not None, "Failed to corroborate incident"
    print("    ✓ Incident corroborated with responder field note")

    # Verify incident
    ver_res = api_client.verify_incident(inc_id, "VERIFIED", "TestSupervisor", "Verified by geotechnical officer")
    assert ver_res is not None, "Failed to verify incident"
    print("    ✓ Incident promoted to VERIFIED status")

    # Dispatch resource
    resources = api_client.get_resources()
    assert len(resources) > 0, "No resources found in database"
    res_to_alloc = resources[0]
    disp_res = api_client.dispatch_resource(
        resource_id=res_to_alloc["id"],
        incident_id=inc_id,
        notes="High-priority rapid dispatch from Gangtok HQ"
    )
    assert disp_res.get("success") or "Successfully dispatched" in str(disp_res), f"Failed to dispatch: {disp_res}"
    print(f"    ✓ Emergency resource '{res_to_alloc['name']}' dispatched to incident")

    # Check immutable audit logs
    audit_logs = api_client.get_audit_logs(inc_id)
    assert len(audit_logs) >= 3, f"Expected at least 3 audit logs, got {len(audit_logs)}"
    print(f"    ✓ Verified {len(audit_logs)} immutable audit log entries recorded for this lifecycle")


if __name__ == "__main__":
    print("============================================================")
    print("   GEOSHIELD E2E INTEGRATION & VERIFICATION TEST SUITE      ")
    print("============================================================")
    test_authentication_and_roles()
    test_rate_limiting()
    test_password_reset_workflow()
    test_ingestion_pipeline()
    test_ml_prediction_and_nlp()
    test_incident_lifecycle_and_dispatch()
    print("\n============================================================")
    print("   ALL GEOSHIELD TEST SUITES PASSED CLEANLY (CODE 0)!      ")
    print("============================================================")
