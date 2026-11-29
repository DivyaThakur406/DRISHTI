"""DRISHTI 2.0 - Multi-Disaster Intelligence & Cascading Risk Engine
Supports:
- Multi-Hazard Evaluation: Landslides, Floods, Earthquakes, Cyclones, Forest Fires
- Cascading Disaster Chains (e.g. Heavy Rain -> Saturation -> Landslide -> Road Cut -> Supply Crisis)
- Actionable Preparedness & Mitigation Recommendations
- Automated Early Warning Generation with Escalation Rules (LOW, MODERATE, HIGH, CRITICAL)
- Supervisor Approval Gate for Critical Broadcasts & Multi-Channel Dispatch Logs
"""
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional


HAZARD_PROFILES = {
    "Landslide": {
        "icon": "⛰️",
        "description": "Mass movement of rock, debris, or earth down a slope due to gravitational and hydrological forces.",
        "primary_triggers": ["Monsoon downpour > 70 mm/24h", "Steep slope > 35°", "Pore-water pressure saturation"],
        "critical_regions": ["Northeast India (Sikkim, Arunachal, Meghalaya)", "Jammu & Kashmir (NH-44 corridor)", "Western Ghats"],
        "monitoring_sensors": ["Piezometers", "InSAR satellite deformation", "Rain gauges", "Tiltmeters"]
    },
    "Flood": {
        "icon": "🌊",
        "description": "Inundation of land areas by excessive precipitation, cloudbursts, or glacial lake outbursts (GLOF).",
        "primary_triggers": ["Continuous rainfall > 100 mm/24h", "River discharge beyond danger mark", "Glacial moraine breach"],
        "critical_regions": ["Brahmaputra Valley (Assam)", "Teesta Basin (Sikkim)", "Jhelum Basin (Kashmir)"],
        "monitoring_sensors": ["River water-level telemetry", "C-band Doppler radar", "Satellite altimetry"]
    },
    "Earthquake": {
        "icon": "🏚️",
        "description": "Sudden release of seismic energy along tectonic fault lines causing rapid ground acceleration.",
        "primary_triggers": ["Tectonic stress along Main Boundary Thrust (MBT) / Main Central Thrust (MCT)"],
        "critical_regions": ["Seismic Zone V (Entire Northeast India, J&K Kashmir Valley)", "Seismic Zone IV (Jammu, Dehradun)"],
        "monitoring_sensors": ["Broadband seismographs", "Strong motion accelerographs", "GNSS crustal strain arrays"]
    },
    "Cyclone": {
        "icon": "🌀",
        "description": "Intense low-pressure cyclonic vortex generating gale-force winds and coastal storm surges.",
        "primary_triggers": ["Sea surface temperature > 27°C", "Coriolis force vortex spin", "Low vertical wind shear"],
        "critical_regions": ["Bay of Bengal coastal corridors", "North-East transit feeder regions (wind shear)"],
        "monitoring_sensors": ["INSAT-3DR meteorological satellite", "Coastal Doppler weather radars (DWR)"]
    },
    "Forest Fire": {
        "icon": "🔥",
        "description": "Uncontrolled wildfire consuming dry forest canopy, ground brush, and mountain slopes.",
        "primary_triggers": ["Prolonged dry heat > 38°C", "Relative humidity < 25%", "High wind velocity"],
        "critical_regions": ["Pine forest belts of J&K, Himachal", "Shillong Plateau, Mizoram bamboo forests"],
        "monitoring_sensors": ["MODIS / VIIRS thermal anomaly hotspots", "Forest Fire Danger Rating System (FFDRS)"]
    }
}


