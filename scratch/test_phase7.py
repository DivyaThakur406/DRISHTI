"""DRISHTI 2.0 - Phase 7 Test Suite
Validates:
1. Dijkstra & A* routing with road network and heuristic
2. Automated road closure bypass / detour calculation
3. Disaster impact forecasting (radius, population, shelters, medical)
4. Multi-Criteria Resource Allocation Scoring (MCDA)
5. Live resource dispatch & lifecycle database updates
"""
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.services.routing_and_resources import (
    ROAD_NODES,
    ROAD_EDGES,
    _ACTIVE_ROAD_CLOSURES,
    build_routing_graph,
    plan_evacuation_route,
    forecast_disaster_impact,
    find_optimal_resources
)
from api_client import api_client


def test_routing_dijkstra_and_astar():
    print("[1/5] Testing Dijkstra and A* routing...")
    # Siliguri to Gangtok
    dijkstra_res = plan_evacuation_route("Siliguri_Junction", "Gangtok_Central", algorithm="dijkstra")
    assert "error" not in dijkstra_res, f"Dijkstra failed: {dijkstra_res}"
    assert dijkstra_res["total_distance_km"] > 0, "Distance should be > 0"
    assert dijkstra_res["estimated_travel_time_min"] > 0, "Time should be > 0"
    assert len(dijkstra_res["route_nodes"]) >= 3, "Should have intermediate nodes"

    astar_res = plan_evacuation_route("Siliguri_Junction", "Gangtok_Central", algorithm="astar")
    assert "error" not in astar_res, f"A* failed: {astar_res}"
    assert astar_res["route_nodes"] == dijkstra_res["route_nodes"], "Both algorithms should find the optimal corridor"
    print(f"  ✓ Siliguri -> Gangtok: {dijkstra_res['total_distance_km']} km, {dijkstra_res['estimated_travel_time_min']} min. Route: {' -> '.join(dijkstra_res['primary_route'])}")


def test_road_closure_detour():
    print("[2/5] Testing Road Closure Avoidance...")
    # Panthyal pass is closed in _ACTIVE_ROAD_CLOSURES between Ramban_Sector and Panthyal_Pass
    # Routing from Batote_Intersection to Banihal_South should take the highland bypass or alternative
    res = plan_evacuation_route("Batote_Intersection", "Banihal_South", algorithm="dijkstra")
    assert "error" not in res, f"Routing failed: {res}"
    # Check that Panthyal_Pass is NOT in the chosen route nodes because of closure
    assert "Panthyal_Pass" not in res["route_nodes"], f"Route should bypass Panthyal_Pass, but got: {res['route_nodes']}"
    print(f"  ✓ Road closure bypassed successfully: {res['route_nodes']} (Note: {res['status_note']})")


def test_disaster_impact_forecasting():
    print("[3/5] Testing Disaster Impact Forecasting...")
    forecast = forecast_disaster_impact(
        disaster_type="Landslide",
        severity="CRITICAL",
        location_name="Ramban Sector, NH-44",
        reported_affected=80
    )
    assert forecast["hazard_radius_km"] == 12.0, "Critical landslide hazard radius should be 12.0 km"
    assert forecast["estimated_population_at_risk"] >= 80, "Population at risk should scale"
    assert forecast["potentially_displaced_persons"] > 0, "Displaced should be > 0"
    assert forecast["shelter_requirements"]["beds_needed"] > 0, "Shelter beds should be calculated"
    assert forecast["medical_resource_requirements"]["trauma_beds_reserved"] > 0, "Trauma beds should be calculated"
    assert len(forecast["infrastructure_disruption_risks"]) >= 2, "Infrastructure risks should be listed"
    assert "±" in forecast["uncertainty_margin"], "Uncertainty margin must be documented"
    print(f"  ✓ Forecast generated: Population at risk ~{forecast['estimated_population_at_risk']}, Beds: {forecast['shelter_requirements']['beds_needed']}, Radius: {forecast['hazard_radius_km']} km")


def test_mcda_resource_scoring():
    print("[4/5] Testing MCDA Multi-Criteria Resource Allocation Scoring...")
    incident = {
        "latitude": 27.3389,
        "longitude": 88.6065,
        "disaster_type": "Landslide",
        "severity": "CRITICAL",
        "location": "Gangtok, Sikkim"
    }
    resources = api_client.get_resources()
    ranked = find_optimal_resources(incident, resources)
    assert len(ranked) > 0, "Should rank available resources"
    top = ranked[0]
    assert "match_score" in top, "Should have match_score"
    assert 0 <= top["match_score"] <= 100, f"Score {top['match_score']} must be in 0-100%"
    assert top["distance_km"] >= 0, "Distance must be non-negative"
    print(f"  ✓ Top MCDA Match: {top['resource']['name']} | Score: {top['match_score']}% | Distance: {top['distance_km']} km | ETA: {top['eta_minutes']} min")


def test_dispatch_and_database_persistence():
    print("[5/5] Testing Dispatch and Database State Transition...")
    # Dispatch first available rescue resource
    resources = api_client.get_resources()
    avail = [r for r in resources if r.get("status") == "AVAILABLE"]
    if avail:
        target_res = avail[0]
        res_id = target_res["id"]
        dispatch_result = api_client.dispatch_resource(
            resource_id=res_id,
            incident_id=1,
            notes="Phase 7 automated dispatch verification test"
        )
        assert dispatch_result.get("success") is True, f"Dispatch failed: {dispatch_result}"

        # Verify resource status updated in DB
        updated_res = [r for r in api_client.get_resources() if r["id"] == res_id][0]
        assert updated_res["status"] == "DISPATCHED", f"Expected DISPATCHED, got {updated_res['status']}"
        print(f"  ✓ Resource {updated_res['name']} successfully dispatched and persisted in drishti.db with status: {updated_res['status']}")


if __name__ == "__main__":
    print("=== STARTING DRISHTI 2.0 PHASE 7 VERIFICATION ===")
    test_routing_dijkstra_and_astar()
    test_road_closure_detour()
    test_disaster_impact_forecasting()
    test_mcda_resource_scoring()
    test_dispatch_and_database_persistence()
    print("=== ALL PHASE 7 TESTS PASSED SUCCESSFULLY! ===")
