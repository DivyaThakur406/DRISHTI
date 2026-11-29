"""DRISHTI 2.0 - Phase 8 Test Suite
Validates:
1. Multi-disaster hazard profiles for all 5 hazards (Landslide, Flood, Earthquake, Cyclone, Forest Fire)
2. Cascading domino chain logic and secondary threat forecasting
3. Automated early warning escalation matrix (LOW, MODERATE, HIGH, CRITICAL)
4. Supervisor human authorization gate for CRITICAL broadcasts
5. Responder acknowledgement workflow & persistent database sync
"""
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.services.multi_disaster import (
    HAZARD_PROFILES,
    CASCADING_CHAINS,
    analyze_cascading_disaster,
    evaluate_early_warning_rules
)
from api_client import api_client


def test_hazard_profiles_coverage():
    print("[1/5] Testing Multi-Disaster Hazard Profiles Coverage...")
    expected_hazards = ["Landslide", "Flood", "Earthquake", "Cyclone", "Forest Fire"]
    for h in expected_hazards:
        assert h in HAZARD_PROFILES, f"Missing hazard profile: {h}"
        prof = HAZARD_PROFILES[h]
        assert "icon" in prof and "primary_triggers" in prof and "critical_regions" in prof
        assert len(prof["primary_triggers"]) > 0
        assert len(prof["critical_regions"]) > 0
    print(f"  ✓ Verified all 5 hazard profiles: {', '.join(expected_hazards)}")


def test_cascading_disaster_chains():
    print("[2/5] Testing Cascading Domino Chains & Secondary Impact Analysis...")
    # Test Landslide cascade
    res_landslide = analyze_cascading_disaster("Landslide", "CRITICAL", "NH-10 Corridor, Sikkim")
    assert res_landslide["total_stages"] >= 4, "Critical landslide should exhibit full domino chain"
    assert "secondary_hazard_alert" in res_landslide
    assert len(res_landslide["recommended_actions"]) >= 3
    print(f"  ✓ Landslide cascade evaluated: {res_landslide['total_stages']} stages. Alert: {res_landslide['secondary_hazard_alert']}")

    # Test Earthquake cascade (co-seismic landslides, urban fires)
    res_quake = analyze_cascading_disaster("Earthquake", "HIGH", "Kashmir Valley Fault Line")
    assert any("Fire" in st["phenomenon"] or "Landslide" in st["phenomenon"] for st in res_quake["cascading_chain"])
    print(f"  ✓ Earthquake cascade evaluated: {res_quake['total_stages']} stages including secondary urban fires/co-seismic slides")


def test_early_warning_rules_escalation():
    print("[3/5] Testing Automated Early Warning Escalation Rules...")
    # 1. LOW: routine
    low_eval = evaluate_early_warning_rules("Landslide", "LOW", "Test Sector")
    assert low_eval["requires_approval"] is False
    assert low_eval["status"] == "ROUTINE_MONITORING"

    # 2. HIGH: direct responder dispatch
    high_eval = evaluate_early_warning_rules("Flood", "HIGH", "Teesta Valley")
    assert high_eval["requires_approval"] is False
    assert "SMS" in str(high_eval["channels"])

    # 3. CRITICAL: requires supervisor authorization
    crit_eval = evaluate_early_warning_rules("Landslide", "CRITICAL", "Ramban Sector, NH-44")
    assert crit_eval["requires_approval"] is True
    assert crit_eval["status"] == "PENDING_SUPERVISOR_APPROVAL"
    assert "Civil Siren" in str(crit_eval["channels"])
    print("  ✓ Escalation rules verified: CRITICAL requires supervisor approval, HIGH broadcasts to responders, LOW logs routine.")


def test_critical_alert_approval_workflow():
    print("[4/5] Testing Critical Alert Supervisor Approval Workflow...")
    alert_payload = {
        "title": "URGENT TEST: Dam Breach & Flash Flood Warning",
        "disaster_type": "Flood",
        "risk_level": "CRITICAL",
        "location": "Chungthang Hydro Dam Basin",
        "affected_population": 450,
        "message": "Critical flash flood surge expected downstream within 45 minutes. Evacuate river basin immediately.",
        "target_audience": "All Responders & Civil Defense",
        "channels": "In-App, SMS, Siren"
    }

    create_res = api_client.create_alert(alert_payload)
    assert "id" in create_res, f"Creation failed: {create_res}"
    alert_id = create_res["id"]
    assert create_res["status"] == "DRAFT", f"Expected DRAFT status for CRITICAL alert, got: {create_res['status']}"

    # Supervisor approves alert
    approve_res = api_client.approve_alert(alert_id, approver_name="Commander Sharma")
    assert approve_res.get("status") == "APPROVED", f"Approval failed: {approve_res}"
    assert approve_res.get("approved_by") == "Commander Sharma"
    print(f"  ✓ Critical alert {create_res.get('alert_code')} successfully held in DRAFT and approved by Commander Sharma")


def test_responder_acknowledgement_workflow():
    print("[5/5] Testing Responder Acknowledgement Workflow...")
    # Create high-priority alert (auto broadcast)
    alert_payload = {
        "title": "Severe Rainstorm & Slope Saturation Alert",
        "disaster_type": "Landslide",
        "risk_level": "HIGH",
        "location": "Mawkdok Canyon, Meghalaya",
        "affected_population": 120,
        "message": "Heavy monsoon downpour (110mm/12h). High probability of road slips.",
        "target_audience": "Regional SDRF Battalion",
        "channels": "In-App, SMS"
    }
    create_res = api_client.create_alert(alert_payload)
    alert_id = create_res["id"]
    assert create_res["status"] == "BROADCAST", f"Expected BROADCAST status, got: {create_res['status']}"

    # Duty responder acknowledges receipt
    ack_res = api_client.acknowledge_alert(alert_id, responder_name="Inspector Das")
    assert ack_res.get("status") == "ACKNOWLEDGED", f"Acknowledgement failed: {ack_res}"
    assert ack_res.get("acknowledged_by") == "Inspector Das"
    print(f"  ✓ Alert {create_res.get('alert_code')} successfully acknowledged by Inspector Das")


if __name__ == "__main__":
    print("=== STARTING DRISHTI 2.0 PHASE 8 VERIFICATION ===")
    test_hazard_profiles_coverage()
    test_cascading_disaster_chains()
    test_early_warning_rules_escalation()
    test_critical_alert_approval_workflow()
    test_responder_acknowledgement_workflow()
    print("=== ALL PHASE 8 TESTS PASSED SUCCESSFULLY! ===")