CASCADING_CHAINS = {
    "Landslide": [
        {
            "stage": 1,
            "phenomenon": "Torrential Monsoon / Cloudburst Precipitation",
            "impact": "Excessive infiltration into permeable mountain soil",
            "vulnerability": "Slope surface runoff and pore water pressurization"
        },
        {
            "stage": 2,
            "phenomenon": "Slope Instability & Debris Flow",
            "impact": "Tensile failure triggers mass movement of mud, rocks, and uprooted trees",
            "vulnerability": "Settlements along mountain foothills and terraced agriculture"
        },
        {
            "stage": 3,
            "phenomenon": "Arterial Highway Blockage & River Damming",
            "impact": "National Highways (NH10 / NH44) obstructed; river channels temporarily blocked",
            "vulnerability": "Logistics cutoff, emergency vehicle stranding, and upstream backwater pooling"
        },
        {
            "stage": 4,
            "phenomenon": "Artificial Lake Breach / Downstream Flash Flooding",
            "impact": "Sudden breach of debris dam triggers secondary flash flood surge downstream",
            "vulnerability": "Downstream bridges, riverside power stations, and low-lying villages"
        },
        {
            "stage": 5,
            "phenomenon": "Long-Term Supply & Healthcare Disruption",
            "impact": "Extended isolation leading to medical, food, and fuel shortages",
            "vulnerability": "Hospitals lacking oxygen/blood replenishment and isolated civil population"
        }
    ],
    "Flood": [
        {
            "stage": 1,
            "phenomenon": "High-Intensity Upstream Rainfall / Cloudburst",
            "impact": "Rapid catchment saturation and peak runoff influx",
            "vulnerability": "Unregulated riverbanks and tributary confluence zones"
        },
        {
            "stage": 2,
            "phenomenon": "River Inundation & Embankment Breach",
            "impact": "River overtops danger mark, breaching mud dykes and protection walls",
            "vulnerability": "Dense flood-plain communities and standing crops"
        },
        {
            "stage": 3,
            "phenomenon": "Submergence of Critical Infrastructure",
            "impact": "Substations flooded, drinking water filtration plants inundated, roads submerged",
            "vulnerability": "Power grid blackouts and acute safe drinking water shortage"
        },
        {
            "stage": 4,
            "phenomenon": "Waterborne Epidemic Outbreak (Secondary Impact)",
            "impact": "Contamination of domestic water sources with sewage and stagnant water breeding",
            "vulnerability": "Diarrhea, cholera, malaria, and dengue spread among evacuees"
        }
    ],
    "Earthquake": [
        {
            "stage": 1,
            "phenomenon": "High-Magnitude Tectonic Rupture",
            "impact": "Intense ground acceleration and shear wave propagation",
            "vulnerability": "Non-engineered masonry buildings and soft-story structures"
        },
        {
            "stage": 2,
            "phenomenon": "Structural Collapse & Trapped Inhabitants",
            "impact": "Pancake collapses, fallen debris, and severed domestic utilities",
            "vulnerability": "Crush injuries and mass casualty events"
        },
        {
            "stage": 3,
            "phenomenon": "Secondary Urban Fires & Gas Line Ruptures",
            "impact": "Short-circuits and leaking LPG pipelines ignite fires; water mains broken",
            "vulnerability": "Fire engines unable to navigate debris-choked roads"
        },
        {
            "stage": 4,
            "phenomenon": "Widespread Hill-Slope Landslides (Co-Seismic)",
            "impact": "Shaking triggers thousands of rockfalls across mountain highways",
            "vulnerability": "Mountain access roads severed, isolating entire districts"
        }
    ],
    "Cyclone": [
        {
            "stage": 1,
            "phenomenon": "Severe Cyclonic Landfall",
            "impact": "Sustained winds > 130 km/h and intense astronomical storm surge",
            "vulnerability": "Thatched houses, telecom masts, overhead power distribution"
        },
        {
            "stage": 2,
            "phenomenon": "Extensive Grid & Telecom Blackout",
            "impact": "HT transmission towers bent, cell towers knocked out, tree falls blocking roads",
            "vulnerability": "Total loss of command communication and medical backup power"
        },
        {
            "stage": 3,
            "phenomenon": "Inland Torrential Flooding",
            "impact": "Heavy inland precipitation leads to localized river basin submergence",
            "vulnerability": "Isolated communities cut off from relief supply lines"
        }
    ],
    "Forest Fire": [
        {
            "stage": 1,
            "phenomenon": "Canopy & Surface Wildfire Propagation",
            "impact": "Rapid fire spreading driven by dry biomass and mountain slope updrafts",
            "vulnerability": "Fringe settlements, forest reserves, and wildlife habitats"
        },
        {
            "stage": 2,
            "phenomenon": "Dense Smoke Plume & Toxic Particulate Inversion",
            "impact": "Severe PM2.5/PM10 spikes and visibility drop below 100 meters",
            "vulnerability": "Respiratory distress among elderly/children; grounding of rescue helicopters"
        },
        {
            "stage": 3,
            "phenomenon": "Loss of Soil Cohesion & Vegetative Binding",
            "impact": "Root systems burned away, leaving hillside earth completely unanchored",
            "vulnerability": "Subsequent monsoon rainfall triggers devastating debris flows and mudslides"
        }
    ]
}


