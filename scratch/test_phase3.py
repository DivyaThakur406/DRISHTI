import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from api_client import api_client
from backend.services.lifecycle import get_next_valid_stages, format_lifecycle_badge

print("=== TESTING PHASE 3: INCIDENT LIFECYCLE & PERSISTENCE ===")

# 1. Fetch initial incidents
initial_incidents = api_client.get_incidents()
print(f"Initial incidents in database: {len(initial_incidents)}")
target = initial_incidents[0]
print(f"Testing lifecycle on incident {target['incident_code']} (Status: {target['status']})")

# 2. Check next valid stages
valid_stages = get_next_valid_stages(target['status'])
print(f"Next valid stages: {valid_stages}")
assert len(valid_stages) > 0, "There should be valid next stages"

# 3. Advance lifecycle stage
next_stage = valid_stages[0]
res = api_client.update_incident_status(
    incident_id=target['id'],
    new_status=next_stage,
    actor_name="Test Commander",
    notes="Verification completed via Phase 3 testing script"
)
print(f"Stage transition result: {res}")

# 4. Check audit logs
logs = api_client.get_audit_logs(target['id'])
print(f"Audit log entries for incident: {len(logs)}")
assert len(logs) > 0, "Audit logs should not be empty"
print(f"Latest audit entry: Action={logs[0]['action']}, Status={logs[0]['old_status']} -> {logs[0]['new_status']}")

# 5. Test Resource Dispatch
resources = api_client.get_resources(status="AVAILABLE")
print(f"Available resources before dispatch: {len(resources)}")
if resources:
    res_to_dispatch = resources[0]
    print(f"Dispatching resource: {res_to_dispatch['name']} (ID {res_to_dispatch['id']})")
    disp_res = api_client.dispatch_resource(
        resource_id=res_to_dispatch['id'],
        incident_id=target['id'],
        notes="Automated unit deployment"
    )
    print(f"Dispatch result: {disp_res.get('message')}")
    
    # Check resource status
    updated_res = [r for r in api_client.get_resources() if r['id'] == res_to_dispatch['id']][0]
    print(f"Updated resource status: {updated_res['status']}, assigned to: {updated_res['assigned_incident_id']}")
    assert updated_res['status'] == "DISPATCHED", "Resource status should be DISPATCHED"

print("✓ PHASE 3 INTEGRATION VERIFICATION PASSED SUCCESSFULLY!")
