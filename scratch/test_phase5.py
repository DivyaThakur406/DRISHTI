import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from backend.services.environmental import get_regional_environmental_data, get_all_regional_assessments
from backend.services.nlp_analyzer import analyze_incident, check_potential_duplicate

print("=== TESTING PHASE 5: ENVIRONMENTAL INTELLIGENCE & INCIDENT NLP ===")

# 1. Environmental Intelligence
print("\n[Test 1] Regional Environmental Intelligence:")
sikkim_data = get_regional_environmental_data("sikkim")
print(f"  • Region: {sikkim_data['region']}")
print(f"  • Station: {sikkim_data['station_name']}")
print(f"  • Data Provenance: {sikkim_data['data_provenance']}")
print(f"  • Rainfall: {sikkim_data['rainfall']} mm | Soil Moisture: {sikkim_data['soil_moisture']}%")
assert sikkim_data["rainfall"] >= 0
assert "data_provenance" in sikkim_data

all_regions = get_all_regional_assessments()
print(f"  • Monitored Northeast & J&K regions count: {len(all_regions)}")
assert len(all_regions) >= 8

# 2. NLP Negation Test
print("\n[Test 2] Sentence Context & Negation Understanding:")
report_trapped = "Disaster in Ramban. Several families are trapped under mud and debris."
res_trapped = analyze_incident(report_trapped)
print(f"  Report A: '{report_trapped}'")
print(f"    -> Trapped: {res_trapped['is_trapped']} | Negated: {res_trapped['trapped_negated']} | Severity: {res_trapped['severity']}")
assert res_trapped['is_trapped'] is True
assert res_trapped['trapped_negated'] is False
assert res_trapped['severity'] in ["CRITICAL", "HIGH"]

report_no_trapped = "Disaster in Ramban. Slope collapsed across road but no people are trapped."
res_no_trapped = analyze_incident(report_no_trapped)
print(f"  Report B: '{report_no_trapped}'")
print(f"    -> Trapped: {res_no_trapped['is_trapped']} | Negated: {res_no_trapped['trapped_negated']} | Severity: {res_no_trapped['severity']}")
assert res_no_trapped['is_trapped'] is False
assert res_no_trapped['trapped_negated'] is True
print("  ✓ Negation successfully distinguished between trapped and not trapped!")

# 3. Entity & Casualty Extraction
print("\n[Test 3] Casualty and Infrastructure Extraction:")
report_casualties = "Flash flood in Silchar, 4 dead and 8 injured, bridge washed away."
res_cas = analyze_incident(report_casualties)
print(f"  Report: '{report_casualties}'")
print(f"    -> Location: {res_cas['location']}")
print(f"    -> Disaster: {res_cas['type']}")
print(f"    -> Casualties: {res_cas['casualties']} | Injuries: {res_cas['injuries']}")
print(f"    -> Infrastructure: {res_cas['infrastructure_damage']}")
assert res_cas['casualties'] == 4
assert res_cas['injuries'] == 8
assert "Silchar" in res_cas['location']
assert "Bridge" in res_cas['infrastructure_damage']

# 4. Multilingual Hindi Support
print("\n[Test 4] Multilingual Hindi Support:")
report_hindi = "गंगटोक में भारी भूस्खलन हुआ है, सड़क बंद है"
res_hindi = analyze_incident(report_hindi)
print(f"  Report: '{report_hindi}'")
print(f"    -> Disaster: {res_hindi['type']} (Expected: Landslide)")
print(f"    -> Location: {res_hindi['location']} (Expected: Gangtok, Sikkim)")
assert res_hindi['type'] == "Landslide"
assert "Gangtok" in res_hindi['location']

# 5. Duplicate Detection
print("\n[Test 5] Duplicate Incident Detection:")
existing = [
    {"id": 1, "incident_code": "INC-2042", "title": "North Sikkim Slope Failure", "description": "Heavy rainfall triggered significant slope failure near Mangan highway.", "latitude": 27.5020, "longitude": 88.5280}
]
new_dup_report = "Massive slope failure and landslide near Mangan highway with heavy rain."
dup_result = check_potential_duplicate(new_dup_report, 27.5020, 88.5280, existing)
print(f"  New Report: '{new_dup_report}'")
print(f"    -> Duplicate Match: {dup_result}")
assert dup_result is not None
assert dup_result["duplicate_incident_code"] == "INC-2042"

print("\n✓ ALL PHASE 5 ENVIRONMENTAL INTELLIGENCE & INCIDENT NLP TESTS PASSED!")
