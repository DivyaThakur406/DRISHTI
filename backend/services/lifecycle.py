"""DRISHTI 2.0 Incident Lifecycle Management Service
Enforces the 10-stage incident progression:
REPORTED -> ANALYZED -> UNDER_VERIFICATION -> VERIFIED -> PRIORITIZED ->
RESOURCE_ASSIGNED -> DISPATCHED -> RESPONSE_IN_PROGRESS -> RESOLVED -> ARCHIVED
"""
from typing import List, Dict, Tuple, Optional

LIFECYCLE_STAGES: List[str] = [
    "REPORTED",
    "ANALYZED",
    "UNDER_VERIFICATION",
    "VERIFIED",
    "PRIORITIZED",
    "RESOURCE_ASSIGNED",
    "DISPATCHED",
    "RESPONSE_IN_PROGRESS",
    "RESOLVED",
    "ARCHIVED"
]

STAGE_DETAILS: Dict[str, Dict[str, str]] = {
    "REPORTED": {
        "label": "Reported",
        "icon": "📥",
        "color": "#94a3b8",
        "description": "Initial emergency report received from citizen, field observer, or sensor."
    },
    "ANALYZED": {
        "label": "AI Analyzed",
        "icon": "🤖",
        "color": "#38bdf8",
        "description": "Natural language processing completed. Severity, entities, and category assessed."
    },
    "UNDER_VERIFICATION": {
        "label": "Under Verification",
        "icon": "🔎",
        "color": "#facc15",
        "description": "Report undergoing geospatial proximity matching and evidence cross-referencing."
    },
    "VERIFIED": {
        "label": "Verified",
        "icon": "✓",
        "color": "#4ade80",
        "description": "Corroborated by field units, multi-source signals, or authorized responders."
    },
    "PRIORITIZED": {
        "label": "Prioritized",
        "icon": "⚡",
        "color": "#f97316",
        "description": "Incident triage ranked based on life-safety impact, severity, and population affected."
    },
    "RESOURCE_ASSIGNED": {
        "label": "Resource Assigned",
        "icon": "📋",
        "color": "#a855f7",
        "description": "Rescue teams, medical units, or shelters designated for mobilization."
    },
    "DISPATCHED": {
        "label": "Dispatched",
        "icon": "🚑",
        "color": "#eab308",
        "description": "Assigned resources mobilized and en route to incident coordinates."
    },
    "RESPONSE_IN_PROGRESS": {
        "label": "Response In Progress",
        "icon": "🛡️",
        "color": "#3b82f6",
        "description": "Field operations active on ground: rescue, triage, shelter provision, clearing."
    },
    "RESOLVED": {
        "label": "Resolved",
        "icon": "🟢",
        "color": "#22c55e",
        "description": "Emergency threat mitigated, casualties stabilized, operations demobilized."
    },
    "ARCHIVED": {
        "label": "Archived",
        "icon": "📁",
        "color": "#64748b",
        "description": "Post-incident audit completed and historical records archived for analysis."
    }
}


def get_stage_index(stage: str) -> int:
    try:
        return LIFECYCLE_STAGES.index(stage.upper())
    except ValueError:
        return 0


def get_next_valid_stages(current_stage: str) -> List[str]:
    """Returns valid next stages for an incident."""
    curr = current_stage.upper()
    idx = get_stage_index(curr)
    
    valid = []
    # Standard linear forward progress
    if idx + 1 < len(LIFECYCLE_STAGES):
        valid.append(LIFECYCLE_STAGES[idx + 1])
    
    # Urgent escalation to PRIORITIZED from earlier stages
    if idx < LIFECYCLE_STAGES.index("PRIORITIZED"):
        valid.append("PRIORITIZED")
        
    # Can mark RESOLVED from DISPATCHED or RESPONSE_IN_PROGRESS
    if curr in ["DISPATCHED", "RESPONSE_IN_PROGRESS"]:
        if "RESOLVED" not in valid:
            valid.append("RESOLVED")
            
    # Can ARCHIVE if rejected, duplicate, or resolved
    if curr != "ARCHIVED":
        valid.append("ARCHIVED")

    return list(dict.fromkeys(valid))


def format_lifecycle_badge(status: str) -> str:
    """Returns an HTML badge for the given lifecycle status."""
    st_info = STAGE_DETAILS.get(status.upper(), STAGE_DETAILS["REPORTED"])
    return f"""<span style="
        background: {st_info['color']}22;
        color: {st_info['color']};
        border: 1px solid {st_info['color']}55;
        border-radius: 9999px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.5px;
        display: inline-flex;
        align-items: center;
        gap: 5px;
    ">{st_info['icon']} {st_info['label'].upper()}</span>"""
