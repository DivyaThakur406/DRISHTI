import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from backend.ml.ml_predictor import predict_landslide_risk

print("=== TESTING PHASE 4: ML & EXPLAINABLE AI ENGINE ===")

# Test 1: Low risk sample
low_sample = predict_landslide_risk(
    rainfall=15.0,
    soil_moisture=20.0,
    slope=10.0,
    elevation=400.0,
    vegetation_loss=10.0,
    terrain_instability=15.0,
    soil_composition=30.0
)
print(f"\n[Test 1] Low Risk Prediction:")
print(f"  • Level: {low_sample['risk_level']} (Score: {low_sample['risk_score']})")
print(f"  • Early Warning: {low_sample['early_warning']}")
print(f"  • Confidence: {low_sample['confidence']}%")
print(f"  • Explanation: {low_sample['explanation'][:80]}...")
assert low_sample['risk_level'] in ["LOW", "MODERATE"]

# Test 2: Critical risk sample
crit_sample = predict_landslide_risk(
    rainfall=180.0,
    soil_moisture=92.0,
    slope=55.0,
    elevation=2100.0,
    vegetation_loss=75.0,
    terrain_instability=88.0,
    soil_composition=75.0
)
print(f"\n[Test 2] Critical Risk Prediction:")
print(f"  • Level: {crit_sample['risk_level']} (Score: {crit_sample['risk_score']})")
print(f"  • Early Warning: {crit_sample['early_warning']}")
print(f"  • Confidence: {crit_sample['confidence']}%")
print(f"  • Top Influential Factors ({len(crit_sample['feature_contributions'])}):")
for feat in crit_sample['feature_contributions'][:3]:
    print(f"     - {feat['feature']}: {feat['value']} (Impact: {feat['impact_percentage']:+}%) [{feat['direction']}]")
print(f"  • Preventive Actions Count: {len(crit_sample['preventive_actions'])}")
assert crit_sample['risk_level'] in ["HIGH", "CRITICAL"]
assert crit_sample['early_warning'] is True

# Test 3: Input validation boundaries
clamped_sample = predict_landslide_risk(
    rainfall=999.0,      # should clamp to 500
    soil_moisture=-20.0, # should clamp to 0
    slope=150.0,         # should clamp to 90
    elevation=12000.0,   # should clamp to 8848
    vegetation_loss=150.0,
    terrain_instability=-10.0
)
print(f"\n[Test 3] Input Boundary Sanitization:")
print(f"  • Clamped Rainfall: {clamped_sample['validated_inputs']['rainfall']} (Expected: 500.0)")
print(f"  • Clamped Soil Moisture: {clamped_sample['validated_inputs']['soil_moisture']} (Expected: 0.0)")
print(f"  • Clamped Slope: {clamped_sample['validated_inputs']['slope']} (Expected: 90.0)")
assert clamped_sample['validated_inputs']['rainfall'] == 500.0
assert clamped_sample['validated_inputs']['soil_moisture'] == 0.0
assert clamped_sample['validated_inputs']['slope'] == 90.0

print("\n✓ PHASE 4 MACHINE LEARNING & EXPLAINABLE AI TESTS PASSED!")
