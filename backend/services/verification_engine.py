"""DRISHTI 2.0 Intelligent Incident Verification Engine
Correlates multi-source emergency signals:
- Citizen initial reports
- Responder field observations
- Environmental intelligence & meteorological telemetry
- Photographic evidence & computer vision analysis
- Geographic proximity & temporal cluster matching
Enforces verification statuses:
PENDING, CORROBORATED, VERIFIED, DUPLICATE, CONFLICTING, REJECTED
Maintains strict ethical safeguards: Uncorroborated reports remain PENDING/CORROBORATED
and are never automatically classified as false.
"""
from datetime import datetime
from typing import Dict, Any, List, Optional
from .environmental import get_regional_environmental_data
from .nlp_analyzer import calculate_semantic_similarity, calculate_geo_distance_km


def evaluate_verification_confidence(
    incident: Dict[str, Any],
    photo_analysis: Optional[Dict[str, Any]] = None,
    nearby_reports_count: int = 0,
    has_responder_confirmation: bool = False
) -> Dict[str, Any]:
    """Calculate multi-signal verification confidence score and recommended status."""
    base_confidence = 50.0
    signals = []

    # 1. Linguistic & NLP clarity
    text_len = len(incident.get("description", ""))
    if text_len > 60:
        base_confidence += 5.0
        signals.append("Detailed description with contextual specifics (+5%)")
    
    # 2. Location resolution
    if incident.get("latitude") and incident.get("latitude") != 0.0:
        base_confidence += 10.0
        signals.append("Precise geographic coordinate resolution (+10%)")

    # 3. Environmental intelligence corroboration
    loc_str = str(incident.get("location", "")).lower()
    env_data = None
    for region_key in ["sikkim", "arunachal pradesh", "meghalaya", "assam", "manipur", "mizoram", "nagaland", "tripura", "jammu & kashmir"]:
        if region_key in loc_str:
            env_data = get_regional_environmental_data(region_key)
            break
            
    if env_data:
        rain = env_data.get("rainfall", 0.0)
        sm = env_data.get("soil_moisture", 0.0)
        if rain > 50.0 or sm > 70.0:
            base_confidence += 15.0
            signals.append(f"Environmental telemetry corroboration: elevated rainfall ({rain}mm) / moisture ({sm}%) (+15%)")
        else:
            signals.append(f"Environmental baseline: rainfall ({rain}mm), soil moisture ({sm}%)")

    # 4. Photographic Evidence & Vision Detection
    if photo_analysis and not photo_analysis.get("error"):
        primary_conf = photo_analysis.get("primary_confidence", 0.0)
        boost = round(primary_conf * 0.15, 1) # up to +15%
        base_confidence += boost
        signals.append(f"Visual evidence confirmed: {photo_analysis.get('primary_hazard')} (+{boost}%)")

    # 5. Nearby Multi-Citizen Corroboration
    if nearby_reports_count > 0:
        corrob_boost = min(15.0, nearby_reports_count * 5.0)
        base_confidence += corrob_boost
        signals.append(f"Corroborated by {nearby_reports_count} independent reports in proximity (+{corrob_boost}%)")

    # 6. Official Responder Confirmation
    if has_responder_confirmation:
        base_confidence = max(base_confidence, 90.0)
        signals.append("Official verification confirmed by authorized emergency responder")

    final_confidence = min(99.0, max(25.0, base_confidence))

    # Determine recommended status without auto-rejecting uncorroborated reports
    if has_responder_confirmation or final_confidence >= 85.0:
        recommended_status = "VERIFIED"
    elif nearby_reports_count > 0 or final_confidence >= 70.0:
        recommended_status = "CORROBORATED"
    else:
        # Default remains PENDING for field review
        recommended_status = "PENDING"

    return {
        "calculated_confidence": round(final_confidence, 1),
        "recommended_status": recommended_status,
        "verification_signals": signals,
        "evidence_strength": "HIGH" if final_confidence >= 80 else "MODERATE" if final_confidence >= 60 else "PRELIMINARY"
    }


def find_incident_clusters(
    target_incident: Dict[str, Any],
    all_incidents: List[Dict[str, Any]],
    distance_radius_km: float = 20.0
) -> List[Dict[str, Any]]:
    """Find all nearby incidents forming an emergency cluster for consolidation."""
    t_lat = float(target_incident.get("latitude") or 0.0)
    t_lon = float(target_incident.get("longitude") or 0.0)
    t_id = target_incident.get("id")

    if t_lat == 0.0 or t_lon == 0.0:
        return []

    clusters = []
    for inc in all_incidents:
        if inc.get("id") == t_id:
            continue
        i_lat = float(inc.get("latitude") or 0.0)
        i_lon = float(inc.get("longitude") or 0.0)
        if i_lat != 0.0 and i_lon != 0.0:
            dist = calculate_geo_distance_km(t_lat, t_lon, i_lat, i_lon)
            if dist <= distance_radius_km:
                sim = calculate_semantic_similarity(
                    target_incident.get("description", ""),
                    inc.get("description", "")
                )
                clusters.append({
                    "incident_id": inc.get("id"),
                    "incident_code": inc.get("incident_code") or f"INC-{inc.get('id')}",
                    "distance_km": round(dist, 1),
                    "semantic_similarity": round(sim * 100, 1),
                    "disaster_type": inc.get("disaster_type"),
                    "status": inc.get("status")
                })
    return clusters