def analyze_cascading_disaster(
    hazard_type: str,
    severity: str,
    location: str,
    factors: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Perform cascading risk chain analysis for a disaster event."""
    h_type = hazard_type.capitalize()
    if h_type not in HAZARD_PROFILES:
        h_type = "Landslide"

    profile = HAZARD_PROFILES.get(h_type, HAZARD_PROFILES["Landslide"])
    chain = CASCADING_CHAINS.get(h_type, CASCADING_CHAINS["Landslide"])

    # Determine risk multiplier based on severity
    sev = severity.upper()
    active_stages = len(chain) if sev in ["CRITICAL", "HIGH"] else max(2, len(chain) - 2)

    # Preparedness & Action Recommendations
    recommendations = {
        "Landslide": [
            "Evacuate vulnerable foothill settlements to designated high-ground shelters",
            "Pre-position heavy earthmoving machinery at vulnerable NH corridors (Rangpo, Ramban)",
            "Issue emergency transit advisories and halt night-time mountain highway traffic",
            "Establish 24x7 gauge monitoring on mountain streams for dam breach indicators"
        ],
        "Flood": [
            "Activate multi-purpose cyclone/flood shelters with dry ration reserves",
            "Deploy motorized inflatable rescue boats (IRBs) to low-lying river wards",
            "Distribute water purification tablets (Halazone) and chlorine stocks",
            "Cut power to submerged substations to prevent widespread electrocution"
        ],
        "Earthquake": [
            "Mobilize Urban Search & Rescue (USAR) teams with canine and acoustic search equipment",
            "Designate open municipal grounds as emergency medical triage & staging zones",
            "Shut off main urban gas conduits and inspect water reservoirs for structural cracks",
            "Prepare for mountain road clearing due to co-seismic rockfall blockages"
        ],
        "Cyclone": [
            "Enforce mandatory evacuation of vulnerable coastal/lowland dwellings within 24h",
            "Trim high-tension adjoining trees and secure billboard hoardings",
            "Pre-stage satellite communication terminals (SATPHONE/HAM radio) for blackout resilience",
            "Stock auxiliary diesel fuel at district civil hospitals for generator continuity"
        ],
        "Forest Fire": [
            "Create mechanical firebreaks (trenching) ahead of advancing fire front",
            "Evacuate leeward settlements facing dense toxic smoke plumes",
            "Issue N95 respiratory protection advisories to surrounding communities",
            "Flag burned hillsides as high-priority mudslide hazard zones for incoming monsoon season"
        ]
    }

    return {
        "hazard_type": h_type,
        "severity": sev,
        "location": location,
        "icon": profile["icon"],
        "hazard_description": profile["description"],
        "primary_triggers": profile["primary_triggers"],
        "critical_regions": profile["critical_regions"],
        "monitoring_sensors": profile["monitoring_sensors"],
        "cascading_chain": chain[:active_stages],
        "total_stages": len(chain[:active_stages]),
        "recommended_actions": recommendations.get(h_type, recommendations["Landslide"]),
        "secondary_hazard_alert": f"High probability of {chain[1]['phenomenon']} within 6 to 18 hours of primary event onset." if len(chain) > 1 else "Monitor for secondary impacts."
    }


def evaluate_early_warning_rules(
    hazard_type: str,
    risk_level: str,
    location: str,
    affected_pop: int = 100,
    details: str = ""
) -> Dict[str, Any]:
    """Evaluate automated early warning escalation rules and channel dispatch configuration.
    
    Escalation Matrix:
    - LOW: Routine monitoring bulletin, automated log, no public broadcast.
    - MODERATE: Internal monitoring notification to duty responders.
    - HIGH: Multi-channel alert (In-App, SMS, Email to emergency responders).
    - CRITICAL: Requires supervisor human approval before broadcast (Status: DRAFT / PENDING_APPROVAL).
    """
    rl = risk_level.upper()
    
    if rl == "CRITICAL":
        requires_approval = True
        status = "PENDING_SUPERVISOR_APPROVAL"
        target_audience = "All Responders, District Magistrate, Civil Defense, Public Siren"
        channels = ["In-App Alert", "Emergency SMS Broadcast", "CAP Push Notification", "Civil Siren Activation"]
        escalation_note = "CRITICAL escalation: Public emergency sirens & mass SMS broadcast require authorized Commander/Supervisor verification before release."
    elif rl == "HIGH":
        requires_approval = False
        status = "BROADCAST_ACTIVE"
        target_audience = "Emergency Response Units, NDRF/SDRF Battalions, Hospital Triage"
        channels = ["In-App Alert", "SMS Notification", "Priority Email Dispatch"]
        escalation_note = "HIGH alert automatically dispatched to on-duty emergency responders and medical centers."
    elif rl == "MODERATE":
        requires_approval = False
        status = "INTERNAL_MONITORING"
        target_audience = "Duty Watch Officers, Sector Coordinators"
        channels = ["In-App Alert", "Internal Bulletin"]
        escalation_note = "MODERATE alert posted for internal situational tracking and resource readiness."
    else: # LOW
        requires_approval = False
        status = "ROUTINE_MONITORING"
        target_audience = "Environmental Watch Analysts"
        channels = ["System Log"]
        escalation_note = "Routine environmental observation recorded. No emergency broadcast required."

    alert_code = f"WRN-{datetime.utcnow().year}-{datetime.utcnow().strftime('%m%d%H%M')}"

    return {
        "alert_code": alert_code,
        "hazard_type": hazard_type,
        "risk_level": rl,
        "location": location,
        "affected_population": affected_pop,
        "status": status,
        "requires_approval": requires_approval,
        "target_audience": target_audience,
        "channels": channels,
        "escalation_note": escalation_note,
        "message": details or f"Early Warning Alert: {rl} risk {hazard_type} projected in {location}. Immediate situational readiness advised.",
        "created_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    }
