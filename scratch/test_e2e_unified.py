"""DRISHTI 2.0 - Unified End-to-End Test Suite
Executes complete regression and integration tests across all modules:
1. Authentication & RBAC Security (PBKDF2-HMAC-SHA256, roles: Admin, Responder, Citizen)
2. Incident Management & 10-Stage Lifecycle Engine
3. Machine Learning (Landslide Model Multi-Benchmark & Explainable AI)
4. Environmental Intelligence & NLP (Negation parser, Devanagari/Hindi extraction)
5. Computer Vision & Verification Engine (Bounding boxes & multi-source confidence)
6. GIS Evacuation Routing & MCDA Resource Allocation (Dijkstra, A*, Detours)
7. Multi-Disaster Cascading Chains & Automated Early Warnings
8. Real SQL Analytics & User Administration
"""
import sys
import os
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from api_client import api_client
from backend.services.lifecycle import LIFECYCLE_STAGES, get_next_valid_stages
from backend.ml.ml_predictor import predict_landslide_risk
from backend.services.nlp_analyzer import analyze_incident as analyze_incident_nlp, check_potential_duplicate
from backend.services.environmental import get_regional_environmental_data
from backend.services.image_analyzer import analyze_disaster_image
from backend.services.verification_engine import evaluate_verification_confidence, find_incident_clusters
from backend.services.routing_and_resources import plan_evacuation_route, forecast_disaster_impact, find_optimal_resources
from backend.services.multi_disaster import analyze_cascading_disaster, evaluate_early_warning_rules


def test_auth_and_rbac():
    print("[1/8] Verifying Authentication & Role-Based Access Control...")
    # Test valid accounts
    admin_auth = api_client.login("admin", "1234", role="Administrator")
    assert admin_auth["success"] is True, f"Admin login failed: {admin_auth}"
    assert admin_auth["user"]["role"] == "Administrator"

    resp_auth = api_client.login("responder", "1234", role="Emergency Responder")
    assert resp_auth["success"] is True, f"Responder login failed: {resp_auth}"

    cit_auth = api_client.login("citizen", "1234", role="Citizen")
    assert cit_auth["success"] is True, f"Citizen login failed: {cit_auth}"

    # Test invalid password rejection
    bad_auth = api_client.login("admin", "WrongPassword123")
    assert bad_auth["success"] is False, "Invalid password should be rejected"
    print("  ✓ PBKDF2 authentication & RBAC verified for Administrator, Responder, Citizen.")


def test_incident_lifecycle():
    print("[2/8] Verifying 10-Stage Incident Lifecycle & Audit Trail...")
    assert len(LIFECYCLE_STAGES) == 10
    next_stages = get_next_valid_stages("REPORTED")
    assert "ANALYZED" in next_stages

    # Create test incident
    new_inc = api_client.create_incident({
        "type": "Landslide",
        "severity": "CRITICAL",
        "location": "Lachung Valley, Sikkim",
        "description": "Massive debris flow blocking valley road. 45 villagers cut off.",
        "affected": 45,
        "source": "E2E Automated Verification Test"
    })
    assert "id" in new_inc, f"Incident creation failed: {new_inc}"
    inc_id = new_inc["id"]

    # Transition to UNDER VERIFICATION
    trans_res = api_client.update_incident_status(
        incident_id=inc_id,
        new_status="UNDER VERIFICATION",
        actor_name="Duty Officer Test",
        notes="Automated lifecycle verification transition"
    )
    assert trans_res.get("status") == "UNDER VERIFICATION"

    # Check audit log entry
    logs = api_client.get_audit_logs(inc_id)
    assert len(logs) >= 2, f"Expected at least 2 audit entries, found {len(logs)}"
    print(f"  ✓ Created Incident {new_inc.get('incident_code')}, transitioned to UNDER VERIFICATION, {len(logs)} audit logs logged.")


def test_machine_learning_and_xai():
    print("[3/8] Verifying Landslide ML Engine & Explainable AI (XAI)...")
    pred = predict_landslide_risk(
        rainfall=195.0,
        soil_moisture=88.0,
        slope=44.0,
        elevation=2200.0,
        vegetation_loss=75.0,
        terrain_instability=82.0,
        soil_composition=60.0
    )
    assert pred["risk_level"] in ["HIGH", "CRITICAL"], f"High parameters should produce HIGH or CRITICAL, got: {pred['risk_level']}"
    assert "feature_contributions" in pred
    assert "preventive_actions" in pred
    assert len(pred["preventive_actions"]) >= 2
    print(f"  ✓ Model Output: {pred['risk_level']} (Score: {pred['risk_score']}%) | Top factor: {pred['feature_contributions'][0]['feature']} (+{pred['feature_contributions'][0]['impact_percentage']}%)")


