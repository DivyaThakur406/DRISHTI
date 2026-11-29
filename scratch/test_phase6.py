import os
import sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from backend.services.image_analyzer import analyze_disaster_image
from backend.services.verification_engine import evaluate_verification_confidence, find_incident_clusters

print("=== TESTING PHASE 6: INCIDENT VERIFICATION & IMAGE ANALYSIS ===")

# 1. Create a synthetic test landslide image (brown earth tones in lower half)
os.makedirs("uploads", exist_ok=True)
test_img_path = "uploads/test_landslide_sample.jpg"

# Generate 300x300 image with earth-toned mudflow patch
img_array = np.zeros((300, 300, 3), dtype=np.uint8)
img_array[:120, :] = [100, 150, 190]   # blue/gray sky
img_array[120:, :] = [135, 95, 60]     # brown mud/landslide debris
test_img = Image.fromarray(img_array)
test_img.save(test_img_path)
print(f"Created test hazard image: {test_img_path}")

# 2. Run Image Analysis
vision_result = analyze_disaster_image(test_img_path)
print("\n[Test 1] Computer Vision Hazard Analysis:")
print(f"  • Vision Engine: {vision_result['vision_engine']}")
print(f"  • Primary Hazard Detected: {vision_result['primary_hazard']}")
print(f"  • Detection Confidence: {vision_result['primary_confidence']}%")
print(f"  • Annotated Image Path: {vision_result['annotated_image_path']}")
assert os.path.exists(vision_result['annotated_image_path']), "Annotated image should be saved to disk"
assert "Landslide" in vision_result['primary_hazard'] or "Mudflow" in vision_result['primary_hazard']
print("  ✓ Computer Vision analysis successfully detected hazard and created annotated visual evidence!")

# 3. Test Verification Multi-Source Confidence Evaluation
print("\n[Test 2] Multi-Signal Verification Confidence:")
mock_incident = {
    "id": 101,
    "location": "Mangan, Sikkim",
    "description": "Massive slope failure triggered by continuous downpour. Mudflow has reached village boundary.",
    "latitude": 27.5020,
    "longitude": 88.5280
}

verif_eval = evaluate_verification_confidence(
    incident=mock_incident,
    photo_analysis=vision_result,
    nearby_reports_count=2,
    has_responder_confirmation=False
)
print(f"  • Calculated Confidence: {verif_eval['calculated_confidence']}%")
print(f"  • Recommended Status: {verif_eval['recommended_status']}")
print(f"  • Evidence Strength: {verif_eval['evidence_strength']}")
print("  • Signals:")
for s in verif_eval['verification_signals']:
    print(f"     - {s}")
assert verif_eval['calculated_confidence'] >= 75.0
assert verif_eval['recommended_status'] in ["CORROBORATED", "VERIFIED"]

# 4. Test Cluster Matching
print("\n[Test 3] Geographic Cluster Matching:")
all_mock_incidents = [
    {"id": 101, "latitude": 27.5020, "longitude": 88.5280, "description": "Slope failure near Mangan"},
    {"id": 102, "latitude": 27.5150, "longitude": 88.5350, "description": "Road blocked by debris near Mangan"}, # ~2km away
    {"id": 103, "latitude": 33.7782, "longitude": 76.5762, "description": "Srinagar incident"} # ~1000km away
]
clusters = find_incident_clusters(all_mock_incidents[0], all_mock_incidents, distance_radius_km=25.0)
print(f"  • Clusters found within 25 km: {len(clusters)}")
assert len(clusters) == 1
assert clusters[0]["incident_id"] == 102
print(f"  • Cluster Match: Incident {clusters[0]['incident_id']} is {clusters[0]['distance_km']} km away (Similarity: {clusters[0]['semantic_similarity']}%)")

print("\n✓ ALL PHASE 6 INCIDENT VERIFICATION & IMAGE ANALYSIS TESTS PASSED!")