def test_nlp_and_environmental():
    print("[4/8] Verifying Context-Aware NLP Engine & Environmental API...")
    # Negation handling
    nlp_pos = analyze_incident_nlp("12 people are trapped in collapsed house near Gangtok")
    assert nlp_pos["is_trapped"] is True
    assert nlp_pos["trapped_negated"] is False

    nlp_neg = analyze_incident_nlp("No people are trapped and no casualties reported in Gangtok")
    assert nlp_neg["is_trapped"] is False
    assert nlp_neg["trapped_negated"] is True

    # Hindi / Devanagari extraction
    nlp_hi = analyze_incident_nlp("गंगटोक में भारी भूस्खलन हुआ है")
    assert "Gangtok" in nlp_hi["location"]
    assert nlp_hi["disaster_type"] == "Landslide"

    # Environmental data fetch with provenance
    env_data = get_regional_environmental_data("Gangtok, Sikkim")
    assert "rainfall" in env_data
    assert "data_provenance" in env_data
    print(f"  ✓ NLP negation & Hindi extraction verified. Environmental data retrieved with provenance: {env_data['data_provenance']}.")


def test_vision_and_verification():
    print("[5/8] Verifying Computer Vision Hazard Detection & Multi-Signal Verification...")
    from PIL import Image as PILImage
    test_img_path = os.path.join(os.path.dirname(__file__), "test_dummy_photo.png")
    test_img = PILImage.new("RGB", (300, 200), color=(140, 110, 70))
    test_img.save(test_img_path)
    try:
        vis_res = analyze_disaster_image(test_img_path)
        assert "detected_objects" in vis_res
        assert "vision_engine" in vis_res
    finally:
        if os.path.exists(test_img_path):
            os.remove(test_img_path)
        if "annotated_image_path" in vis_res and os.path.exists(vis_res["annotated_image_path"]):
            os.remove(vis_res["annotated_image_path"])

    # Multi-source confidence calculation
    test_inc = {
        "source": "CITIZEN_REPORT",
        "description": "Severe road blockage near Mangan",
        "has_evidence": True,
        "is_responder_verified": False,
        "historical_match": True
    }
    conf_res = evaluate_verification_confidence(test_inc)
    assert 0.0 <= conf_res["calculated_confidence"] <= 100.0
    assert conf_res["recommended_status"] in ["CORROBORATED", "PENDING", "VERIFIED"]
    print(f"  ✓ Vision engine evaluated. Calculated verification confidence: {conf_res['calculated_confidence']}% ({conf_res['evidence_strength']}).")


def test_gis_routing_and_resources():
    print("[6/8] Verifying GIS Topological Evacuation Routing & MCDA Dispatch...")
    route = plan_evacuation_route("Siliguri_Junction", "Gangtok_Central", algorithm="dijkstra")
    assert route["total_distance_km"] > 0
    assert len(route["route_nodes"]) >= 3

    forecast = forecast_disaster_impact("Landslide", "CRITICAL", "Gangtok, Sikkim", reported_affected=60)
    assert forecast["hazard_radius_km"] == 12.0
    assert forecast["shelter_requirements"]["beds_needed"] > 0

    optimal = find_optimal_resources({"latitude": 27.3389, "longitude": 88.6065, "type": "Landslide", "severity": "HIGH"}, api_client.get_resources())
    assert len(optimal) > 0
    print(f"  ✓ Safe corridor: {route['total_distance_km']} km | Evacuation Needs: {forecast['shelter_requirements']['beds_needed']} beds | Top MCDA Unit: {optimal[0]['resource']['name']} ({optimal[0]['match_score']}%)")


def test_multi_disaster_and_early_warnings():
    print("[7/8] Verifying Multi-Disaster Domino Chains & Automated Early Warnings...")
    cascade = analyze_cascading_disaster("Landslide", "CRITICAL", "NH-10 Corridor")
    assert cascade["total_stages"] >= 4
    assert len(cascade["recommended_actions"]) >= 3

    # Warning escalation evaluation
    warn_eval = evaluate_early_warning_rules("Flood", "CRITICAL", "Teesta Basin")
    assert warn_eval["requires_approval"] is True
    print(f"  ✓ Multi-hazard cascade generated with {cascade['total_stages']} domino stages. CRITICAL alert held for supervisor approval as required.")


def test_analytics_and_admin():
    print("[8/8] Verifying SQL Analytics & Admin User Management...")
    analytics = api_client.get_analytics()
    assert analytics["total_incidents"] > 0
    assert "resources" in analytics

    users = api_client.get_users()
    assert len(users) >= 3
    print(f"  ✓ Analytics summary verified across {analytics['total_incidents']} incidents. {len(users)} registered users verified.")


if __name__ == "__main__":
    print("======================================================================")
    print("          DRISHTI 2.0 - UNIFIED SYSTEM INTEGRATION AUDIT             ")
    print("======================================================================")
    start_time = time.time()
    test_auth_and_rbac()
    test_incident_lifecycle()
    test_machine_learning_and_xai()
    test_nlp_and_environmental()
    test_vision_and_verification()
    test_gis_routing_and_resources()
    test_multi_disaster_and_early_warnings()
    test_analytics_and_admin()
    elapsed = round(time.time() - start_time, 2)
    print("======================================================================")
    print(f"  ALL 8 CORE SYSTEM MODULES PASSED VALIDATION IN {elapsed} SECONDS!  ")
    print("======================================================================")
