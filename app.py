import os
import json
import streamlit as st
import pandas as pd
import re
import math
import requests
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
from api_client import api_client
from citizen_dashboard import CITIZEN_PAGES, render_citizen_page
from backend.services.lifecycle import (
    LIFECYCLE_STAGES,
    STAGE_DETAILS,
    get_stage_index,
    get_next_valid_stages,
    format_lifecycle_badge
)
from backend.services.image_analyzer import analyze_disaster_image
from backend.services.verification_engine import evaluate_verification_confidence, find_incident_clusters
from backend.services.routing_and_resources import (
    plan_evacuation_route,
    forecast_disaster_impact,
    find_optimal_resources,
    ROAD_NODES,
    EMERGENCY_FACILITIES,
    _ACTIVE_ROAD_CLOSURES
)
from backend.services.multi_disaster import (
    analyze_cascading_disaster,
    evaluate_early_warning_rules,
    HAZARD_PROFILES,
    CASCADING_CHAINS
)
from backend.services.ingestion import (
    ingest_regional_telemetry,
    ingest_all_monitoring_hubs,
    ingest_live_seismic_feed,
    get_ingestion_pipeline_health
)
from backend.services.ingestion_v2 import (
    ingest_all_hubs as ingest_all_hubs_v2,
    ingest_forecast,
    ingest_nasa_precipitation,
    get_pipeline_health as get_pipeline_health_v2,
    MONITORING_HUBS as MONITORING_HUBS_V2,
)
from backend.services.data_sources.open_meteo_client import (
    fetch_daily_forecast,
    fetch_current_weather,
)
from backend.services.data_sources.nasa_client import fetch_nasa_power_precipitation
from backend.services.data_sources.copernicus_dem_client import fetch_elevation_open_meteo
from backend.services.data_sources.nrsc_bhuvan_client import check_bhuvan_wms_connectivity
from backend.services.data_sources.landslide_validator import validate_landslide_csv
from backend.services.env_ml_connector import run_live_prediction, run_all_hub_predictions
from PIL import Image


# ============================================================
# FIX HTML RENDERING
# ============================================================
#
# BUG FIX EXPLANATION:
# The original code used textwrap.dedent(), which only strips the
# COMMON leading whitespace shared by every line in a string. Because
# the HTML strings in this file are written inline inside deeply
# nested functions / with-blocks, their indentation varies a lot from
# line to line. dedent() could not fully remove it, so many lines
# stayed indented by 4+ spaces. Streamlit's Markdown parser treats any
# line indented by 4+ spaces as a fenced code block, so instead of
# rendering as HTML, it was displayed as literal escaped text.
#
# THE FIX: strip leading whitespace from EVERY individual line (not
# just the shared prefix). HTML doesn't care about whitespace between
# tags, so this is safe and guarantees no line is ever left indented
# enough to be mistaken for a code block.

def _delined(body):
    """Strip leading whitespace from every line of an HTML string."""
    if isinstance(body, str):
        return "\n".join(line.lstrip() for line in body.split("\n"))
    return body


_original_markdown = st.markdown

def fixed_markdown(body, *args, **kwargs):

    if kwargs.get("unsafe_allow_html", False):
        body = _delined(body)

    return _original_markdown(
        body,
        *args,
        **kwargs
    )

st.markdown = fixed_markdown


# st.sidebar is a SEPARATE DeltaGenerator object with its own bound
# `markdown` method — patching st.markdown above does NOT affect
# st.sidebar.markdown. Every st.sidebar.markdown(..., unsafe_allow_html=True)
# call (logo, "logged in as" box, system status pill, etc.) needs its
# own patch, or it keeps using the original, un-fixed method.

_original_sidebar_markdown = st.sidebar.markdown

def fixed_sidebar_markdown(body, *args, **kwargs):

    if kwargs.get("unsafe_allow_html", False):
        body = _delined(body)

    return _original_sidebar_markdown(
        body,
        *args,
        **kwargs
    )

st.sidebar.markdown = fixed_sidebar_markdown


# ============================================================
# GEOSHIELD
# ============================================================

st.set_page_config(
    page_title="GEOSHIELD | AI Geospatial Disaster Intelligence",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================
# UI / UX DESIGN
# ============================================================

st.markdown("""
<style>

@import url(
'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap'
);

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

.stApp {
    background: #07111f;
    color: #e5e7eb;
}

[data-testid="stSidebar"] {
    background: #0b1728;
    border-right: 1px solid #1e334d;
}

[data-testid="stSidebar"] * {
    color: #dbeafe;
}

.block-container {
    max-width: 1450px;
    padding-top: 1.5rem;
}

/* HERO */

.hero {
    background: linear-gradient(
        135deg,
        #0b1f38 0%,
        #102e4d 55%,
        #123d5a 100%
    );

    border: 1px solid #24496b;
    border-radius: 22px;
    padding: 24px 28px;
    margin-bottom: 20px;
}

.hero h1 {
    margin: 0;
    font-size: 2.2rem;
    color: #f8fafc;
}

.hero p {
    margin: 7px 0 0;
    color: #a9c3dd;
    font-size: .95rem;
}

/* SECTION */

.section-title {
    font-size: 1.15rem;
    font-weight: 800;
    color: #f8fafc;
    margin: 8px 0 12px;
}

/* CARDS */

.card {
    background: #0d1b2d;
    border: 1px solid #1d344d;
    border-radius: 18px;
    padding: 18px;
    margin-bottom: 14px;
}

/* METRICS */

.metric {
    background: #0d1b2d;
    border: 1px solid #1d344d;
    border-radius: 16px;
    padding: 17px 18px;
}

.metric-value {
    font-size: 1.75rem;
    font-weight: 800;
    color: #f8fafc;
}

.metric-label {
    color: #89a4bf;
    font-size: .76rem;
    font-weight: 600;
    margin-top: 3px;
}

/* INCIDENT */

.critical {
    border-left: 5px solid #ef4444;
}

.high {
    border-left: 5px solid #f59e0b;
}

.medium {
    border-left: 5px solid #38bdf8;
}

/* PILLS */

.pill {
    display: inline-block;
    padding: 4px 9px;
    border-radius: 999px;
    font-size: .72rem;
    font-weight: 800;
    margin-right: 6px;
}

.pill-red {
    background: #3a151b;
    color: #fca5a5;
}

.pill-orange {
    background: #3b2910;
    color: #fcd34d;
}

.pill-blue {
    background: #102b43;
    color: #7dd3fc;
}

.pill-green {
    background: #102e24;
    color: #86efac;
}

/* AI */

.ai-result {
    background: linear-gradient(
        135deg,
        #0c2439,
        #0c1a2c
    );

    border: 1px solid #245477;
    border-radius: 20px;
    padding: 22px;
    margin-top: 16px;
}

.ai-title {
    font-size: 1.1rem;
    font-weight: 800;
    color: #e0f2fe;
}

.muted {
    color: #8fa9c2;
    font-size: .82rem;
}

/* LOGIN */

.login-card {
    max-width: 560px;
    margin: 25px auto;

    background: #071224;
    color: #ffffff;

    border: 1px solid #1e3a5f;
    border-radius: 20px;
    padding: 32px;

    box-shadow: 0 20px 60px rgba(0, 240, 255, 0.08);
}

.login-logo {
    text-align: center;
    font-size: 52px;
    margin-bottom: 6px;
}

.login-title {
    text-align: center;
    font-size: 2.3rem;
    font-weight: 800;
    letter-spacing: 2px;
    color: #ffffff;
}

.login-sub {
    text-align: center;
    color: #94a3b8;
    font-size: .85rem;
    margin-bottom: 16px;
}

/* BUTTONS */

.stButton > button {
    border-radius: 11px;
    font-weight: 700;
    min-height: 42px;
}

/* STREAMLIT METRIC */

div[data-testid="stMetric"] {
    background: #0d1b2d;
    border: 1px solid #1d344d;
    border-radius: 15px;
    padding: 12px;
}

</style>
""", unsafe_allow_html=True)
# ============================================================
# SESSION STATE
# ============================================================

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if "username" not in st.session_state:
    st.session_state.username = None

if "role" not in st.session_state:
    st.session_state.role = None

if "last_analysis" not in st.session_state:
    st.session_state.last_analysis = None


# ============================================================
# DISASTER LOCATION DATABASE
# Prototype data note: No government incident records are used in this prototype.
# ============================================================

LOCATION_COORDINATES = {

    "sikkim": (27.5330, 88.5122),
    "arunachal pradesh": (28.2180, 94.7278),
    "assam": (26.2006, 92.9376),
    "meghalaya": (25.4670, 91.3662),
    "nagaland": (26.1584, 94.5624),
    "manipur": (24.6637, 93.9063),
    "mizoram": (23.1645, 92.9376),
    "tripura": (23.9408, 91.9882),
    "jammu & kashmir": (33.7782, 76.5762)

}


# ============================================================
# EMERGENCY RESOURCE DATABASE
# ============================================================

RESOURCES = [

    {
        "name": "NER Rescue Team A",
        "type": "Rescue Team",
        "location": "Sikkim",
        "lat": 27.5330,
        "lon": 88.5122,
        "capacity": 10,
        "status": "AVAILABLE"
    },

    {
        "name": "Mountain Rescue Team B",
        "type": "Rescue Team",
        "location": "Arunachal Pradesh",
        "lat": 28.2180,
        "lon": 94.7278,
        "capacity": 8,
        "status": "AVAILABLE"
    },

    {
        "name": "Emergency Medical Unit",
        "type": "Medical Unit",
        "location": "Meghalaya",
        "lat": 25.4670,
        "lon": 91.3662,
        "capacity": 40,
        "status": "AVAILABLE"
    },

    {
        "name": "Emergency Shelter 01",
        "type": "Shelter",
        "location": "Mizoram",
        "lat": 23.1645,
        "lon": 92.9376,
        "capacity": 200,
        "status": "AVAILABLE"
    },

    {
        "name": "Rapid Response Unit",
        "type": "Rescue Team",
        "location": "Manipur",
        "lat": 24.6637,
        "lon": 93.9063,
        "capacity": 7,
        "status": "BUSY"
    },

    {
        "name": "Mountain Response Unit",
        "type": "Rescue Team",
        "location": "Jammu & Kashmir",
        "lat": 33.7782,
        "lon": 76.5762,
        "capacity": 8,
        "status": "AVAILABLE"
    }

]


# ============================================================
# INCIDENT & RESOURCE PERSISTENCE ADAPTER (GEOSHIELD / DRISHTI 2.0)
# ============================================================

def load_live_incidents(force_refresh=False):
    if "incidents" not in st.session_state or force_refresh:
        raw_incidents = api_client.get_incidents()
        if api_client.last_error and not raw_incidents:
            st.warning("Connecting to GEOSHIELD backend service. Live incidents will appear once the backend responds.")
            return st.session_state.get("incidents", [])
        inc_list = []
        for inc in raw_incidents:
            lifecycle = inc.get("status", "REPORTED")
            inc_dict = {
                "id": inc.get("incident_code") or f"INC-{inc.get('id', 1000)}",
                "db_id": inc.get("id"),
                "type": inc.get("disaster_type", "Landslide"),
                "location": inc.get("location", "Unknown"),
                "lat": float(inc.get("latitude") or 0.0),
                "lon": float(inc.get("longitude") or 0.0),
                "severity": (inc.get("severity") or "MODERATE").upper(),
                "priority": inc.get("priority", "Normal"),
                "confidence": int(inc.get("verification_confidence") or 80),
                "affected": int(inc.get("affected_people") or 0),
                "status": "ACTIVE" if lifecycle not in ["RESOLVED", "ARCHIVED"] else lifecycle,
                "lifecycle_status": lifecycle,
                "description": inc.get("description", ""),
                "source": inc.get("source", "Citizen Report"),
                "time": inc.get("created_at", "Recently")[:16].replace("T", " ") if inc.get("created_at") else "Recently",
                "verification_status": inc.get("verification_status", "PENDING"),
                "evidence_count": inc.get("evidence_count", 1),
                "assigned_resource_id": inc.get("assigned_resource_id"),
                "photo_path": inc.get("photo_path")
            }
            inc_list.append(inc_dict)
        st.session_state.incidents = inc_list
    return st.session_state.incidents


def load_live_resources(force_refresh=False):
    if "resources_data" not in st.session_state or force_refresh:
        raw_res = api_client.get_resources()
        if api_client.last_error and not raw_res:
            return st.session_state.get("resources_data", [])
        st.session_state.resources_data = [
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "type": r.get("resource_type"),
                "location": r.get("location"),
                "lat": float(r.get("latitude") or 0.0),
                "lon": float(r.get("longitude") or 0.0),
                "capacity": int(r.get("available_capacity", r.get("total_capacity", 10))),
                "total_capacity": int(r.get("total_capacity", 10)),
                "status": r.get("status", "AVAILABLE"),
                "contact": r.get("contact_phone", "")
            }
            for r in raw_res
        ]
    return st.session_state.resources_data


if "incidents" not in st.session_state:
    load_live_incidents(force_refresh=True)

if "resources_data" not in st.session_state:
    load_live_resources(force_refresh=True)


# ============================================================
# AI INCIDENT ANALYSIS ENGINE
# ============================================================

def extract_location(text):

    text = text.lower()

    for location in LOCATION_COORDINATES:

        if location in text:

            return location.title()

    return "Location Pending Verification"


# ------------------------------------------------------------


def detect_disaster_type(text):

    text = text.lower()

    disaster_keywords = {

        "Flood": [
            "flood",
            "flooding",
            "waterlogging",
            "water entered",
            "overflow",
            "inundation"
        ],

        "Landslide": [
            "landslide",
            "mudslide",
            "rockfall",
            "slope failure"
        ],

        "Earthquake": [
            "earthquake",
            "tremor",
            "shaking",
            "magnitude"
        ],

        "Fire": [
            "fire",
            "flames",
            "smoke",
            "burning"
        ],

        "Cyclone": [
            "cyclone",
            "storm",
            "strong winds"
        ]

    }


    scores = {}

    for disaster, keywords in disaster_keywords.items():

        score = 0

        for keyword in keywords:

            if keyword in text:

                score += 1

        scores[disaster] = score


    detected = max(
        scores,
        key=scores.get
    )


    if scores[detected] == 0:

        return "Other"

    return detected


# ------------------------------------------------------------


def calculate_severity(text):

    text = text.lower()


    critical_keywords = [

        "trapped",
        "missing",
        "collapsed",
        "deaths",
        "dead",
        "fatal",
        "injured",
        "urgent",
        "rescue",
        "stranded",
        "life threatening"

    ]


    high_keywords = [

        "severe",
        "blocked",
        "danger",
        "families",
        "houses",
        "rapid",
        "evacuate",
        "evacuation",
        "major damage"

    ]


    critical_score = 0

    high_score = 0


    for word in critical_keywords:

        if word in text:

            critical_score += 1


    for word in high_keywords:

        if word in text:

            high_score += 1


    # -------------------------

    if critical_score >= 2:

        return "CRITICAL", 95


    elif critical_score >= 1:

        return "HIGH", 89


    elif high_score >= 2:

        return "HIGH", 87


    elif high_score >= 1:

        return "MEDIUM", 82


    else:

        return "LOW", 75


# ------------------------------------------------------------


def estimate_affected_people(text):

    numbers = re.findall(
        r'\b\d{1,6}\b',
        text
    )


    for number in numbers:

        value = int(number)

        if 1 <= value <= 100000:

            return value


    return 50


# ------------------------------------------------------------


def generate_response(severity):

    if severity == "CRITICAL":

        return [

            "🚑 Dispatch nearest rescue team immediately",

            "🏥 Prioritize hospital capacity",

            "🏠 Activate nearest emergency shelter",

            "📢 Issue targeted emergency alert",

            "🚧 Restrict access to affected zone"

        ]


    elif severity == "HIGH":

        return [

            "🚑 Deploy response resources",

            "🏥 Check nearby medical capacity",

            "🏠 Prepare evacuation shelter",

            "📡 Request additional field reports"

        ]


    elif severity == "MEDIUM":

        return [

            "👁️ Continue monitoring",

            "📡 Collect additional reports",

            "🚨 Keep response team on standby"

        ]


    else:

        return [

            "👁️ Monitor incident",

            "📡 Request additional evidence"

        ]


# ------------------------------------------------------------


from backend.services.nlp_analyzer import analyze_incident as nlp_analyze_incident, check_potential_duplicate
from backend.services.environmental import get_all_regional_assessments, get_regional_environmental_data

def analyze_incident(report):
    res = nlp_analyze_incident(report)
    res["response"] = generate_response(res["severity"])
    sig_tuples = []
    for s in res.get("signals", []):
        sig_tuples.append(("NLP Signal", s))
    if not sig_tuples:
        sig_tuples.append(("NLP Signal", "Context Extracted Successfully"))
    res["signals"] = sig_tuples
    return res


# ============================================================
# ADD INCIDENT TO COMMAND CENTER
# ============================================================

def add_incident_to_command_center(
    analysis,
    original_report,
    photo_path=None
):
    incident_data = {
        "title": f"{analysis['type']} Incident in {analysis['location']}",
        "description": original_report,
        "disaster_type": analysis["type"],
        "location": analysis["location"],
        "latitude": float(analysis.get("lat") or 0.0),
        "longitude": float(analysis.get("lon") or 0.0),
        "severity": analysis.get("severity", "MODERATE").upper(),
        "priority": analysis.get("priority", "Normal"),
        "affected_people": int(analysis.get("affected") or 0),
        "source": "Citizen Emergency Report" if "citizen" in str(st.session_state.get("role", "")).lower() else "AI Incident Analyzer",
        "reporter_name": st.session_state.get("username", "Observer"),
        "photo_path": photo_path
    }

    result = api_client.create_incident(incident_data)
    incident_id = result.get("incident_code") or f"INC-{result.get('id', 1045)}"

    # Refresh live cache
    load_live_incidents(force_refresh=True)

    return incident_id

# ============================================================
# AI RESOURCE MATCHING
# ============================================================

def calculate_distance_km(lat1, lon1, lat2, lon2):

    radius = 6371

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)

    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2) ** 2
        +
        math.cos(phi1)
        * math.cos(phi2)
        * math.sin(delta_lambda / 2) ** 2
    )

    return 2 * radius * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a)
    )


def recommend_resources(incident):
    live_res = load_live_resources()
    active_pool = live_res if live_res else RESOURCES

    incident_lat = incident.get("lat") or incident.get("latitude") or 0.0
    incident_lon = incident.get("lon") or incident.get("longitude") or 0.0
    incident_location = incident.get("location", "").lower()

    available_rescue = [
        resource
        for resource in active_pool
        if ("rescue" in resource.get("type", "").lower() or "team" in resource.get("type", "").lower() or "ndrf" in resource.get("name", "").lower() or "sdrf" in resource.get("name", "").lower())
        and resource.get("status") in ["AVAILABLE", "RESERVED"]
    ]

    scored_rescue = []
    for resource in available_rescue:
        r_lat = resource.get("lat") or resource.get("latitude") or 0.0
        r_lon = resource.get("lon") or resource.get("longitude") or 0.0
        distance = calculate_distance_km(
            incident_lat,
            incident_lon,
            r_lat,
            r_lon
        )
        location_bonus = 2 if resource.get("location", "").lower() == incident_location else 0
        score = location_bonus + (1 / (distance + 0.5))
        scored_rescue.append((score, distance, resource))

    scored_rescue.sort(key=lambda item: item[0], reverse=True)

    rescue_team = scored_rescue[0][2] if scored_rescue else None
    rescue_distance = scored_rescue[0][1] if scored_rescue else None

    hospitals = [
        resource
        for resource in active_pool
        if ("hospital" in resource.get("type", "").lower() or "medical" in resource.get("type", "").lower())
        and resource.get("status") in ["AVAILABLE", "RESERVED"]
    ]

    scored_hospitals = []
    for resource in hospitals:
        r_lat = resource.get("lat") or resource.get("latitude") or 0.0
        r_lon = resource.get("lon") or resource.get("longitude") or 0.0
        distance = calculate_distance_km(
            incident_lat,
            incident_lon,
            r_lat,
            r_lon
        )
        scored_hospitals.append((distance, resource))

    scored_hospitals.sort(key=lambda item: item[0])
    hospital = scored_hospitals[0][1] if scored_hospitals else None
    hospital_distance = scored_hospitals[0][0] if scored_hospitals else None

    shelters = [
        resource
        for resource in active_pool
        if ("shelter" in resource.get("type", "").lower() or "camp" in resource.get("type", "").lower())
        and resource.get("status") in ["AVAILABLE", "RESERVED"]
    ]

    scored_shelters = []
    for resource in shelters:
        r_lat = resource.get("lat") or resource.get("latitude") or 0.0
        r_lon = resource.get("lon") or resource.get("longitude") or 0.0
        distance = calculate_distance_km(
            incident_lat,
            incident_lon,
            r_lat,
            r_lon
        )
        scored_shelters.append((distance, resource))

    scored_shelters.sort(key=lambda item: item[0])
    shelter = scored_shelters[0][1] if scored_shelters else None
    shelter_distance = scored_shelters[0][0] if scored_shelters else None

    eta_minutes = None
    if rescue_distance is not None:
        eta_minutes = max(5, round(rescue_distance / 0.45))

    return {
        "rescue_team": rescue_team,
        "rescue_distance": rescue_distance,
        "eta_minutes": eta_minutes,
        "hospital": hospital,
        "hospital_distance": hospital_distance,
        "shelter": shelter,
        "shelter_distance": shelter_distance
    }

# ============================================================
# LOGIN PAGE
# ============================================================

def _validate_client_password(password: str, role: str) -> str | None:
    """Client-side pre-validation matching backend password policy."""
    if not password:
        return "Password is required."
    if role in ("Administrator", "Emergency Responder"):
        if len(password) < 12:
            return f"{role} passwords must be at least 12 characters long."
        if not re.search(r"[A-Z]", password):
            return f"{role} passwords must include at least one uppercase letter."
        if not re.search(r"[a-z]", password):
            return f"{role} passwords must include at least one lowercase letter."
        if not re.search(r"[0-9]", password):
            return f"{role} passwords must include at least one number."
        if not re.search(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>/?~`]", password):
            return f"{role} passwords must include at least one special character."
    else:
        if len(password) < 8:
            return "Citizen passwords must be at least 8 characters long."
        if not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
            return "Citizen passwords must include at least one letter and one number."
    return None


def login_page():
    setup_status = api_client.check_setup_status()
    admin_needed = not setup_status.get("admin_configured", True)

    st.markdown(
        """
        <div class="login-card">
            <div class="login-logo">🛡️ 🌐</div>
            <div class="login-title">GEOSHIELD</div>
            <div class="login-sub">
                <span style="font-weight:700; color:#cbd5e1; letter-spacing:1px;">AI-POWERED GEOSPATIAL DISASTER INTELLIGENCE</span><br>
                <span style="color:#00f0ff; font-weight:700; font-size:13px; letter-spacing:0.5px;">"Predict. Protect. Respond."</span>
            </div>
            <p style="color:#94a3b8; font-size:12.5px; text-align:center; line-height:1.5; margin-bottom:18px;">
                An intelligent disaster intelligence and emergency coordination platform designed to predict environmental risks, monitor emergencies and support faster response decisions.
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )

    if st.session_state.get("session_notice"):
        st.warning(st.session_state.pop("session_notice"))

    if admin_needed:
        st.warning("⚠️ **Initial Security Setup Required:** No active Administrator account exists. Provision the primary EOC Administrator below.")
        with st.form("initial_admin_setup_form"):
            st.markdown("### 🛡️ Initial Administrator Provisioning")
            init_u = st.text_input("Administrator Username", value="admin")
            init_p = st.text_input(
                "Master Password",
                type="password",
                placeholder="Min 12 chars: upper, lower, number & symbol",
            )
            init_p_confirm = st.text_input("Confirm Master Password", type="password")
            init_name = st.text_input("Commander / Officer Full Name", value="Chief Disaster Operations Officer")
            init_email = st.text_input("Official Command Email", value="admin@geoshield.gov.in")
            init_btn = st.form_submit_button("🚀 INITIALIZE MASTER ADMINISTRATOR", type="primary", use_container_width=True)
            if init_btn:
                pwd_err = _validate_client_password(init_p, "Administrator")
                if not init_u.strip() or len(init_u.strip()) < 3:
                    st.error("Username must be at least 3 characters.")
                elif pwd_err:
                    st.error(pwd_err)
                elif init_p != init_p_confirm:
                    st.error("Passwords do not match.")
                else:
                    with st.spinner("Provisioning Administrator account..."):
                        res = api_client.setup_initial_admin({
                            "username": init_u.strip(),
                            "password": init_p,
                            "full_name": init_name,
                            "email": init_email
                        })
                    if res.get("success"):
                        st.success(f"✓ Master Administrator '{init_u.strip()}' initialized with PBKDF2-HMAC-SHA256 hashing!")
                        st.rerun()
                    else:
                        st.error(res.get("error", "Failed to initialize administrator."))
        return

    tab_login, tab_register, tab_reset = st.tabs([
        "🔐 Secure Terminal Access",
        "🆕 Citizen Registration",
        "🔄 Password Recovery",
    ])

    with tab_login:
        username = st.text_input(
            "Username",
            placeholder="Enter your GEOSHIELD username",
            key="login_user_input"
        )

        col_p1, col_p2 = st.columns([3, 1])
        with col_p2:
            show_pwd = st.checkbox("Show", key="chk_show_pwd")
        with col_p1:
            password = st.text_input(
                "Password",
                type="text" if show_pwd else "password",
                placeholder="Enter your security passphrase",
                key="login_pwd_input"
            )

        st.checkbox("Maintain workstation session (24h token)", value=False, key="chk_rem_me")
        st.write("")

        if st.button("🛡️  ENTER GEOSHIELD", use_container_width=True, type="primary"):
            if not username.strip():
                st.error("Please enter your username.")
            elif not password:
                st.error("Please enter your password.")
            else:
                with st.spinner("Authenticating with GEOSHIELD Security Gateway..."):
                    auth_res = api_client.login(username=username, password=password)

                if auth_res.get("success"):
                    user_info = auth_res.get("user", {})
                    st.session_state.logged_in = True
                    st.session_state.username = user_info.get("username", username.strip().lower())
                    st.session_state.role = user_info.get("role", "Citizen")
                    st.session_state.user_data = user_info
                    st.session_state.auth_token = auth_res.get("token")
                    api_client.set_token(st.session_state.auth_token)
                    load_live_incidents(force_refresh=True)
                    load_live_resources(force_refresh=True)
                    st.success(f"✓ Authenticated as {user_info.get('full_name', username)} ({user_info.get('role')})")
                    st.rerun()
                else:
                    st.error(auth_res.get("error", "Authentication failed. Please verify your credentials."))

    with tab_register:
        st.markdown("#### 🆕 Account Registration")
        st.caption(
            "Citizens gain immediate access. Emergency Responders require Organization + Duty ID "
            "and Administrator approval; Administrators require a valid Invite Token or Administrator approval."
        )
        reg_role = st.selectbox(
            "Select Account Role",
            ["Citizen", "Emergency Responder", "Administrator"],
            key="reg_role_select"
        )
        with st.form("role_register_form"):
            reg_u = st.text_input("Choose Username", placeholder="Min 3 characters")
            reg_name = st.text_input("Full Name", placeholder="Your full name")
            reg_email = st.text_input("Email Address", placeholder="name@example.com")
            reg_org = st.text_input(
                "Organization / Agency / District",
                value="Community Observer Network" if reg_role == "Citizen" else "",
                placeholder="e.g. NDRF / SDRF / District EOC"
            )
            reg_duty_id = ""
            reg_invite = ""
            if reg_role == "Emergency Responder":
                reg_duty_id = st.text_input("Official Duty / Badge ID", placeholder="e.g. NDRF-NER-402")
            elif reg_role == "Administrator":
                reg_invite = st.text_input(
                    "Administrator Invite Token (optional — leave blank for Approval Hold)",
                    type="password"
                )
            pwd_hint = (
                "Min 8 chars with letter & number"
                if reg_role == "Citizen"
                else "Min 12 chars: upper, lower, digit & symbol"
            )
            reg_p = st.text_input("Password", type="password", placeholder=pwd_hint)
            reg_p2 = st.text_input("Confirm Password", type="password")
            reg_btn = st.form_submit_button(f"Register as {reg_role}", type="primary", use_container_width=True)
            if reg_btn:
                pwd_err = _validate_client_password(reg_p, reg_role)
                if len(reg_u.strip()) < 3:
                    st.error("Username must be at least 3 characters.")
                elif pwd_err:
                    st.error(pwd_err)
                elif reg_p != reg_p2:
                    st.error("Passwords do not match.")
                elif reg_role == "Emergency Responder" and (not reg_org.strip() or not reg_duty_id.strip()):
                    st.error("Emergency Responder registration requires Organization/Agency and Duty ID.")
                else:
                    with st.spinner(f"Submitting {reg_role} registration..."):
                        reg_res = api_client.register_account({
                            "username": reg_u.strip(),
                            "password": reg_p,
                            "role": reg_role,
                            "full_name": reg_name.strip() or reg_u.strip(),
                            "email": reg_email.strip(),
                            "organization": reg_org.strip(),
                            "duty_id": reg_duty_id.strip(),
                            "invite_token": reg_invite.strip(),
                        })
                    if reg_res.get("success"):
                        u_obj = reg_res.get("user", {})
                        if u_obj.get("approval_status") == "PENDING_APPROVAL":
                            st.info(
                                f"⏳ {reg_role} request for '{reg_u.strip().lower()}' submitted in **Pending Approval** state. "
                                "An Administrator must approve it before sign-in."
                            )
                        else:
                            st.success(f"✓ {reg_role} account '{reg_u.strip().lower()}' created! Switch to Secure Terminal Access to sign in.")
                    else:
                        st.error(reg_res.get("error", "Registration failed."))

    with tab_reset:
        st.markdown("#### 🔑 Account Password Recovery")
        st.caption("Self-service password recovery using cryptographically signed 15-minute tokens.")

        reset_step = st.radio(
            "Recovery Step",
            ["1. Request Recovery Token", "2. Submit New Password with Token"],
            horizontal=True
        )

        if "1" in reset_step:
            reset_uname = st.text_input("Enter your account username", placeholder="e.g. responder", key="reset_user_req")
            if st.button("Generate Recovery Token", key="btn_gen_token"):
                if not reset_uname.strip():
                    st.error("Please specify your username.")
                else:
                    with st.spinner("Generating signed recovery token..."):
                        res_tok = api_client.forgot_password(reset_uname)
                    if "reset_token" in res_tok:
                        st.success("✓ Recovery Token generated! (Valid for 15 minutes)")
                        st.code(res_tok["reset_token"])
                        st.info("Copy this token and proceed to Step 2 to set your new password.")
                    else:
                        st.info(res_tok.get("message", "If this account exists, a recovery token has been generated."))
        else:
            recov_tok = st.text_input("Paste Recovery Token", key="recov_token_input")
            col_rp1, col_rp2 = st.columns([3, 1])
            with col_rp2:
                show_rpwd = st.checkbox("Show", key="chk_show_reset_pwd")
            with col_rp1:
                new_pwd = st.text_input(
                    "Enter New Password",
                    type="text" if show_rpwd else "password",
                    placeholder="Privileged roles: min 12 chars (Aa1!)",
                    key="recov_new_pwd"
                )
            if st.button("Confirm Password Reset", type="primary", key="btn_confirm_pwd_reset"):
                if not recov_tok.strip() or not new_pwd:
                    st.error("Token and new password are required.")
                else:
                    with st.spinner("Verifying token and updating password..."):
                        reset_res = api_client.reset_password(recov_tok.strip(), new_pwd)
                    if reset_res.get("success"):
                        st.success("✓ Password successfully reset! You can now sign in.")
                    else:
                        st.error(reset_res.get("error", "Failed to reset password."))


def mandatory_password_change_page():
    """Block dashboard access until a seeded/flagged account updates its password."""
    user_data = st.session_state.get("user_data") or {}
    role = st.session_state.get("role", "Citizen")
    username = st.session_state.get("username", "")

    st.markdown(
        """
        <div class="login-card">
            <div class="login-logo">🔐 🛡️</div>
            <div class="login-title">PASSWORD UPDATE REQUIRED</div>
            <div class="login-sub">GEOSHIELD MANDATORY SECURITY ROTATION</div>
        </div>
        """,
        unsafe_allow_html=True
    )
    st.warning(
        f"Account **{username}** (`{role}`) is flagged with `must_change_password=True`. "
        "You must set a strong personal password before accessing GEOSHIELD operations."
    )

    if role in ("Administrator", "Emergency Responder"):
        st.info("Policy: Minimum **12 characters**, including uppercase, lowercase, digit, and special character.")
    else:
        st.info("Policy: Minimum **8 characters**, including at least one letter and one digit.")

    with st.form("mandatory_pwd_change_form"):
        cur_p = st.text_input("Current Password", type="password")
        show_new = st.checkbox("Show new password")
        new_p = st.text_input("New Password", type="text" if show_new else "password")
        new_p2 = st.text_input("Confirm New Password", type="text" if show_new else "password")
        sub_btn = st.form_submit_button("Update Password & Continue", type="primary", use_container_width=True)

        if sub_btn:
            pwd_err = _validate_client_password(new_p, role)
            if not cur_p:
                st.error("Current password is required.")
            elif pwd_err:
                st.error(pwd_err)
            elif new_p != new_p2:
                st.error("New passwords do not match.")
            else:
                with st.spinner("Updating password..."):
                    res = api_client.change_password(
                        current_password=cur_p,
                        new_password=new_p,
                        token=st.session_state.get("auth_token"),
                    )
                if res.get("success"):
                    user_data["must_change_password"] = False
                    st.session_state.user_data = user_data
                    st.success("✓ Password updated! Redirecting to your GEOSHIELD workspace...")
                    st.rerun()
                else:
                    st.error(res.get("error", "Failed to update password."))

    if st.button("↪ Logout", key="btn_logout_pending_change"):
        api_client.logout(st.session_state.get("auth_token"))
        st.session_state.logged_in = False
        st.session_state.username = None
        st.session_state.role = None
        st.session_state.user_data = None
        st.session_state.auth_token = None
        st.rerun()


# ============================================================
# SIDEBAR NAVIGATION
# ============================================================

def sidebar_navigation():
    st.sidebar.markdown(
        """
        <div style="text-align:center; padding:10px 0 5px 0;">
            <div style="font-size:36px;">🛡️ 🌐</div>
            <div style="font-size:23px; font-weight:800; letter-spacing:1.5px; color:#f8fafc;">GEOSHIELD</div>
            <div style="font-size:10px; letter-spacing:1px; color:#00f0ff; font-weight:700;">GEOSPATIAL INTELLIGENCE</div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.sidebar.divider()

    st.sidebar.markdown(
        f"""
        <div style="background:#102238; border:1px solid #1d344d; border-radius:12px; padding:12px; margin-bottom:10px;">
            <div style="color:#8fa9c2; font-size:11px;">LOGGED IN AS</div>
            <div style="color:#f8fafc; font-weight:700; margin-top:3px;">👤 {st.session_state.username}</div>
            <div style="color:#7dd3fc; font-size:12px; margin-top:3px;">{st.session_state.role}</div>
        </div>
        """,
        unsafe_allow_html=True
    )

    role = st.session_state.get("role", "Citizen")

    if role == "Administrator":
        available_pages = [
            "Admin Governance & Users",
            "Command Center",
            "Multi-Disaster & Warnings",
            "Landslide Risk Monitoring",
            "NER Risk Map",
            "AI Incident Analyzer",
            "Incident Verification",
            "Resource Allocation",
            "Citizen Reports",
            "Analytics",
            "Data Intelligence",
        ]
    elif role == "Emergency Responder":
        available_pages = [
            "Command Center",
            "Multi-Disaster & Warnings",
            "Landslide Risk Monitoring",
            "NER Risk Map",
            "AI Incident Analyzer",
            "Incident Verification",
            "Resource Allocation",
            "Data Intelligence",
        ]
    else:
        available_pages = list(CITIZEN_PAGES)

    st.sidebar.markdown("### NAVIGATION")

    default_idx = 0
    nav_target = st.session_state.pop("citizen_nav_target", None)
    if nav_target in available_pages:
        default_idx = available_pages.index(nav_target)
        st.session_state["sidebar_nav_radio"] = nav_target

    page = st.sidebar.radio(
        "Navigation",
        available_pages,
        index=default_idx,
        key="sidebar_nav_radio",
        label_visibility="collapsed"
    )

    st.sidebar.divider()

    is_api = api_client.is_api_online
    status_color = "#102e24" if is_api else "#2e2410"
    status_border = "#1c5a40" if is_api else "#5a481c"
    text_color = "#86efac" if is_api else "#fde047"
    status_text = "🟢 REST API ONLINE" if is_api else "🟡 PERSISTENT DB (STANDALONE)"

    st.sidebar.markdown(
        f"""
        <div style="background:{status_color}; border:1px solid {status_border}; border-radius:10px; padding:9px; text-align:center; color:{text_color}; font-size:12px; font-weight:700;">
            {status_text}
        </div>
        """,
        unsafe_allow_html=True
    )

    st.sidebar.write("")

    if st.sidebar.button("🔄 Refresh Data", use_container_width=True):
        load_live_incidents(force_refresh=True)
        load_live_resources(force_refresh=True)
        st.sidebar.success("Refreshed!")
        st.rerun()

    if st.sidebar.button("↪ Logout", use_container_width=True):
        api_client.logout(st.session_state.get("auth_token"))
        st.session_state.logged_in = False
        st.session_state.username = None
        st.session_state.role = None
        st.session_state.user_data = None
        st.session_state.auth_token = None
        st.session_state.last_analysis = None
        st.rerun()

    return page
# ============================================================
# COMMAND CENTER
# ============================================================

def command_center():

    # --------------------------------------------------------
    # CALCULATE LIVE INCIDENT STATISTICS (FROM DATABASE)
    # --------------------------------------------------------

    all_live = load_live_incidents()
    active_incidents = [
        incident
        for incident in all_live
        if incident.get("status") not in ["RESOLVED", "ARCHIVED"]
    ]

    critical_incidents = [
        incident
        for incident in active_incidents
        if str(incident.get("severity", "")).upper() == "CRITICAL"
    ]

    high_incidents = [
        incident
        for incident in active_incidents
        if str(incident.get("severity", "")).upper() == "HIGH"
    ]

    live_fleet = load_live_resources()
    available_resources_count = sum(1 for r in live_fleet if r.get("status") in ["AVAILABLE", "STANDBY"])

    total_affected = sum(
        int(incident.get("affected", 0))
        for incident in active_incidents
    )

    # --------------------------------------------------------
    # HEADER
    # --------------------------------------------------------

    st.markdown(
        """
        <div class="hero">
            <h1>🛡️ Emergency Command Center</h1>
            <p>
                GEOSHIELD Operational Situational Awareness •
                Multi-Hazard Decision Support •
                Resource Coordination
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )


    # --------------------------------------------------------
    # TOP STATUS BAR
    # --------------------------------------------------------

    status_col1, status_col2 = st.columns([3, 1])

    with status_col1:

        st.caption(
            f"Last synchronized: "
            f"{datetime.now().strftime('%d %b %Y • %H:%M:%S')}"
        )

    with status_col2:

        st.success(
            "LIVE SYSTEM"
        )


    # --------------------------------------------------------
    # ACTIVE EARLY WARNING ALERTS BANNER
    # --------------------------------------------------------
    try:
        active_alerts = api_client.get_alerts()
        unacknowledged = [
            a for a in active_alerts 
            if a.get("status") in ["BROADCAST", "APPROVED", "DRAFT", "PENDING_SUPERVISOR_APPROVAL"]
        ]
        if unacknowledged:
            for al in unacknowledged[:2]:
                al_sev = al.get("risk_level", "HIGH")
                is_draft = al.get("status") in ["DRAFT", "PENDING_SUPERVISOR_APPROVAL"]
                status_tag = "⚠️ [AWAITING SUPERVISOR AUTHORIZATION]" if is_draft else "📢 [OFFICIAL EMERGENCY BROADCAST]"
                alert_text = f"**{status_tag} {al.get('alert_code', 'ALERT')}: {al.get('title', 'Early Warning')}** — {al.get('location', '')}\n\n{al.get('message', '')}\n\n*Target Audience:* {al.get('target_audience')} | *Channels:* {al.get('channels')} | *Issued:* {al.get('created_at')}"
                if al_sev == "CRITICAL":
                    st.error(alert_text)
                else:
                    st.warning(alert_text)
    except Exception:
        pass


    # --------------------------------------------------------
    # KEY METRICS
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">📊 Situation Overview</div>',
        unsafe_allow_html=True
    )

    c1, c2, c3, c4 = st.columns(4)


    # Active incidents

    with c1:

        st.markdown(
            f"""
            <div class="metric">

                <div class="metric-value">
                    {len(active_incidents)}
                </div>

                <div class="metric-label">
                    ACTIVE INCIDENTS
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )


    # Critical incidents

    with c2:

        st.markdown(
            f"""
            <div class="metric">

                <div class="metric-value">
                    {len(critical_incidents)}
                </div>

                <div class="metric-label">
                    CRITICAL INCIDENTS
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )


    # Affected people

    with c3:

        st.markdown(
            f"""
            <div class="metric">

                <div class="metric-value">
                    {total_affected:,}
                </div>

                <div class="metric-label">
                    PEOPLE AFFECTED
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )


    # Available resources

    with c4:

        st.markdown(
            f"""
            <div class="metric">

                <div class="metric-value">
                    {available_resources_count}
                </div>

                <div class="metric-label">
                    RESOURCES AVAILABLE
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )


    st.write("")


    # --------------------------------------------------------
    # INCIDENT MAP
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">🗺️ Live Incident Map</div>',
        unsafe_allow_html=True
    )


    if active_incidents:

        map_data = pd.DataFrame(

            [
                {
                    "lat":
                        incident["lat"],

                    "lon":
                        incident["lon"]
                }

                for incident
                in active_incidents
            ]

        )


        st.map(
            map_data,

            latitude="lat",

            longitude="lon",

            zoom=7,

            height=390
        )

    else:

        st.info(
            "No active incidents currently reported."
        )



    # --------------------------------------------------------
    # OPERATIONAL RESOURCE LAYER
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">'
        '🚑 Operational Resources Near Incidents'
        '</div>',
        unsafe_allow_html=True
    )

    live_fleet = load_live_resources()
    resource_df = pd.DataFrame(
        [
            {
                "Resource": resource["name"],
                "Type": resource["type"],
                "Specialization": resource.get("specialization", "General"),
                "Location": resource["location"],
                "Status": resource["status"],
                "Capacity": f"{resource['capacity']} / {resource.get('total_capacity', 10)}"
            }
            for resource in live_fleet
        ]
    )

    st.dataframe(
        resource_df,
        hide_index=True,
        use_container_width=True
    )

    st.write("")


    # --------------------------------------------------------
    # INCIDENT + AI PANEL
    # --------------------------------------------------------

    incident_col, ai_col = st.columns(
        [1.6, 1]
    )


    # ========================================================
    # PRIORITY INCIDENTS
    # ========================================================

    with incident_col:

        st.markdown(
            '<div class="section-title">'
            '🚨 Priority Incident Queue'
            '</div>',
            unsafe_allow_html=True
        )


        # Sort by severity

        severity_order = {

            "CRITICAL": 0,

            "HIGH": 1,

            "MEDIUM": 2,

            "LOW": 3

        }


        sorted_incidents = sorted(

            active_incidents,

            key=lambda x:
                severity_order.get(
                    x["severity"],
                    4
                )

        )


        if not sorted_incidents:

            st.success(
                "No active incidents."
            )


        for incident in sorted_incidents:


            # Determine styling

            if incident["severity"] == "CRITICAL":

                card_class = "critical"

                severity_pill = "pill-red"

                icon = "🔴"


            elif incident["severity"] == "HIGH":

                card_class = "high"

                severity_pill = "pill-orange"

                icon = "🟠"


            else:

                card_class = "medium"

                severity_pill = "pill-blue"

                icon = "🔵"


            curr_lifecycle = incident.get("lifecycle_status", "REPORTED")
            lifecycle_badge = format_lifecycle_badge(curr_lifecycle)

            st.markdown(
                f"""
                <div class="card {card_class}">

                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                        <div>
                            <span class="pill {severity_pill}">
                                {incident["severity"]}
                            </span>
                            <span class="pill pill-green">
                                {incident["status"]}
                            </span>
                        </div>
                        <div>
                            {lifecycle_badge}
                        </div>
                    </div>

                    <h3 style="margin-top:12px;">
                        {icon}
                        {incident["type"]}
                        —
                        {incident["location"]}
                    </h3>

                    <div class="muted">
                        <b>{incident["id"]}</b>
                        &nbsp; • &nbsp;
                        {incident["time"]}
                        &nbsp; • &nbsp;
                        Source: {incident["source"]}
                        &nbsp; • &nbsp;
                        Verification: <b>{incident.get("verification_status", "PENDING")}</b>
                    </div>

                    <p>
                        {incident["description"]}
                    </p>

                    <div style="margin-top:10px; display:flex; gap:20px; font-size:13px;">
                        <div>
                            <b>AI Confidence:</b> {incident["confidence"]}%
                        </div>
                        <div>
                            <b>Affected Population:</b> {incident["affected"]}
                        </div>
                        <div>
                            <b>Evidence Count:</b> {incident.get("evidence_count", 1)}
                        </div>
                    </div>

                </div>
                """,
                unsafe_allow_html=True
            )

            # Interactive Lifecycle Management for Emergency Responders & Admins
            if st.session_state.get("role") in ["Administrator", "Emergency Responder"]:
                with st.expander(f"⚙️ Manage Incident Lifecycle • {incident['id']} ({curr_lifecycle})"):
                    lc_col1, lc_col2 = st.columns([2, 1])
                    valid_stages = get_next_valid_stages(curr_lifecycle)
                    
                    with lc_col1:
                        target_stage = st.selectbox(
                            "Select Next Stage",
                            options=valid_stages if valid_stages else [curr_lifecycle],
                            key=f"stage_select_{incident['id']}"
                        )
                        stage_notes = st.text_input(
                            "Operational Notes",
                            placeholder="Reason for status change / deployment action",
                            key=f"notes_{incident['id']}"
                        )
                    
                    with lc_col2:
                        st.write("")
                        st.write("")
                        if st.button("✓ Update Stage", key=f"btn_update_{incident['id']}", use_container_width=True):
                            db_id = incident.get("db_id") or int(incident["id"].replace("INC-", ""))
                            res = api_client.update_incident_status(
                                incident_id=db_id,
                                new_status=target_stage,
                                actor_name=st.session_state.get("username", "Responder"),
                                notes=stage_notes
                            )
                            if "error" in res:
                                st.error(res["error"])
                            else:
                                st.success(f"Updated {incident['id']} to {target_stage}!")
                                load_live_incidents(force_refresh=True)
                                st.rerun()

                    # Audit trail view
                    db_id = incident.get("db_id") or int(incident["id"].replace("INC-", ""))
                    logs = api_client.get_audit_logs(db_id)
                    if logs:
                        st.caption("📜 Lifecycle Audit Trail:")
                        for log in logs[:4]:
                            st.markdown(
                                f"<div style='font-size:11px; color:#94a3b8; padding:3px 0; border-bottom:1px solid #1e293b;'>"
                                f"<b>{log['timestamp']}</b> — <b>{log['actor_name']}</b> transitioned from "
                                f"<code>{log['old_status'] or 'START'}</code> to <code>{log['new_status']}</code>: {log['notes']}</div>",
                                unsafe_allow_html=True
                            )


    # ========================================================
    # AI RESPONSE RECOMMENDATION
    # ========================================================

    with ai_col:

        st.markdown(
            '<div class="section-title">'
            '⚡ AI Response Recommendation'
            '</div>',
            unsafe_allow_html=True
        )


        if critical_incidents:

            critical = critical_incidents[0]


            st.markdown(

                f"""
                <div class="ai-result">

                    <div class="ai-title">
                        🔴 CRITICAL RESPONSE REQUIRED
                    </div>


                    <h2>
                        {critical["type"]}
                    </h2>


                    <p>
                        📍
                        <b>
                            {critical["location"]}
                        </b>
                    </p>


                    <p class="muted">

                        Confidence:
                        {critical["confidence"]}%

                        <br>

                        Estimated affected:
                        {critical["affected"]}

                    </p>


                    <hr>


                    <b>
                        Recommended actions
                    </b>


                    <p>
                        🚑 Dispatch nearest rescue team
                    </p>

                    <p>
                        🏥 Prioritize hospital capacity
                    </p>

                    <p>
                        🏠 Identify nearby shelter
                    </p>

                    <p>
                        📢 Issue targeted emergency alert
                    </p>

                    <p>
                        🚧 Restrict access to affected zone
                    </p>

                </div>
                """,

                unsafe_allow_html=True

            )


        elif high_incidents:

            high = high_incidents[0]


            st.warning(
                f"""
                HIGH PRIORITY INCIDENT

                {high["type"]}
                reported at {high["location"]}.

                Response resources should be prepared.
                """
            )


        else:

            st.success(
                "🟢 No critical incidents "
                "requiring immediate escalation."
            )


    # --------------------------------------------------------
    # RESPONSE SUMMARY
    # --------------------------------------------------------

    st.write("")

    st.markdown(
        '<div class="section-title">'
        '📡 Operational Summary'
        '</div>',
        unsafe_allow_html=True
    )


    summary_col1, summary_col2, summary_col3 = st.columns(3)


    with summary_col1:

        st.markdown(
            """
            <div class="card">

                <h3>
                    📥 Incoming Reports
                </h3>

                <div class="metric-value">
                    27
                </div>

                <div class="muted">
                    Reports received today
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )


    with summary_col2:

        st.markdown(
            """
            <div class="card">

                <h3>
                    🔎 Verified Incidents
                </h3>

                <div class="metric-value">
                    14
                </div>

                <div class="muted">
                    Cross-source validated
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )


    with summary_col3:

        st.markdown(
            """
            <div class="card">

                <h3>
                    ⚡ Response Teams
                </h3>

                <div class="metric-value">
                    12 / 18
                </div>

                <div class="muted">
                    Teams currently available
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )
        # ============================================================
# LANDSLIDE RISK MONITORING
# ============================================================

def landslide_risk_monitoring():
    # Keep the latest analyses for a simple risk trend.
    if "landslide_risk_history" not in st.session_state:
        st.session_state.landslide_risk_history = []


    st.markdown(
        """
        <div class="hero">
            <h1>⛰️ Landslide Risk Monitoring</h1>
            <p>
                AI-based environmental risk assessment and
                early warning for landslide-prone regions.
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )

    # NER LOCATION
    st.markdown(
        '<div class="section-title">📍 Northeast Region</div>',
        unsafe_allow_html=True
    )

    ner_locations = [
        "Sikkim",
        "Arunachal Pradesh",
        "Assam",
        "Meghalaya",
        "Nagaland",
        "Manipur",
        "Mizoram",
        "Tripura",
        "Jammu & Kashmir"
    ]

    selected_region = st.selectbox(
        "Select monitoring region",
        ner_locations
    )

    st.info(
        f"📡 Monitoring landslide risk for **{selected_region}**"
    )

    st.markdown(
        '<div class="section-title">🌦️ Environmental Conditions</div>',
        unsafe_allow_html=True
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        rainfall = st.slider("🌧️ Rainfall Risk", 0, 100, 70)
        soil_moisture = st.slider("💧 Soil Moisture", 0, 100, 65)

    with col2:
        slope = st.slider("⛰️ Slope Incline (°)", 0, 90, 45, help="Topographic slope angle in degrees")
        elevation = st.slider("🏔️ Elevation Exposure (m)", 0, 4000, 1200, help="Meters above sea level")

    with col3:
        vegetation_loss = st.slider("🌱 Vegetation Loss (%)", 0, 100, 40, help="Canopy disturbance / deforestation")
        terrain_instability = st.slider("⚠️ Terrain Instability Index", 0, 100, 60, help="Geological shear and fault index")
        soil_composition = st.slider("🧱 Soil Clay Saturation", 0, 100, 50, help="Soil clay and silt impermeability ratio")

    st.write("")

    if st.button(
        "🔍 ANALYZE LANDSLIDE RISK & EXPLAINABILITY",
        use_container_width=True,
        type="primary"
    ):
        payload = {
            "rainfall": float(rainfall),
            "soil_moisture": float(soil_moisture),
            "slope": float(slope),
            "elevation": float(elevation),
            "vegetation_loss": float(vegetation_loss),
            "terrain_instability": float(terrain_instability),
            "soil_composition": float(soil_composition)
        }

        result = None
        try:
            resp = requests.post(f"{BACKEND_URL}/risk/predict", json=payload, timeout=3.5)
            if resp.status_code == 200:
                result = resp.json()
        except Exception:
            pass

        if not result:
            from backend.ml.ml_predictor import predict_landslide_risk
            result = predict_landslide_risk(**payload)

        risk_score = result["risk_score"]
        risk_level = result["risk_level"]
        warning = result["early_warning"]
        confidence = float(result.get("confidence", 0))
        model_arch = result.get("model_architecture", "HistGradientBoosting")
        explanation = result.get("explanation", "")
        actions = result.get("preventive_actions", [])
        contributions = result.get("feature_contributions", [])

        c1, c2, c3, c4 = st.columns(4)

        with c1:
            st.metric("LANDSLIDE RISK", f"{risk_score} / 100")
        with c2:
            st.metric("RISK LEVEL", risk_level)
        with c3:
            st.metric("EARLY WARNING", "ACTIVE" if warning else "NORMAL")
        with c4:
            st.metric("MODEL CONFIDENCE", f"{confidence:.1f}%")

        st.caption(f"🤖 Active Model Architecture: <b>{model_arch}</b> (Calibrated Multi-Model Ensemble)", unsafe_allow_html=True)

        if risk_level == "CRITICAL":
            st.error(f"🚨 CRITICAL LANDSLIDE RISK — EARLY WARNING ACTIVE\n\n{explanation}")
        elif risk_level == "HIGH":
            st.warning(f"⚠️ HIGH LANDSLIDE RISK — PRECAUTIONARY ACTION ADVISED\n\n{explanation}")
        elif risk_level == "MODERATE":
            st.info(f"🟡 MODERATE LANDSLIDE RISK — CONTINUE MONITORING\n\n{explanation}")
        else:
            st.success(f"🟢 LOW LANDSLIDE RISK — SAFE OPERATIONAL PARAMETERS\n\n{explanation}")

        # ----------------------------------------------------
        # EXPLAINABLE AI (XAI) FEATURE ATTRIBUTION
        # ----------------------------------------------------
        st.markdown(
            '<div class="section-title">🧠 Explainable AI (XAI) — Geotechnical Feature Contributions</div>',
            unsafe_allow_html=True
        )
        st.caption("Marginal attribution showing how each environmental factor influenced this prediction relative to standard baselines.")

        xai_cols = st.columns([1.5, 1])
        with xai_cols[0]:
            if contributions:
                xai_df = pd.DataFrame([
                    {
                        "Factor": item["feature"].replace("_", " ").title(),
                        "Value": item["value"],
                        "Risk Impact (%)": item["impact_percentage"],
                        "Direction": item["direction"]
                    }
                    for item in contributions
                ])
                st.dataframe(xai_df, hide_index=True, use_container_width=True)

        with xai_cols[1]:
            if contributions:
                chart_data = pd.DataFrame({
                    "Factor": [item["feature"].replace("_", " ").title() for item in contributions],
                    "Impact": [item["impact_percentage"] for item in contributions]
                }).set_index("Factor")
                st.bar_chart(chart_data)

        # ----------------------------------------------------
        # ACTIONABLE EMERGENCY PROCEDURES
        # ----------------------------------------------------
        st.markdown(
            '<div class="section-title">⚡ Tailored Preventive Emergency Actions</div>',
            unsafe_allow_html=True
        )
        for act in actions:
            st.markdown(f"- {act}")

        # ----------------------------------------------------
        # MODEL BENCHMARK & METADATA
        # ----------------------------------------------------
        with st.expander("🔬 Model Benchmarking & Multi-Model Comparative Evaluation"):
            from backend.ml.train_model import META_PATH
            if os.path.exists(META_PATH):
                with open(META_PATH, "r") as f:
                    meta_info = json.load(f)
                
                st.write(f"**Model Version:** `{meta_info.get('model_version')}`")
                st.write(f"**Trained Architecture:** `{meta_info.get('best_model_architecture')}`")
                
                metrics = meta_info.get("comparison_metrics", {})
                if metrics:
                    comp_rows = []
                    for mname, mdata in metrics.items():
                        comp_rows.append({
                            "Model": mname,
                            "Weighted F1": f"{mdata.get('test_f1', 0):.2%}",
                            "Accuracy": f"{mdata.get('test_accuracy', 0):.2%}",
                            "Precision": f"{mdata.get('test_precision', 0):.2%}",
                            "Recall": f"{mdata.get('test_recall', 0):.2%}",
                            "Cross-Val F1": f"{mdata.get('cv_f1_mean', 0):.2%}"
                        })
                    st.dataframe(pd.DataFrame(comp_rows), hide_index=True, use_container_width=True)

                hist_meta = meta_info.get("historical_benchmark", {})
                st.info(
                    f"**Genuine Historical Validation:** Evaluated on {hist_meta.get('sample_size', 0)} historical landslide events "
                    f"from {hist_meta.get('source')}. Exact 4-class agreement accuracy: **{hist_meta.get('accuracy', 0):.2%}**."
                )
                st.caption(
                    "⚠️ **Model Scope & Limitations:** Outputs represent statistical susceptibility estimates "
                    "(Low / Moderate / High / Critical [Very High Risk]) from 7 geotechnical & hydrological features — "
                    "not confirmed disaster events. Always corroborate with field verification and live sensor telemetry."
                )

        # RISK TREND
        st.session_state.landslide_risk_history.append({
            "Analysis": len(st.session_state.landslide_risk_history) + 1,
            "Risk Score": float(risk_score)
        })
        st.session_state.landslide_risk_history = st.session_state.landslide_risk_history[-10:]

        st.markdown(
            '<div class="section-title">📈 Risk Trend</div>',
            unsafe_allow_html=True
        )

        trend_df = pd.DataFrame(st.session_state.landslide_risk_history)
        st.line_chart(
            trend_df.set_index("Analysis")["Risk Score"],
            y_label="Risk Score (0–100)",
            x_label="Analysis"
        )


# ============================================================
# AI INCIDENT ANALYZER
# ============================================================

def ner_landslide_risk_map():
    """GEOSHIELD Regional Geospatial Risk Map: Multi-source Environmental Ingestion & Hazard Synthesis."""
    st.markdown(
        '<div class="hero"><h1>🗺️ GEOSHIELD Regional Geospatial Risk Map</h1>'
        '<p>Multi-source Environmental Ingestion & Real-Time Hazard Synthesis (Northeast India & J&K)</p></div>',
        unsafe_allow_html=True
    )

    from backend.services.ingestion import ingest_all_monitoring_hubs, ingest_live_seismic_feed
    from backend.ml.ml_predictor import predict_landslide_risk

    synthetic_environment = {
        "Sikkim": {
            "station": "Gangtok / Teesta Basin HQ",
            "latitude": 27.5330, "longitude": 88.5122,
            "rainfall": 85.0, "soil_moisture": 78.0, "slope": 90.0,
            "elevation": 82.0, "vegetation_loss": 45.0, "terrain_instability": 80.0,
            "soil_composition": 65.0, "temperature": 15.0, "humidity": 85.0
        },
        "Arunachal Pradesh": {
            "station": "Tawang / West Kameng Post",
            "latitude": 28.2180, "longitude": 94.7278,
            "rainfall": 78.0, "soil_moisture": 74.0, "slope": 86.0,
            "elevation": 88.0, "vegetation_loss": 40.0, "terrain_instability": 75.0,
            "soil_composition": 60.0, "temperature": 8.0, "humidity": 80.0
        },
        "Assam": {
            "station": "Guwahati Brahmaputra Station",
            "latitude": 26.2006, "longitude": 92.9376,
            "rainfall": 62.0, "soil_moisture": 65.0, "slope": 35.0,
            "elevation": 25.0, "vegetation_loss": 30.0, "terrain_instability": 40.0,
            "soil_composition": 45.0, "temperature": 24.0, "humidity": 75.0
        },
        "Meghalaya": {
            "station": "Cherrapunji / Sohra Hydrology Post",
            "latitude": 25.4670, "longitude": 91.3662,
            "rainfall": 82.0, "soil_moisture": 76.0, "slope": 72.0,
            "elevation": 65.0, "vegetation_loss": 38.0, "terrain_instability": 68.0,
            "soil_composition": 55.0, "temperature": 18.0, "humidity": 90.0
        },
        "Nagaland": {
            "station": "Kohima Ridge Monitoring Post",
            "latitude": 26.1584, "longitude": 94.5624,
            "rainfall": 68.0, "soil_moisture": 66.0, "slope": 64.0,
            "elevation": 62.0, "vegetation_loss": 35.0, "terrain_instability": 58.0,
            "soil_composition": 50.0, "temperature": 17.0, "humidity": 70.0
        },
        "Manipur": {
            "station": "Imphal Valley Environmental Station",
            "latitude": 24.6637, "longitude": 93.9063,
            "rainfall": 75.0, "soil_moisture": 72.0, "slope": 70.0,
            "elevation": 60.0, "vegetation_loss": 42.0, "terrain_instability": 70.0,
            "soil_composition": 52.0, "temperature": 20.0, "humidity": 72.0
        },
        "Mizoram": {
            "station": "Aizawl Slope Inclinometer Hub",
            "latitude": 23.1645, "longitude": 92.9376,
            "rainfall": 80.0, "soil_moisture": 75.0, "slope": 82.0,
            "elevation": 58.0, "vegetation_loss": 48.0, "terrain_instability": 78.0,
            "soil_composition": 56.0, "temperature": 19.0, "humidity": 76.0
        },
        "Tripura": {
            "station": "Agartala Valley Monitoring Station",
            "latitude": 23.9408, "longitude": 91.9882,
            "rainfall": 58.0, "soil_moisture": 60.0, "slope": 42.0,
            "elevation": 30.0, "vegetation_loss": 28.0, "terrain_instability": 38.0,
            "soil_composition": 48.0, "temperature": 23.0, "humidity": 74.0
        },
        "Jammu & Kashmir": {
            "station": "Ramban NH-44 Sector Hub",
            "latitude": 33.7782, "longitude": 76.5762,
            "rainfall": 65.0, "soil_moisture": 58.0, "slope": 80.0,
            "elevation": 90.0, "vegetation_loss": 35.0, "terrain_instability": 72.0,
            "soil_composition": 58.0, "temperature": 11.0, "humidity": 65.0
        },
    }

    env_mode = st.radio(
        "Environmental Ingestion Pipeline Mode",
        [
            "🟢 Multi-Source Ingestion Pipeline (Open-Meteo API / IMD & GSI Baselines)",
            "🧪 Synthetic Hazard Scenario (Controlled Stress Simulation)"
        ],
        horizontal=True
    )

    rows = []
    active_env_details = {}

    if "Multi-Source" in env_mode:
        hubs_data = ingest_all_monitoring_hubs()
        for hub in hubs_data:
            reg = hub["region"]
            m = hub["metrics"]
            coords = hub["coordinates"]

            pred = predict_landslide_risk(
                rainfall=float(m["rainfall_24h_mm"]),
                soil_moisture=float(m["soil_moisture_pct"]),
                slope=float(m["slope"]),
                elevation=float(m.get("elevation", 1500.0)),
                vegetation_loss=float(m.get("vegetation_loss_pct", 35.0)),
                terrain_instability=float(m.get("terrain_instability_pct", 50.0)),
                soil_composition=float(m.get("soil_composition_pct", 50.0))
            )

            rows.append({
                "Region": reg,
                "Station": hub["station_name"],
                "Latitude": coords["latitude"],
                "Longitude": coords["longitude"],
                "Risk Score": pred["risk_score"],
                "Risk Level": pred["risk_level"],
                "Early Warning": "ACTIVE WARNING" if pred["early_warning"] else "NORMAL MONITORING",
                "Data Source": hub["provenance_badge"],
                "Observation Time": hub["observation_timestamp"]
            })
            active_env_details[reg] = {
                "station": hub["station_name"],
                "rainfall": m["rainfall_24h_mm"],
                "soil_moisture": m["soil_moisture_pct"],
                "slope": m["slope"],
                "elevation": m.get("elevation", 1500),
                "vegetation_loss": m.get("vegetation_loss_pct", 35),
                "terrain_instability": m.get("terrain_instability_pct", 50),
                "temperature": m.get("temperature_c", 18.0),
                "humidity": m.get("relative_humidity_pct", 75.0),
                "badge": hub["provenance_badge"],
                "note": hub["status_note"]
            }
        st.success("📡 Multi-Source Ingestion Active: Real-time telemetry fetched and normalized across 8 strategic Himalayan & Northeast hubs.")
    else:
        for reg, val in synthetic_environment.items():
            pred = predict_landslide_risk(
                rainfall=float(val["rainfall"]),
                soil_moisture=float(val["soil_moisture"]),
                slope=float(val["slope"]),
                elevation=float(val["elevation"]),
                vegetation_loss=float(val["vegetation_loss"]),
                terrain_instability=float(val["terrain_instability"]),
                soil_composition=float(val.get("soil_composition", 50.0))
            )
            rows.append({
                "Region": reg,
                "Station": val["station"],
                "Latitude": val["latitude"],
                "Longitude": val["longitude"],
                "Risk Score": pred["risk_score"],
                "Risk Level": pred["risk_level"],
                "Early Warning": "ACTIVE WARNING" if pred["early_warning"] else "NORMAL MONITORING",
                "Data Source": "🧪 SYNTHETIC STRESS TEST",
                "Observation Time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
            })
            active_env_details[reg] = {
                "station": val["station"],
                "rainfall": val["rainfall"],
                "soil_moisture": val["soil_moisture"],
                "slope": val["slope"],
                "elevation": val["elevation"],
                "vegetation_loss": val["vegetation_loss"],
                "terrain_instability": val["terrain_instability"],
                "temperature": val.get("temperature", 20.0),
                "humidity": val.get("humidity", 75.0),
                "badge": "🧪 SYNTHETIC STRESS TEST",
                "note": "Controlled laboratory simulation for geotechnical threshold stress-testing."
            }
        st.caption("🧪 Synthetic Simulation Mode active: testing structural resilience under extreme hazard parameter bounds.")

    risk_data = pd.DataFrame(rows)

    st.markdown('<div class="section-title">📍 Regional Risk & Multi-Layer GIS Inspector</div>', unsafe_allow_html=True)

    col_f1, col_f2 = st.columns([1, 2])
    with col_f1:
        corridor_filter = st.selectbox(
            "Corridor / Zone Filter",
            ["All Monitored Regions", "Northeast India", "Jammu & Kashmir"],
            key="gis_corridor_filter"
        )
    if corridor_filter == "Northeast India":
        filtered_risk_data = risk_data[risk_data["Region"] != "Jammu & Kashmir"]
    elif corridor_filter == "Jammu & Kashmir":
        filtered_risk_data = risk_data[risk_data["Region"] == "Jammu & Kashmir"]
    else:
        filtered_risk_data = risk_data

    if filtered_risk_data.empty:
        filtered_risk_data = risk_data

    with col_f2:
        active_layers = st.multiselect(
            "Interactive GIS Layers",
            [
                "Monitoring Hubs & Risk",
                "Active Incidents",
                "Emergency Resources",
                "Historical Landslides",
                "USGS Earthquakes",
            ],
            default=["Monitoring Hubs & Risk", "Active Incidents", "Emergency Resources", "Historical Landslides"],
            key="gis_active_layers",
        )

    selected_map_region = st.selectbox(
        "Select a monitored region to inspect",
        filtered_risk_data["Region"].tolist(),
        key="ner_map_region"
    )

    selected = filtered_risk_data[filtered_risk_data["Region"] == selected_map_region].iloc[0]
    selected_metrics = active_env_details[selected_map_region]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("PREDICTED RISK SCORE", f'{float(selected["Risk Score"]):.1f} / 100')
    with c2:
        rl_display = "CRITICAL (Very High Risk)" if selected["Risk Level"] == "CRITICAL" else selected["Risk Level"]
        st.metric("RISK CLASSIFICATION", rl_display)
    with c3:
        st.metric("EARLY WARNING STATUS", selected["Early Warning"])
    with c4:
        st.metric("MONITORING HUB", selected["Station"])

    seismic_events = ingest_live_seismic_feed(min_magnitude=3.0)

    # Build interactive multi-layer Plotly geo map
    try:
        import plotly.graph_objects as go
        fig_gis = go.Figure()

        if "Monitoring Hubs & Risk" in active_layers:
            color_map = {"LOW": "#22c55e", "MODERATE": "#eab308", "HIGH": "#f97316", "CRITICAL": "#ef4444"}
            fig_gis.add_trace(go.Scattergeo(
                lat=filtered_risk_data["Latitude"],
                lon=filtered_risk_data["Longitude"],
                text=[
                    f"<b>{r['Region']}</b> ({r['Station']})<br>Risk: {r['Risk Level']} ({r['Risk Score']:.1f}/100)<br>Source: {r['Data Source']}"
                    for _, r in filtered_risk_data.iterrows()
                ],
                hoverinfo="text",
                mode="markers+text",
                textposition="top center",
                textfont=dict(size=10, color="#e2e8f0"),
                marker=dict(
                    size=[max(11, float(s) * 0.22) for s in filtered_risk_data["Risk Score"]],
                    color=[color_map.get(lvl, "#38bdf8") for lvl in filtered_risk_data["Risk Level"]],
                    line=dict(width=1.5, color="#ffffff"),
                    opacity=0.9,
                ),
                name="Monitoring Hubs",
            ))

        if "Active Incidents" in active_layers:
            incs = [i for i in st.session_state.get("incidents", []) if i.get("latitude") and i.get("longitude")]
            if incs:
                fig_gis.add_trace(go.Scattergeo(
                    lat=[float(i["latitude"]) for i in incs],
                    lon=[float(i["longitude"]) for i in incs],
                    text=[
                        f"<b>{i.get('incident_code', 'INC')}</b>: {i.get('title', '')}<br>Severity: {i.get('severity')} | Status: {i.get('status')}"
                        for i in incs
                    ],
                    hoverinfo="text",
                    mode="markers",
                    marker=dict(size=11, symbol="triangle-up", color="#f43f5e", line=dict(width=1, color="#fff")),
                    name="Active Incidents",
                ))

        if "Emergency Resources" in active_layers:
            ress = [r for r in st.session_state.get("resources", []) if r.get("latitude") and r.get("longitude")]
            if ress:
                fig_gis.add_trace(go.Scattergeo(
                    lat=[float(r["latitude"]) for r in ress],
                    lon=[float(r["longitude"]) for r in ress],
                    text=[
                        f"<b>{r.get('name', '')}</b> ({r.get('resource_type', '')})<br>Status: {r.get('status')} | Avail: {r.get('available_capacity', 0)}"
                        for r in ress
                    ],
                    hoverinfo="text",
                    mode="markers",
                    marker=dict(size=9, symbol="square", color="#38bdf8", line=dict(width=1, color="#fff")),
                    name="Emergency Resources",
                ))

        if "Historical Landslides" in active_layers:
            csv_path = os.path.join(os.path.dirname(__file__), "data", "historical_landslides_india.csv")
            if os.path.exists(csv_path):
                df_hist = pd.read_csv(csv_path)
                if {"latitude", "longitude"}.issubset(df_hist.columns):
                    df_hist_clean = df_hist.dropna(subset=["latitude", "longitude"]).head(150)
                    fig_gis.add_trace(go.Scattergeo(
                        lat=df_hist_clean["latitude"],
                        lon=df_hist_clean["longitude"],
                        text=[
                            f"<b>Historical Landslide</b><br>{row.get('location', row.get('state', 'India'))} ({row.get('date', 'N/A')})"
                            for _, row in df_hist_clean.iterrows()
                        ],
                        hoverinfo="text",
                        mode="markers",
                        marker=dict(size=6, symbol="diamond", color="#a855f7", opacity=0.75),
                        name="Historical Landslides",
                    ))

        if "USGS Earthquakes" in active_layers and seismic_events:
            eq_pts = [e for e in seismic_events if e.get("latitude") is not None and e.get("longitude") is not None]
            if eq_pts:
                fig_gis.add_trace(go.Scattergeo(
                    lat=[float(e["latitude"]) for e in eq_pts],
                    lon=[float(e["longitude"]) for e in eq_pts],
                    text=[
                        f"<b>{e.get('title', 'Earthquake')}</b><br>Mw {e.get('magnitude')} | Depth {e.get('depth_km')} km"
                        for e in eq_pts
                    ],
                    hoverinfo="text",
                    mode="markers",
                    marker=dict(size=10, symbol="star", color="#facc15", line=dict(width=1, color="#000")),
                    name="USGS Earthquakes",
                ))

        center_lat = float(selected["Latitude"])
        center_lon = float(selected["Longitude"])
        fig_gis.update_geos(
            scope="asia",
            center=dict(lat=center_lat, lon=center_lon),
            projection_scale=5.5 if corridor_filter == "All Monitored Regions" else 9.0,
            showland=True,
            landcolor="#0f233a",
            showocean=True,
            oceancolor="#07111f",
            showcountries=True,
            countrycolor="#334155",
            showsubunits=True,
            subunitcolor="#1e3a5f",
            bgcolor="#07111f",
        )
        fig_gis.update_layout(
            height=480,
            margin=dict(l=0, r=0, t=10, b=0),
            paper_bgcolor="#07111f",
            legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, font=dict(color="#e2e8f0")),
        )
        st.plotly_chart(fig_gis, use_container_width=True)
    except Exception:
        map_points = filtered_risk_data.rename(columns={"Latitude": "lat", "Longitude": "lon"})[["lat", "lon"]]
        st.map(map_points, zoom=5)

    st.markdown('<div class="section-title">🌦️ Monitored Physical Telemetry</div>', unsafe_allow_html=True)
    st.markdown(f"**Data Provenance:** `{selected_metrics['badge']}` &nbsp;|&nbsp; *{selected_metrics['note']}*")

    e1, e2, e3, e4 = st.columns(4)
    with e1:
        st.metric("24H RAINFALL", f"{selected_metrics['rainfall']} mm")
        st.metric("SOIL MOISTURE", f"{selected_metrics['soil_moisture']} %")
    with e2:
        st.metric("TERRAIN SLOPE", f"{selected_metrics['slope']}°")
        st.metric("ELEVATION", f"{selected_metrics['elevation']} m MSL")
    with e3:
        st.metric("VEGETATION LOSS", f"{selected_metrics['vegetation_loss']} %")
        st.metric("TERRAIN INSTABILITY", f"{selected_metrics['terrain_instability']} %")
    with e4:
        st.metric("TEMPERATURE", f"{selected_metrics['temperature']} °C")
        st.metric("HUMIDITY", f"{selected_metrics['humidity']} %")

    st.markdown('<div class="section-title">⚡ Himalayan Tectonic & Seismic Activity Feed (USGS / NCS)</div>', unsafe_allow_html=True)
    seismic_events = ingest_live_seismic_feed(min_magnitude=3.0)
    if seismic_events:
        seismic_df = pd.DataFrame(seismic_events)[["title", "magnitude", "depth_km", "place", "time", "source"]]
        seismic_df.columns = ["Event", "Magnitude (Mw)", "Depth (km)", "Location / Fault", "Time (UTC)", "Network Source"]
        st.dataframe(seismic_df, use_container_width=True, hide_index=True)
    else:
        st.info("No tectonic events ≥ M3.0 detected in the past 7 days across the Himalayan fault corridor.")

    st.markdown('<div class="section-title">📊 Regional Risk Overview Table</div>', unsafe_allow_html=True)
    st.dataframe(
        risk_data[["Region", "Station", "Risk Score", "Risk Level", "Early Warning", "Data Source", "Observation Time"]],
        use_container_width=True,
        hide_index=True
    )

    score = float(selected["Risk Score"])
    if score >= 80:
        st.error(f"🚨 **{selected_map_region} (CRITICAL)**: Immediate evacuation preparedness and rapid geotechnical assessment advised.")
    elif score >= 60:
        st.warning(f"⚠️ **{selected_map_region} (HIGH)**: Pre-position rapid response machinery and restrict unstable corridor transit.")
    elif score >= 40:
        st.info(f"🟡 **{selected_map_region} (MODERATE)**: Continue continuous sensor monitoring and maintain field readiness.")
    else:
        st.success(f"🟢 **{selected_map_region} (LOW)**: Nominal risk baseline. Routine regional monitoring active.")



def ai_incident_analyzer():

    st.markdown(
        """
        <div class="hero">

            <h1>
                🤖 AI Incident Analyzer
            </h1>

            <p>
                Transform unstructured emergency reports
                into prioritized, actionable disaster intelligence.
            </p>

        </div>
        """,
        unsafe_allow_html=True
    )


    # --------------------------------------------------------
    # INFORMATION BANNER
    # --------------------------------------------------------

    st.info(
        "💡 Try: "
        "Severe flooding in Srinagar. "
        "50 people are trapped, roads are blocked "
        "and urgent rescue is required."
    )


    # --------------------------------------------------------
    # REPORT INPUT
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">'
        '📥 Incoming Emergency Report'
        '</div>',
        unsafe_allow_html=True
    )


    report = st.text_area(

        "Emergency report",

        height=170,

        placeholder=(
            "Paste a citizen report, field report, "
            "emergency alert or incident description here..."
        ),

        label_visibility="collapsed"

    )


    # --------------------------------------------------------
    # ACTION BUTTONS
    # --------------------------------------------------------

    button_col1, button_col2 = st.columns(2)


    with button_col1:

        analyze_button = st.button(

            "🤖 ANALYZE INCIDENT",

            use_container_width=True,

            type="primary"

        )


    with button_col2:

        clear_button = st.button(

            "🧹 CLEAR ANALYSIS",

            use_container_width=True

        )


    # --------------------------------------------------------
    # CLEAR
    # --------------------------------------------------------

    if clear_button:

        st.session_state.last_analysis = None

        st.rerun()


    # --------------------------------------------------------
    # ANALYZE
    # --------------------------------------------------------

    if analyze_button:

        if not report.strip():

            st.warning(
                "⚠️ Please enter an emergency report first."
            )

        else:

            with st.spinner(
                "🤖 GEOSHIELD AI is analyzing the incident..."
            ):

                analysis = analyze_incident(
                    report
                )

                st.session_state.last_analysis = analysis


            st.success(
                "✓ Incident analysis completed."
            )


    # --------------------------------------------------------
    # GET LAST ANALYSIS
    # --------------------------------------------------------

    analysis = (
        st.session_state.last_analysis
    )


    if analysis is None:

        st.markdown(
            """
            <div class="card">

                <h3>
                    🧠 Waiting for incident data
                </h3>

                <p class="muted">

                    GEOSHIELD will identify the disaster type,
                    location, severity, confidence and
                    recommended response actions.

                </p>

            </div>
            """,

            unsafe_allow_html=True

        )

        return


    # ========================================================
    # ANALYSIS RESULT
    # ========================================================

    st.markdown(
        """
        <div class="ai-result">

            <div class="ai-title">
                ✓ AI ANALYSIS COMPLETE
            </div>

            <p class="muted">
                Structured intelligence extracted from
                the incoming emergency report.
            </p>

        </div>
        """,

        unsafe_allow_html=True
    )


    # --------------------------------------------------------
    # CORE RESULTS
    # --------------------------------------------------------

    st.write("")

    result_col1, result_col2, result_col3, result_col4 = (
        st.columns(4)
    )


    with result_col1:

        st.metric(
            "🚨 Disaster Type",
            analysis["type"]
        )


    with result_col2:

        st.metric(
            "📍 Location",
            analysis["location"]
        )


    with result_col3:

        st.metric(
            "⚠️ Severity",
            analysis["severity"]
        )


    with result_col4:

        st.metric(
            "🎯 Confidence",
            f'{analysis["confidence"]}%'
        )


    st.write("")


    # ========================================================
    # DETAILS
    # ========================================================

    details_col1, details_col2 = st.columns(
        [1, 1]
    )


    # --------------------------------------------------------
    # VERIFICATION SIGNALS
    # --------------------------------------------------------

    with details_col1:

        st.markdown(
            '<div class="section-title">'
            '🔎 Verification Signals'
            '</div>',
            unsafe_allow_html=True
        )


        signal_data = pd.DataFrame(

            analysis["signals"],

            columns=[
                "Signal",
                "Assessment"
            ]

        )


        st.dataframe(

            signal_data,

            hide_index=True,

            use_container_width=True

        )


    # --------------------------------------------------------
    # RESPONSE RECOMMENDATION
    # --------------------------------------------------------

    with details_col2:

        st.markdown(
            '<div class="section-title">'
            '⚡ Recommended Response'
            '</div>',
            unsafe_allow_html=True
        )


        st.markdown(
            '<div class="card">',
            unsafe_allow_html=True
        )


        for action in analysis["response"]:

            st.write(
                action
            )


        st.markdown(
            '</div>',
            unsafe_allow_html=True
        )


    # ========================================================
    # IMPACT ASSESSMENT
    # ========================================================

    st.write("")

    st.markdown(
        '<div class="section-title">'
        '📊 Preliminary Impact Assessment'
        '</div>',
        unsafe_allow_html=True
    )


    impact_col1, impact_col2, impact_col3 = (
        st.columns(3)
    )


    with impact_col1:

        st.metric(
            "Estimated People Affected",
            analysis["affected"]
        )


    with impact_col2:

        st.metric(
            "Response Priority",
            analysis["severity"]
        )


    with impact_col3:

        if analysis["confidence"] >= 90:

            confidence_status = "HIGH"

        elif analysis["confidence"] >= 80:

            confidence_status = "MODERATE"

        else:

            confidence_status = "LOW"


        st.metric(
            "Evidence Confidence",
            confidence_status
        )

    # --------------------------------------------------------
    # ADVANCED NLP CONTEXT & NEGATION FINDINGS
    # --------------------------------------------------------
    st.markdown('<div class="section-title">🔍 Contextual NLP Entity & Negation Intelligence</div>', unsafe_allow_html=True)
    
    if analysis.get("trapped_negated"):
        st.success("🟢 **Negative Entrapment Verified:** Syntactic parser verified that NO individuals are trapped/stranded.")
    elif analysis.get("is_trapped"):
        st.error("🔴 **Active Entrapment Alert:** Critical signal verified that victims are trapped or surrounded.")

    nlp_c1, nlp_c2 = st.columns(2)
    with nlp_c1:
        st.markdown(f"**Casualties Confirmed:** `{analysis.get('casualties', 0)}` &nbsp;|&nbsp; **Injuries:** `{analysis.get('injuries', 0)}`")
        st.markdown(f"**Structural Damage:** {analysis.get('infrastructure_damage', 'None identified')}")
    with nlp_c2:
        st.markdown(f"**Emergency Requirements:** {analysis.get('emergency_needs', 'Standard Response Unit')}")
        st.markdown(f"**Geocoded Coordinates:** `{analysis.get('lat', 0.0):.4f}, {analysis.get('lon', 0.0):.4f}`")

    # Duplicate Incident Detection Check
    dup_match = check_potential_duplicate(
        new_text=report,
        new_lat=float(analysis.get("lat", 0.0)),
        new_lon=float(analysis.get("lon", 0.0)),
        existing_incidents=st.session_state.get("incidents", [])
    )
    if dup_match:
        st.warning(
            f"⚠️ **Potential Duplicate Alert:** Incoming report shares **{dup_match['semantic_similarity']}% semantic overlap** "
            f"with active incident **{dup_match['duplicate_incident_code']}** ({dup_match['distance_km']} km away). "
            f"Authorized responders may link this as corroborating evidence rather than creating a redundant incident."
        )


    # ========================================================
    # COMMAND CENTER CONNECTION
    # ========================================================

    st.write("")

    st.markdown(
        """
        <div class="ai-result">

            <div class="ai-title">
                🚨 Operational Handoff
            </div>

            <p>
                The AI has converted this report into
                a structured incident. Add it to the
                Command Center to make it visible to
                emergency responders.
            </p>

        </div>
        """,

        unsafe_allow_html=True
    )


    # --------------------------------------------------------
    # ADD TO COMMAND CENTER
    # --------------------------------------------------------

    if st.button(

        "🚨 ADD INCIDENT TO COMMAND CENTER",

        use_container_width=True,

        type="primary"

    ):

        # Make sure we have the original report

        original_report = report.strip()


        if not original_report:

            original_report = (
                "Incident analyzed by GEOSHIELD AI."
            )


        # Add incident

        incident_id = add_incident_to_command_center(

            analysis,

            original_report

        )


        # Clear previous analysis

        st.session_state.last_analysis = None


        st.success(
            f"✓ {incident_id} has been added "
            f"to the Command Center."
        )


        st.info(
            "Open **Command Center** from the sidebar "
            "to see the new incident on the live map "
            "and priority queue."
        )
        # ============================================================
# INCIDENT VERIFICATION
# ============================================================

def incident_verification():

    st.markdown(
        """
        <div class="hero">
            <h1>🔎 Incident Verification Center</h1>
            <p>
                GEOSHIELD validates multi-source field reports, Open-Meteo environmental telemetry,
                and computer vision evidence to confirm emergency incidents.
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Load live persistent incidents for verification
    verification_incidents = load_live_incidents()
    if not verification_incidents:
        st.info("No active incidents currently registered in the database.")
        return

    st.markdown(
        '<div class="section-title">📡 Active Incident Verification Signals</div>',
        unsafe_allow_html=True
    )

    total_reports = len(verification_incidents)
    under_investigation = sum(1 for i in verification_incidents if i.get("verification_status") in ["PENDING", "UNDER_REVIEW", "REPORTED", "UNDER VERIFICATION"])
    corroborated_reports = sum(1 for i in verification_incidents if i.get("verification_status") == "CORROBORATED")
    verified_count = sum(1 for i in verification_incidents if i.get("verification_status") == "VERIFIED")
    mean_conf = round(sum(float(i.get("confidence", 50.0)) for i in verification_incidents) / max(1, total_reports), 1)

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        st.metric("Total Incident Feed", total_reports)
    with c2:
        st.metric("Under Review", under_investigation)
    with c3:
        st.metric("Corroborated Signals", corroborated_reports)
    with c4:
        st.metric("Mean Verification Conf.", f"{mean_conf}%")

    st.caption(
        "Live Ingestion Verification Engine: Cross-referencing field reports with physical telemetry and computer vision."
    )

    st.markdown(
        '<div class="section-title">🚨 Select Incident for Verification</div>',
        unsafe_allow_html=True
    )

    incident_options = {
        f'{incident["id"]} — {incident["type"]} — {incident["location"]}': incident
        for incident in verification_incidents
    }

    selected_label = st.selectbox(
        "Choose an incident",
        list(incident_options.keys()),
        key="verification_incident_selector"
    )

    selected_incident = incident_options[selected_label]

    st.write("")

    overview_col1, overview_col2 = st.columns([1.4, 1])

    with overview_col1:
        severity = selected_incident["severity"]

        if severity == "CRITICAL":
            st.error(f'🚨 {severity} — Immediate verification required')
        elif severity == "HIGH":
            st.warning(f'⚠️ {severity} — Priority verification required')
        else:
            st.info(f'🟡 {severity} — Continue monitoring')

        st.markdown(
            f"""
            **Location:** {selected_incident["location"]}

            **Incident:** {selected_incident["type"]}

            **Description:** {selected_incident["description"]}

            **Signal source:** {selected_incident["source"]}

            **Reported:** {selected_incident["time"]}
            """
        )

    with overview_col2:
        st.metric("AI CONFIDENCE", f'{selected_incident["confidence"]}%')
        st.metric("EST. AFFECTED", selected_incident["affected"])
        st.metric("STATUS", selected_incident["status"])

        st.progress(
            min(selected_incident["confidence"] / 100, 1.0),
            text=f'{selected_incident["confidence"]}% confidence'
        )

    st.markdown(
        '<div class="section-title">🧠 Verification Signals</div>',
        unsafe_allow_html=True
    )

    rf_sig = "ELEVATED" if selected_incident.get("severity") in ["CRITICAL", "HIGH"] else "MODERATE"
    slope_sig = "CRITICAL / HIGH ANGLE" if selected_incident.get("severity") == "CRITICAL" else "ELEVATED"
    photo_sig = "GROUND EVIDENCE ATTACHED" if (selected_incident.get("photo_path") and os.path.exists(selected_incident.get("photo_path"))) else "AWAITING PHOTO"

    signal_col1, signal_col2, signal_col3 = st.columns(3)

    with signal_col1:
        st.metric("Precipitation Signal", rf_sig)
    with signal_col2:
        st.metric("Slope Instability Signal", slope_sig)
    with signal_col3:
        st.metric("Visual Ground Evidence", photo_sig)

    st.markdown(
        '<div class="section-title">📍 Incident Location</div>',
        unsafe_allow_html=True
    )

    location_df = pd.DataFrame([{
        "lat": selected_incident["lat"],
        "lon": selected_incident["lon"]
    }])

    st.map(location_df, zoom=6)

    db_id = selected_incident.get("db_id") or int(selected_incident["id"].replace("INC-", ""))

    # --------------------------------------------------------
    # AI PHOTOGRAPHIC EVIDENCE & COMPUTER VISION ANALYSIS
    # --------------------------------------------------------
    st.markdown('<div class="section-title">📷 AI Photographic Evidence & Computer Vision</div>', unsafe_allow_html=True)
    
    photo_file = selected_incident.get("photo_path")
    vision_result = None

    if photo_file and os.path.exists(photo_file):
        vision_result = analyze_disaster_image(photo_file)
        v_col1, v_col2 = st.columns([1, 1.2])
        with v_col1:
            st.image(vision_result.get("annotated_image_path", photo_file), caption=f"Annotated Evidence ({vision_result.get('vision_engine')})", use_container_width=True)
        with v_col2:
            st.markdown(f"**Primary Detected Hazard:** `{vision_result.get('primary_hazard')}`")
            st.markdown(f"**Detection Confidence:** `{vision_result.get('primary_confidence')}%`")
            st.markdown(f"**Engine Active:** `{vision_result.get('vision_engine')}`")
            try:
                from PIL import Image as _PILImage
                with _PILImage.open(photo_file) as _im:
                    _exif = _im.getexif() if hasattr(_im, "getexif") else None
                    if _exif and len(_exif) > 0:
                        st.success(f"📷 Camera EXIF metadata present ({len(_exif)} tags).")
                    else:
                        st.warning("⚠️ Anti-Spoofing Flag: No camera EXIF metadata found (possible screenshot or web-downloaded image — verify carefully).")
            except Exception:
                pass
            if vision_result.get("detected_objects"):
                st.dataframe(pd.DataFrame(vision_result["detected_objects"])[["label", "confidence", "hazard_type"]], hide_index=True, use_container_width=True)
    else:
        st.info("No photographic evidence currently attached to this incident record.")

    with st.expander("📸 Upload & Analyze Additional Ground Photo Evidence"):
        new_photo = st.file_uploader("Upload incident image (JPG/PNG)", type=["jpg", "jpeg", "png"], key=f"photo_ver_upload_{db_id}")
        if new_photo:
            import uuid
            save_name = f"verif_{uuid.uuid4().hex[:8]}.jpg"
            saved_verif_path = os.path.join("uploads", save_name)
            with open(saved_verif_path, "wb") as f_out:
                f_out.write(new_photo.getbuffer())
            new_vision = analyze_disaster_image(saved_verif_path)
            nv_col1, nv_col2 = st.columns(2)
            with nv_col1:
                st.image(new_vision["annotated_image_path"], caption="Annotated Ground Evidence", use_container_width=True)
            with nv_col2:
                st.success(f"✓ Detected Hazard: **{new_vision['primary_hazard']}** ({new_vision['primary_confidence']}%)")
                st.caption(f"Engine: {new_vision['vision_engine']}")
                if st.button("Attach to this Incident & Corroborate", key=f"attach_btn_{db_id}"):
                    api_client.verify_incident(db_id, "CORROBORATED", st.session_state.get("username", "Responder"), f"Photo evidence attached: {new_vision['primary_hazard']}")
                    load_live_incidents(force_refresh=True)
                    st.rerun()

    # --------------------------------------------------------
    # GEOGRAPHIC INCIDENT CLUSTERS (<30 KM)
    # --------------------------------------------------------
    clusters = find_incident_clusters(selected_incident, verification_incidents, distance_radius_km=30.0)
    if clusters:
        st.markdown('<div class="section-title">🌐 Geographic Proximity & Incident Clusters</div>', unsafe_allow_html=True)
        st.warning(f"⚠️ Found {len(clusters)} other incident reports within 30 km radius. Cross-examine for consolidation:")
        clust_df = pd.DataFrame(clusters)
        st.dataframe(clust_df, hide_index=True, use_container_width=True)

    # --------------------------------------------------------
    # MULTI-SIGNAL VERIFICATION SCORING
    # --------------------------------------------------------
    eval_score = evaluate_verification_confidence(
        selected_incident,
        photo_analysis=vision_result,
        nearby_reports_count=len(clusters)
    )
    st.markdown('<div class="section-title">📊 Multi-Source Verification Confidence Assessment</div>', unsafe_allow_html=True)
    c_ev1, c_ev2 = st.columns([1, 2])
    with c_ev1:
        st.metric("COMPOSITE CONFIDENCE", f"{eval_score['calculated_confidence']}%")
        st.caption(f"Evidence Strength: **{eval_score['evidence_strength']}**")
    with c_ev2:
        st.markdown("**Evidence Signals Correlated:**")
        for sig in eval_score["verification_signals"]:
            st.markdown(f"- {sig}")

    # --------------------------------------------------------
    # LIVE ENVIRONMENTAL & ML RISK CROSS-CHECK FOR VERIFICATION
    # --------------------------------------------------------
    st.markdown('<div class="section-title">🌦️ Environmental & ML Risk Cross-Check</div>', unsafe_allow_html=True)
    inc_loc = (selected_incident.get("location") or "").lower()
    matched_hub = next(
        (h["region"] for h in MONITORING_HUBS_V2 if h["region"].lower() in inc_loc or inc_loc in h["region"].lower()),
        "Sikkim" if "sikkim" in inc_loc else "Jammu & Kashmir" if ("kashmir" in inc_loc or "ramban" in inc_loc or "srinagar" in inc_loc) else "Sikkim"
    )
    try:
        env_check = run_live_prediction(matched_hub)
        ec1, ec2, ec3 = st.columns(3)
        ec1.metric("Cross-Check Hub", matched_hub)
        ec2.metric("ML Susceptibility", f"{env_check.get('risk_level', 'N/A')} ({env_check.get('risk_score', 0)}/100)")
        ec3.metric("Telemetry Mode", env_check.get("data_type", "HISTORICAL"))
    except Exception as _ec_err:
        st.caption(f"Environmental cross-check unavailable: {_ec_err}")

    # Verification Decision Action Panel
    st.markdown('<div class="section-title">⚖️ Admin / Responder Verification Decision</div>', unsafe_allow_html=True)
    verif_notes = st.text_input("Verification Audit Notes", placeholder="Enter field/sensor corroboration notes...", key=f"ver_notes_{db_id}")
    st.caption("Decisions immediately persist to the database with verified_by / verified_at audit metadata.")

    v_c1, v_c2, v_c3, v_c4, v_c5 = st.columns(5)

    with v_c1:
        if st.button("✓ VERIFY", key=f"btn_ver_{db_id}", use_container_width=True, type="primary"):
            api_client.verify_incident(db_id, "VERIFIED", st.session_state.get("username", "Responder"), verif_notes or "Verified through admin/responder review.")
            load_live_incidents(force_refresh=True)
            st.success("✓ Incident marked as officially VERIFIED!")
            st.rerun()

    with v_c2:
        if st.button("📑 CORROBORATE", key=f"btn_corr_{db_id}", use_container_width=True):
            api_client.verify_incident(db_id, "CORROBORATED", st.session_state.get("username", "Responder"), verif_notes or "Additional citizen/sensor evidence corroborated.")
            load_live_incidents(force_refresh=True)
            st.success("✓ Evidence count increased and confidence updated!")
            st.rerun()

    with v_c3:
        if st.button("❌ FALSE ALARM", key=f"btn_rej_{db_id}", use_container_width=True):
            api_client.verify_incident(db_id, "FALSE_ALARM", st.session_state.get("username", "Responder"), verif_notes or "Investigated and dismissed as false alarm.")
            load_live_incidents(force_refresh=True)
            st.warning("⚠️ Incident marked as FALSE ALARM and archived.")
            st.rerun()

    with v_c4:
        if st.button("✅ RESOLVED", key=f"btn_res_{db_id}", use_container_width=True):
            api_client.verify_incident(db_id, "RESOLVED", st.session_state.get("username", "Responder"), verif_notes or "Incident response completed and resolved.")
            load_live_incidents(force_refresh=True)
            st.success("✓ Incident marked as RESOLVED!")
            st.rerun()

    with v_c5:
        if st.button("⚠️ DUPLICATE", key=f"btn_dup_{db_id}", use_container_width=True):
            api_client.verify_incident(db_id, "DUPLICATE", st.session_state.get("username", "Responder"), verif_notes or "Marked duplicate of existing verified cluster.")
            load_live_incidents(force_refresh=True)
            st.info("ℹ Incident marked as DUPLICATE and archived.")
            st.rerun()


def resource_allocation():

    st.markdown(
        """
        <div class="hero">

            <h1>
                🚑 Smart Resource Allocation
            </h1>

            <p>
                Match critical incidents with the
                nearest suitable emergency resources.
            </p>

        </div>
        """,
        unsafe_allow_html=True
    )


    # --------------------------------------------------------
    # RESOURCE SUMMARY (DYNAMIC FLEET METRICS)
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">'
        '📊 Resource Availability & Operational Fleet'
        '</div>',
        unsafe_allow_html=True
    )

    live_res_list = load_live_resources()
    rescue_teams = [
        r for r in live_res_list 
        if "rescue" in r.get("type", "").lower() or "team" in r.get("type", "").lower() or "ndrf" in r.get("name", "").lower() or "sdrf" in r.get("name", "").lower()
    ]
    medical_units = [
        r for r in live_res_list 
        if "hospital" in r.get("type", "").lower() or "medical" in r.get("type", "").lower() or "trauma" in r.get("type", "").lower()
    ]
    shelter_units = [
        r for r in live_res_list 
        if "shelter" in r.get("type", "").lower() or "camp" in r.get("type", "").lower()
    ]

    avail_rescue = sum(1 for r in rescue_teams if r.get("status") in ["AVAILABLE", "RESERVED"])
    avail_med = sum(1 for r in medical_units if r.get("status") in ["AVAILABLE", "RESERVED"])
    avail_shelter = sum(1 for r in shelter_units if r.get("status") in ["AVAILABLE", "RESERVED"])
    avail_total = sum(1 for r in live_res_list if r.get("status") in ["AVAILABLE", "RESERVED"])

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        st.metric("🚑 Rescue Teams", f"{avail_rescue} / {len(rescue_teams)}")

    with c2:
        st.metric("🏥 Hospitals & Trauma", f"{avail_med} / {len(medical_units)}")

    with c3:
        st.metric("🏠 Relief Shelters", f"{avail_shelter} / {len(shelter_units)}")

    with c4:
        st.metric("🚒 Ready Fleet", f"{avail_total} / {len(live_res_list)}")

    st.write("")

    # --------------------------------------------------------
    # SELECT INCIDENT
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">'
        '🎯 Select Incident for Response & Allocation'
        '</div>',
        unsafe_allow_html=True
    )

    active_incidents = [
        incident
        for incident in load_live_incidents()
        if incident.get("status") in ["ACTIVE", "REPORTED", "ANALYZED", "UNDER VERIFICATION", "VERIFIED", "PRIORITIZED", "RESOURCE ASSIGNED", "DISPATCHED"]
    ]

    if not active_incidents:
        st.success("No active incidents currently requiring emergency resources.")
        return

    incident_options = {
        f'{incident["id"]} — {incident["type"]} — {incident["location"]}': incident
        for incident in active_incidents
    }

    selected = st.selectbox("Select Target Incident", list(incident_options.keys()))
    incident = incident_options[selected]
    st.write("")

    # --------------------------------------------------------
    # INCIDENT SUMMARY
    # --------------------------------------------------------

    st.markdown(
        f"""
        <div class="card">
            <span class="pill pill-red">{incident.get("severity", "HIGH")}</span>
            <span class="pill pill-green">{incident.get("lifecycle_stage", incident.get("status", "ACTIVE"))}</span>
            <h2>{incident["type"]} — {incident["location"]}</h2>
            <p>{incident["description"]}</p>
            <b>Reported Affected:</b> {incident.get("affected", "Unknown")}
        </div>
        """,
        unsafe_allow_html=True
    )

    # --------------------------------------------------------
    # DISASTER IMPACT FORECASTING
    # --------------------------------------------------------

    st.markdown('<div class="section-title">📉 Disaster Impact & Needs Forecasting</div>', unsafe_allow_html=True)
    inc_aff = incident.get("affected", 50)
    if isinstance(inc_aff, str):
        try:
            inc_aff = int(re.sub(r"[^\d]", "", inc_aff))
        except Exception:
            inc_aff = 50

    impact_forecast = forecast_disaster_impact(
        disaster_type=incident.get("type", "Landslide"),
        severity=incident.get("severity", "HIGH"),
        location_name=incident.get("location", "Sector Alpha"),
        reported_affected=inc_aff
    )

    fc1, fc2, fc3 = st.columns(3)
    with fc1:
        st.metric("⚠️ Hazard Buffer Radius", f"{impact_forecast['hazard_radius_km']} km")
    with fc2:
        st.metric("👥 Estimated Population at Risk", f"~{impact_forecast['estimated_population_at_risk']}")
    with fc3:
        st.metric("⛺ Displaced Persons Est.", f"~{impact_forecast['potentially_displaced_persons']}")

    with st.expander("📋 Detailed Emergency Requirements & Infrastructure Vulnerabilities", expanded=True):
        sc1, sc2 = st.columns(2)
        with sc1:
            st.markdown(
                f"**🏠 Shelter & Relief Logistics:**\n"
                f"- Emergency Beds Required: **{impact_forecast['shelter_requirements']['beds_needed']}**\n"
                f"- Shelters to Mobilize: **{impact_forecast['shelter_requirements']['facilities_required']}**\n"
                f"- 3-Day Rations Packs: **{impact_forecast['shelter_requirements']['relief_rations_packs']}**"
            )
        with sc2:
            st.markdown(
                f"**🏥 Medical & Trauma Standby:**\n"
                f"- Field Triage Teams: **{impact_forecast['medical_resource_requirements']['triage_teams_needed']}**\n"
                f"- Trauma Beds Reserved: **{impact_forecast['medical_resource_requirements']['trauma_beds_reserved']}**\n"
                f"- Standby Blood Units: **{impact_forecast['medical_resource_requirements']['emergency_blood_units']}**"
            )
        st.markdown("**⚡ Infrastructure Disruption Analysis:**")
        for risk_item in impact_forecast["infrastructure_disruption_risks"]:
            st.markdown(f"- ⚠️ {risk_item}")
        st.caption(f"ℹ️ {impact_forecast['methodology_and_assumptions']} | Uncertainty Margin: {impact_forecast['uncertainty_margin']}")

    st.write("")

    # --------------------------------------------------------
    # DYNAMIC EVACUATION ROUTE PLANNING (GIS ENGINE)
    # --------------------------------------------------------

    st.markdown('<div class="section-title">🗺️ Dynamic Evacuation & Logistics Routing (GIS Engine)</div>', unsafe_allow_html=True)
    st.caption("NetworkX topological graph routing with automated road closure bypasses across Northeast India and Jammu-Srinagar corridors.")

    # Show active closures banner
    for cl in _ACTIVE_ROAD_CLOSURES:
        if cl.get("is_active"):
            st.warning(f"🚫 **ACTIVE ROAD CLOSURE [{cl['closure_id']}]:** {cl['route_name']} ({cl['segment'][0]} ↔ {cl['segment'][1]}). **Cause:** {cl['reason']} ({cl['severity']}). Engine reroutes transit via safe alternative mountain bypasses.")

    rc_col1, rc_col2, rc_col3 = st.columns([1.5, 1.5, 1])
    node_keys = list(ROAD_NODES.keys())

    # Intelligent departure node detection
    default_start_idx = 0
    inc_loc_low = incident.get("location", "").lower()
    for idx, nk in enumerate(node_keys):
        if nk.lower().split("_")[0] in inc_loc_low:
            default_start_idx = idx
            break

    default_dest_idx = 3 if ("sikkim" in inc_loc_low or "gangtok" in inc_loc_low) else 9 if ("ramban" in inc_loc_low or "kashmir" in inc_loc_low) else 3

    with rc_col1:
        start_node = st.selectbox(
            "📍 Origin Node / Hazard Epicenter",
            node_keys,
            index=default_start_idx,
            format_func=lambda k: f"{ROAD_NODES[k]['label']} ({k})"
        )
    with rc_col2:
        dest_node = st.selectbox(
            "🎯 Destination Node / Evacuation Center",
            node_keys,
            index=min(default_dest_idx, len(node_keys) - 1),
            format_func=lambda k: f"{ROAD_NODES[k]['label']} ({k})"
        )
    with rc_col3:
        routing_algo = st.radio("⚡ Routing Algorithm", ["Dijkstra (Shortest Time)", "A* (Heuristic Guided)"], index=0)
        algo_code = "astar" if "A*" in routing_algo else "dijkstra"

    if start_node == dest_node:
        st.info("Origin and Destination nodes are identical (Distance: 0 km). Please select an evacuation endpoint.")
    else:
        route_plan = plan_evacuation_route(start_node, dest_node, algorithm=algo_code)
        if "error" in route_plan:
            st.error(route_plan["error"])
        else:
            rm1, rm2, rm3 = st.columns(3)
            with rm1:
                st.metric("🛣️ Safe Route Distance", f"{route_plan['total_distance_km']} km")
            with rm2:
                st.metric("⏱️ Estimated Travel Time", f"{route_plan['estimated_travel_time_min']} min")
            with rm3:
                st.metric("🛡️ Corridor Security", route_plan["status_note"])

            route_steps = " ➔ ".join(route_plan["primary_route"])
            st.markdown(f"**Primary Safe Transit Path:** `{route_steps}`")

            if route_plan.get("alternative_route") and route_plan["alternative_route"] != route_plan["primary_route"]:
                st.caption(f"Unrestricted Baseline (Ignoring Closures): {' ➔ '.join(route_plan['alternative_route'])} ({route_plan['alternative_distance_km']} km, {route_plan['alternative_time_min']} min)")

            if route_plan.get("coordinates"):
                route_df = pd.DataFrame(route_plan["coordinates"])
                st.map(route_df[["lat", "lon"]], zoom=8)

    st.write("")

    # --------------------------------------------------------
    # MULTI-CRITERIA DECISION ANALYSIS (MCDA) RESOURCE MATCHING
    # --------------------------------------------------------

    st.markdown('<div class="section-title">🤖 AI Resource Optimization & MCDA Ranking</div>', unsafe_allow_html=True)
    st.caption("Multi-Criteria Decision Analysis weighting: Proximity/ETA (40%), Specialization Fit (35%), Readiness Status (25%).")

    ranked_res = find_optimal_resources(incident, live_res_list)
    top_recommended = ranked_res[0]["resource"] if ranked_res else None
    top_eta = ranked_res[0]["eta_minutes"] if ranked_res else 30
    top_dist = ranked_res[0]["distance_km"] if ranked_res else 15.0

    if ranked_res:
        rank_data = []
        for rank_i, item in enumerate(ranked_res[:6], 1):
            r = item["resource"]
            rank_data.append({
                "Rank": f"#{rank_i}",
                "Resource Name": r.get("name", "Unknown"),
                "Type": r.get("type", "Unit"),
                "Specialization": r.get("specialization", "General"),
                "Base Location": r.get("location", "HQ"),
                "Status": item["status"],
                "Distance": f"{item['distance_km']} km",
                "ETA": f"{item['eta_minutes']} min",
                "Match Score": f"{item['match_score']}%"
            })
        st.dataframe(pd.DataFrame(rank_data), hide_index=True, use_container_width=True)

    recommendations = recommend_resources(incident)
    hospital = recommendations["hospital"]
    hospital_distance = recommendations["hospital_distance"]
    shelter = recommendations["shelter"]
    shelter_distance = recommendations["shelter_distance"]

    st.markdown(
        f"""
        <div class="ai-result">
            <div class="ai-title">⚡ HIGHEST-RANKED DISASTER RESPONSE MATCH</div>
            <h2>🚑 {top_recommended['name'] if top_recommended else 'No Unit Available'}</h2>
            <p>Matched with <b>{ranked_res[0]['match_score'] if ranked_res else 0}%</b> composite suitability based on terrain proximity, emergency specialization, and real-time operational availability.</p>
            <hr>
            <h3>🚑 Selected Emergency Unit</h3>
            <p>{top_recommended['name'] if top_recommended else 'N/A'}</p>
            <p class="muted">
                Status: {top_recommended['status'] if top_recommended else 'UNAVAILABLE'} | 
                Distance: {top_dist} km | 
                Estimated ETA: {top_eta} minutes | 
                Capacity: {top_recommended.get('capacity', 10) if top_recommended else 0} responders
            </p>
            <h3>🏥 Medical Support Center</h3>
            <p>{hospital['name'] if hospital else 'No nearby hospital found'}</p>
            <p class="muted">Distance: {f'{hospital_distance:.1f} km' if hospital_distance is not None else 'N/A'} | Capacity: {hospital.get('capacity', 'N/A') if hospital else 'N/A'}</p>
            <h3>🏠 Evacuation Shelter</h3>
            <p>{shelter['name'] if shelter else 'No nearby shelter found'}</p>
            <p class="muted">Distance: {f'{shelter_distance:.1f} km' if shelter_distance is not None else 'N/A'} | Capacity: {shelter.get('capacity', 'N/A') if shelter else 'N/A'}</p>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.write("")

    # --------------------------------------------------------
    # AVAILABLE RESOURCES (LIVE DATABASE)
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">'
        '🚨 Live Emergency Resources Fleet'
        '</div>',
        unsafe_allow_html=True
    )

    if live_res_list:
        res_df = pd.DataFrame([
            {
                "Resource Name": r["name"],
                "Type": r["type"],
                "Specialization": r.get("specialization", "General"),
                "Location": r["location"],
                "Available Capacity": f'{r["capacity"]} / {r.get("total_capacity", 10)}',
                "Status": r["status"]
            }
            for r in live_res_list
        ])
    else:
        res_df = pd.DataFrame(columns=["Resource Name", "Type", "Specialization", "Location", "Available Capacity", "Status"])

    st.dataframe(
        res_df,
        hide_index=True,
        use_container_width=True
    )

    # --------------------------------------------------------
    # DISPATCH BUTTON
    # --------------------------------------------------------

    is_simulated = st.checkbox("Simulate Dispatch (Training Mode)", value=False, help="Uncheck for operational deployment that commits directly to the active emergency database.")

    if st.button(
        "🚑 DISPATCH RECOMMENDED RESOURCE",
        use_container_width=True,
        type="primary"
    ):
        if top_recommended:
            db_inc_id = incident.get("db_id") or int(incident["id"].replace("INC-", ""))
            res_id = top_recommended.get("id") or 1

            if not is_simulated:
                dispatch_res = api_client.dispatch_resource(
                    resource_id=res_id,
                    incident_id=db_inc_id,
                    notes=f"Emergency dispatch to {incident['location']} (ETA: {top_eta}m)."
                )
                load_live_resources(force_refresh=True)
                load_live_incidents(force_refresh=True)

            mode_tag = "[SIMULATED TRAINING DISPATCH]" if is_simulated else "[OPERATIONAL EMERGENCY DISPATCH]"
            st.success(
                f"✓ {mode_tag} {top_recommended['name']} has been officially assigned and dispatched to {incident['id']} ({incident['location']})."
            )
            st.info(f"⏱️ Estimated arrival time: {top_eta} minutes | Rescue capacity: {top_recommended.get('capacity', 10)} personnel")
            st.info("⚡ Status updated to: DISPATCHED across Emergency Network")
        else:
            st.error("No available rescue team can currently be assigned.")

    st.divider()
    st.markdown('<div class="section-title">🆘 Incoming Citizen SOS & Resource Requests</div>', unsafe_allow_html=True)
    sos_q = api_client.get_sos_requests()
    req_q = api_client.get_resource_requests()
    t_sos, t_req = st.tabs([f"🚨 Citizen SOS ({len(sos_q)})", f"📦 Resource Requests ({len(req_q)})"])
    with t_sos:
        if not sos_q:
            st.caption("No active citizen SOS requests.")
        for s in sos_q[:10]:
            with st.expander(f"{s['sos_code']} | {s['category']} — {s['location']} ({s['status']})"):
                st.write(s.get("description") or "No description provided.")
                new_s = st.selectbox("Update SOS Status", ["DISPATCH_REQUESTED", "ACKNOWLEDGED", "RESPONDER_DISPATCHED", "RESOLVED", "CANCELLED"], key=f"sos_st_{s['id']}")
                notes_s = st.text_input("Responder Notes", value=s.get("responder_notes", ""), key=f"sos_nt_{s['id']}")
                if st.button("Update SOS", key=f"sos_btn_{s['id']}"):
                    api_client.update_sos_request(s["id"], {"status": new_s, "responder_notes": notes_s})
                    st.success("SOS updated.")
                    st.rerun()
    with t_req:
        if not req_q:
            st.caption("No citizen resource requests.")
        for r in req_q[:10]:
            with st.expander(f"{r['request_code']} | {r['category']} x{r['quantity_or_people']} — {r['location']} ({r['status']})"):
                st.write(r.get("details") or "No extra details.")
                new_r = st.selectbox("Update Request Status", ["SUBMITTED", "UNDER_REVIEW", "APPROVED", "FULFILLING", "DELIVERED", "REJECTED"], key=f"req_st_{r['id']}")
                notes_r = st.text_input("Coordinator Notes", value=r.get("admin_notes", ""), key=f"req_nt_{r['id']}")
                if st.button("Update Request", key=f"req_btn_{r['id']}"):
                    api_client.update_resource_request(r["id"], {"status": new_r, "admin_notes": notes_r})
                    st.success("Resource request updated.")
                    st.rerun()

def citizen_reports():

    st.markdown(
        """
        <div class="hero">

            <h1>
                📱 Citizen Emergency Reporting
            </h1>

            <p>
                Report disasters directly to the
                GEOSHIELD emergency intelligence network.
            </p>

        </div>
        """,
        unsafe_allow_html=True
    )


    st.info(
        "🚨 In an actual deployment, this module can "
        "capture GPS coordinates, photos, videos and "
        "timestamped field evidence."
    )


    # --------------------------------------------------------
    # REPORT FORM
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-title">'
        '📥 Submit Emergency Report'
        '</div>',
        unsafe_allow_html=True
    )


    with st.form(
        "citizen_emergency_report"
    ):

        disaster_type = st.selectbox(

            "Disaster Type",

            [
                "Flood",
                "Landslide",
                "Earthquake",
                "Fire",
                "Cyclone",
                "Other"
            ]

        )


        location = st.text_input(

            "Location",

            placeholder="Example: Srinagar"

        )


        description = st.text_area(

            "Describe the emergency",

            height=150,

            placeholder=(
                "Example: Severe flooding has entered "
                "houses. Several families are trapped "
                "and roads are blocked."
            )

        )


        affected = st.number_input(

            "Estimated people affected",

            min_value=1,

            max_value=100000,

            value=50

        )


        evidence = st.file_uploader(

            "Upload photo evidence (optional)",

            type=[
                "jpg",
                "jpeg",
                "png"
            ]

        )


        submit = st.form_submit_button(

            "🚨 SUBMIT EMERGENCY REPORT",

            use_container_width=True,

            type="primary"

        )


    # --------------------------------------------------------
    # PROCESS REPORT
    # --------------------------------------------------------

    if submit:

        if not location.strip():

            st.warning(
                "Please enter the incident location."
            )

            return


        if not description.strip():

            st.warning(
                "Please describe the emergency."
            )

            return


        # Combine information for AI

        report_text = (

            disaster_type
            + " "
            + location
            + " "
            + description

        )


        # Analyze using our AI engine

        analysis = analyze_incident(

            report_text

        )


        # Override affected estimate

        analysis["affected"] = int(
            affected
        )


        # Save uploaded photographic evidence if provided
        saved_photo_path = None
        if evidence is not None:
            import uuid
            ext = evidence.name.split(".")[-1] if "." in evidence.name else "jpg"
            fname = f"evidence_{uuid.uuid4().hex[:8]}.{ext}"
            os.makedirs("uploads", exist_ok=True)
            saved_photo_path = os.path.join("uploads", fname)
            with open(saved_photo_path, "wb") as f_out:
                f_out.write(evidence.getbuffer())

        # Add incident with persistent DB commitment
        incident_id = add_incident_to_command_center(
            analysis,
            description,
            photo_path=saved_photo_path
        )


        # ----------------------------------------------------
        # SUCCESS
        # ----------------------------------------------------

        st.success(

            f"✓ Emergency report submitted successfully."

        )


        st.info(

            f"Incident ID: {incident_id}"

        )


        # ----------------------------------------------------
        # AI RESULT
        # ----------------------------------------------------

        result_col1, result_col2, result_col3 = (
            st.columns(3)
        )


        with result_col1:

            st.metric(

                "Disaster",

                analysis["type"]

            )


        with result_col2:

            st.metric(

                "AI Priority",

                analysis["severity"]

            )


        with result_col3:

            st.metric(

                "Confidence",

                f'{analysis["confidence"]}%'

            )


        st.success(

            "✓ The incident has been added to "
            "the Emergency Command Center."

        )


        st.info(

            "Open **Command Center** from the sidebar "
            "to view the incident on the map."

        )


        # Evidence status

        if evidence:

            st.success(
                "📷 Evidence uploaded successfully."
            )

        else:

            st.caption(
                "No photo evidence attached."
            )


# ============================================================
# MULTI-DISASTER INTELLIGENCE & EARLY WARNINGS
# ============================================================

def multi_disaster_intelligence():
    st.markdown(
        """
        <div class="hero">
            <h1>🌊 Multi-Disaster Intelligence & Early Warnings</h1>
            <p>Cascading hazard modeling • multi-disaster risk chains • automated early warning escalation</p>
        </div>
        """,
        unsafe_allow_html=True
    )

    tab_cascade, tab_alerts = st.tabs(["🌪️ Cascading Disaster Risk Chains", "📢 Early Warning & Alert Dispatch"])

    with tab_cascade:
        st.markdown('<div class="section-title">⚡ Multi-Hazard Cascading Analysis</div>', unsafe_allow_html=True)
        st.caption("Simulates cross-hazard domino effects, systemic infrastructure cutoffs, and downstream secondary emergencies.")

        col_h1, col_h2, col_h3 = st.columns([1.5, 1.2, 2])
        with col_h1:
            hazard_choice = st.selectbox(
                "Primary Hazard Domain",
                ["Landslide", "Flood", "Earthquake", "Cyclone", "Forest Fire"],
                format_func=lambda h: f"{HAZARD_PROFILES[h]['icon']} {h}"
            )
        with col_h2:
            hazard_sev = st.selectbox("Primary Severity", ["CRITICAL", "HIGH", "MODERATE", "LOW"], index=1)
        with col_h3:
            default_locations = {
                "Landslide": "NH-10 Teesta River Corridor, Sikkim",
                "Flood": "Brahmaputra Floodplain, Lower Assam",
                "Earthquake": "Main Boundary Thrust Zone, Kashmir Valley",
                "Cyclone": "Northeast Bay of Bengal Coastal Feeder Zone",
                "Forest Fire": "Pine Canopy Slopes, Ramban Sector, J&K"
            }
            hazard_loc = st.text_input("Disaster Epicenter / Region", value=default_locations.get(hazard_choice, "Sikkim Basin"))

        analysis = analyze_cascading_disaster(hazard_choice, hazard_sev, hazard_loc)

        # Overview Card
        st.markdown(
            f"""
            <div class="card" style="border-left: 4px solid #ef4444;">
                <span class="pill pill-red">{hazard_sev}</span>
                <span class="pill pill-blue">{hazard_choice.upper()}</span>
                <h2>{analysis['icon']} {hazard_choice}: {hazard_loc}</h2>
                <p>{analysis['hazard_description']}</p>
                <b>Primary Triggers:</b> {', '.join(analysis['primary_triggers'])}<br>
                <b>Critical High-Risk Corridors:</b> {', '.join(analysis['critical_regions'])}<br>
                <b>Active Telemetry Sensors:</b> {', '.join(analysis['monitoring_sensors'])}
            </div>
            """,
            unsafe_allow_html=True
        )

        st.warning(f"⚠️ **SECONDARY CASCADE ALERT:** {analysis['secondary_hazard_alert']}")

        # Cascading Domino Chain Visual Timeline
        st.markdown("### 🔗 Cascading Domino Chain Evolution")
        for stage in analysis["cascading_chain"]:
            st.markdown(
                f"""
                <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid #334155; border-radius: 8px; padding: 12px; margin-bottom: 8px;">
                    <b style="color: #38bdf8;">Stage {stage['stage']}: {stage['phenomenon']}</b>
                    <div style="color: #cbd5e1; font-size: 13px; margin-top: 4px;"><b>Impact:</b> {stage['impact']}</div>
                    <div style="color: #f87171; font-size: 12px; margin-top: 2px;">⚠️ <b>Vulnerability / Cutoff:</b> {stage['vulnerability']}</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        # Actionable Preparedness & Mitigation
        st.markdown("### 🛡️ Recommended Emergency Preparedness & Containment Protocols")
        for rec in analysis["recommended_actions"]:
            st.markdown(f"- ✅ **{rec}**")

    with tab_alerts:
        st.markdown('<div class="section-title">📢 Automated Early Warning Console</div>', unsafe_allow_html=True)
        st.caption("Standardized NDMA / CAP emergency warning engine with escalation routing and supervisor broadcast verification.")

        # Escalation matrix info
        with st.expander("ℹ️ Escalation Protocol Matrix (NDMA Compliant)", expanded=False):
            st.markdown(
                "- **CRITICAL:** High casualty threat / massive infrastructure loss. Multi-channel broadcast (In-App, SMS, Siren). **Requires Supervisor / Commander approval before transmission.**\n"
                "- **HIGH:** Severe hazard development. Dispatched automatically to on-duty responders and medical triage units.\n"
                "- **MODERATE:** Watch advisory. Dispatched to sector coordinators for readiness.\n"
                "- **LOW:** Routine situational observation bulletin."
            )

        with st.form("create_early_warning_form"):
            w_c1, w_c2, w_c3 = st.columns(3)
            with w_c1:
                warn_type = st.selectbox("Hazard Category", ["Landslide", "Flood", "Earthquake", "Cyclone", "Forest Fire"])
            with w_c2:
                warn_sev = st.selectbox("Warning Severity", ["CRITICAL", "HIGH", "MODERATE", "LOW"])
            with w_c3:
                warn_pop = st.number_input("Population at Risk", min_value=10, max_value=500000, value=250)

            w_title = st.text_input("Alert Title", value=f"URGENT: Impending {warn_sev} {warn_type} Threat")
            w_loc = st.text_input("Target Area / Corridor", value="NH-10 Siliguri-Gangtok Corridor")
            w_msg = st.text_area("Emergency Warning Broadcast Text", value=f"{warn_sev} warning for {warn_type} in {w_loc}. Flash slope failure and arterial blockages expected. Evacuate low-lying and active slip zones immediately.")

            submit_warn = st.form_submit_button("🚨 ISSUE EARLY WARNING ALERT", use_container_width=True)

        if submit_warn:
            # Check duplicate alert within active list
            existing = api_client.get_alerts()
            duplicate = any(
                a.get("disaster_type", "").lower() == warn_type.lower() and 
                a.get("location", "").lower() == w_loc.lower() and
                a.get("status") in ["BROADCAST", "APPROVED", "DRAFT"]
                for a in existing
            )
            if duplicate:
                st.warning(f"⚠️ An active early warning for {warn_type} in {w_loc} was already issued. Preventing duplicate transmission.")
            else:
                alert_payload = {
                    "title": w_title,
                    "disaster_type": warn_type,
                    "risk_level": warn_sev,
                    "location": w_loc,
                    "affected_population": warn_pop,
                    "message": w_msg,
                    "target_audience": "Responders & Public" if warn_sev in ["CRITICAL", "HIGH"] else "Responders",
                    "channels": "In-App, SMS, Public Siren" if warn_sev == "CRITICAL" else "In-App, SMS"
                }
                res = api_client.create_alert(alert_payload)
                if warn_sev == "CRITICAL":
                    st.warning(f"🔒 Alert {res.get('alert_code')} generated in DRAFT / PENDING_APPROVAL status. Supervisor authorization required before transmission.")
                else:
                    st.success(f"✓ Early Warning {res.get('alert_code')} successfully broadcast to emergency responders!")
                st.rerun()

        # Display Live Alerts Feed
        st.markdown('<div class="section-title">📡 Active Emergency Warnings Feed</div>', unsafe_allow_html=True)
        all_alerts = api_client.get_alerts()
        if not all_alerts:
            st.info("No active emergency warnings currently registered.")
        else:
            for al in all_alerts:
                is_pending = al.get("status") in ["DRAFT", "PENDING_SUPERVISOR_APPROVAL"]
                is_ack = al.get("status") == "ACKNOWLEDGED"
                border_col = "#ef4444" if al.get("risk_level") == "CRITICAL" else "#f59e0b" if al.get("risk_level") == "HIGH" else "#3b82f6"
                
                with st.container():
                    st.markdown(
                        f"""
                        <div style="background: rgba(30, 41, 59, 0.7); border-left: 5px solid {border_col}; border-radius: 8px; padding: 14px; margin-bottom: 12px;">
                            <div style="display:flex; justify-content:space-between; align-items:center;">
                                <span style="font-weight:700; color:{border_col}; font-size:15px;">[{al.get('alert_code')}] {al.get('title')}</span>
                                <span style="font-size:12px; color:#94a3b8;">Issued: {al.get('created_at')}</span>
                            </div>
                            <div style="font-size:13px; color:#e2e8f0; margin-top:6px;">📍 <b>Location:</b> {al.get('location')} | 👥 <b>At Risk:</b> {al.get('affected_population')} | 📡 <b>Channels:</b> {al.get('channels')}</div>
                            <div style="font-size:13px; color:#cbd5e1; margin-top:6px; background:rgba(0,0,0,0.25); padding:8px; border-radius:4px;">{al.get('message')}</div>
                            <div style="font-size:12px; color:#38bdf8; margin-top:6px;">Status: <b>{al.get('status')}</b> {f"| Approved By: {al.get('approved_by')}" if al.get('approved_by') else ""} {f"| Ack By: {al.get('acknowledged_by')}" if al.get('acknowledged_by') else ""}</div>
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

                    act_c1, act_c2 = st.columns([1, 1])
                    if is_pending:
                        with act_c1:
                            if st.button(f"✅ Authorize Public Broadcast ({al.get('alert_code')})", key=f"app_{al['id']}", type="primary"):
                                api_client.approve_alert(al["id"], approver_name=st.session_state.get("username", "Supervisor"))
                                st.success("Warning authorized for emergency broadcast!")
                                st.rerun()
                    elif not is_ack:
                        with act_c2:
                            if st.button(f"✋ Acknowledge Receipt ({al.get('alert_code')})", key=f"ack_{al['id']}"):
                                api_client.acknowledge_alert(al["id"], responder_name=st.session_state.get("username", "Responder"))
                                st.success("Alert receipt acknowledged.")
                                st.rerun()


# ============================================================
# ANALYTICS
# ============================================================

def analytics():
    st.markdown(
        """
        <div class="hero">
            <h1>📊 Advanced Disaster Analytics & Operational Intelligence</h1>
            <p>Real-time database statistics • multi-dimensional incident breakdown • historical trends & audit exports</p>
        </div>
        """,
        unsafe_allow_html=True
    )

    # 1. Real SQL / DB Aggregated Analytics
    analytics_data = api_client.get_analytics()
    total_incidents = analytics_data.get("total_incidents", 0)
    critical_count = analytics_data.get("critical_incidents", 0)
    resolved_count = analytics_data.get("resolved_incidents", 0)
    total_affected = analytics_data.get("total_affected", 0)
    total_casualties = analytics_data.get("total_casualties", 0)
    total_injuries = analytics_data.get("total_injuries", 0)
    res_stats = analytics_data.get("resources", {})
    active_alerts_cnt = analytics_data.get("active_alerts", 0)

    # Headline Metrics
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Total Incidents", total_incidents)
    with c2:
        st.metric("Critical Threats", critical_count)
    with c3:
        st.metric("Resolved Incidents", resolved_count)
    with c4:
        st.metric("People Affected", total_affected)

    c5, c6, c7, c8 = st.columns(4)
    with c5:
        st.metric("Casualties / Injuries", f"{total_casualties} / {total_injuries}")
    with c6:
        st.metric("Fleet Utilization", f"{res_stats.get('utilization_pct', 0)}%")
    with c7:
        st.metric("Active Emergency Units", f"{res_stats.get('dispatched', 0)} / {res_stats.get('total', 0)}")
    with c8:
        st.metric("Active Warnings", active_alerts_cnt)

    st.write("")

    # 2. Interactive Incident Filtering & Breakdown
    st.markdown('<div class="section-title">🔍 Incident Records & Multidimensional Breakdown</div>', unsafe_allow_html=True)
    all_incs = load_live_incidents()
    df_all = pd.DataFrame(all_incs) if all_incs else pd.DataFrame(st.session_state.incidents)

    if not df_all.empty:
        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
            all_types = ["ALL"] + sorted(list(df_all["type"].dropna().unique()))
            sel_type = st.selectbox("Filter Hazard Type", all_types)
        with f_col2:
            all_sevs = ["ALL"] + sorted(list(df_all["severity"].dropna().unique()))
            sel_sev = st.selectbox("Filter Severity", all_sevs)
        with f_col3:
            all_locs = ["ALL"] + sorted(list(df_all["location"].dropna().unique()))
            sel_loc = st.selectbox("Filter Location", all_locs)

        filtered_df = df_all.copy()
        if sel_type != "ALL":
            filtered_df = filtered_df[filtered_df["type"] == sel_type]
        if sel_sev != "ALL":
            filtered_df = filtered_df[filtered_df["severity"] == sel_sev]
        if sel_loc != "ALL":
            filtered_df = filtered_df[filtered_df["location"] == sel_loc]

        # Charts
        ch1, ch2 = st.columns(2)
        with ch1:
            st.markdown("#### ⚠️ Incidents by Severity")
            sev_counts = filtered_df["severity"].value_counts()
            if not sev_counts.empty:
                st.bar_chart(sev_counts)
            else:
                st.caption("No records matching current filters.")

        with ch2:
            st.markdown("#### 🌪️ Incidents by Hazard Type")
            type_counts = filtered_df["type"].value_counts()
            if not type_counts.empty:
                st.bar_chart(type_counts)
            else:
                st.caption("No records matching current filters.")

        ch3, ch4 = st.columns(2)
        with ch3:
            st.markdown("#### 📍 Regional Distribution")
            reg_counts = filtered_df["location"].value_counts().head(8)
            if not reg_counts.empty:
                st.bar_chart(reg_counts)
            else:
                st.caption("No records matching current filters.")

        with ch4:
            st.markdown("#### 🔄 Lifecycle & Verification Status")
            if "status" in filtered_df.columns:
                stat_counts = filtered_df["status"].value_counts()
                st.bar_chart(stat_counts)
            else:
                st.caption("No records matching current filters.")

        # Data Table
        st.markdown(f"#### 📋 Filtered Incidents ({len(filtered_df)} matches)")
        disp_cols = [c for c in ["id", "type", "location", "severity", "status", "affected", "reported_at"] if c in filtered_df.columns]
        st.dataframe(filtered_df[disp_cols] if disp_cols else filtered_df, hide_index=True, use_container_width=True)

    # 3. Genuine Historical Disaster Benchmark Trends
    st.markdown('<div class="section-title">📜 Historical Landslide Disaster Trends (GSI / NASA India Catalog)</div>', unsafe_allow_html=True)
    st.caption("Documented historical landslides across Northeast India & Jammu & Kashmir (1998 - 2024).")
    hist_file = os.path.join(os.path.dirname(__file__), "data", "historical_landslides_india.csv")
    if os.path.exists(hist_file):
        hist_df = pd.read_csv(hist_file)
        h_col1, h_col2 = st.columns([1.2, 1])
        with h_col1:
            st.markdown("##### Historical Frequency by Region / State")
            st.bar_chart(hist_df["state"].value_counts())
        with h_col2:
            st.markdown("##### Historical Catalog Highlights")
            disp_h_cols = [c for c in ["event_id", "date", "state", "location", "trigger", "fatalities", "risk_level"] if c in hist_df.columns]
            st.dataframe(
                hist_df[disp_h_cols].head(6),
                hide_index=True,
                use_container_width=True
            )
    else:
        st.info("Historical catalog data file loading...")

    # 4. Data Export & Operational Reporting
    st.markdown('<div class="section-title">📥 Data Export & Operational Reporting</div>', unsafe_allow_html=True)
    st.caption("Export tamper-evident audit records and fleet telemetry in standardized CSV format for district magistrates and disaster relief agencies.")

    exp_col1, exp_col2, exp_col3 = st.columns(3)
    with exp_col1:
        if not df_all.empty:
            csv_inc = df_all.to_csv(index=False).encode('utf-8')
            st.download_button(
                label="📄 Export Incidents (CSV)",
                data=csv_inc,
                file_name=f"geoshield_incidents_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True
            )
    with exp_col2:
        live_res = load_live_resources()
        if live_res:
            csv_res = pd.DataFrame(live_res).to_csv(index=False).encode('utf-8')
            st.download_button(
                label="🚑 Export Resources Fleet (CSV)",
                data=csv_res,
                file_name=f"geoshield_fleet_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True
            )
    with exp_col3:
        # Audit logs from first active incident or all
        audit_records = []
        for inc_item in (all_incs or st.session_state.incidents)[:5]:
            db_id = inc_item.get("db_id") or int(str(inc_item.get("id", "1")).replace("INC-", ""))
            logs = api_client.get_audit_logs(db_id)
            for l in logs:
                l["incident_id"] = inc_item.get("id")
                audit_records.append(l)
        if audit_records:
            csv_aud = pd.DataFrame(audit_records).to_csv(index=False).encode('utf-8')
            st.download_button(
                label="📜 Export Audit Trails (CSV)",
                data=csv_aud,
                file_name=f"geoshield_audit_trails_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True
            )

    # 5. Administrator Console (if user is Administrator)
    if st.session_state.get("role") == "Administrator":
        st.markdown('<div class="section-title">🛡️ System Administration & User Management</div>', unsafe_allow_html=True)
        with st.expander("🔐 User Management & Access Control", expanded=True):
            users_list = api_client.get_users()
            st.markdown("##### Registered User Accounts")
            if users_list:
                user_disp = pd.DataFrame([
                    {
                        "ID": u["id"],
                        "Username": u["username"],
                        "Role": u["role"],
                        "Full Name": u["full_name"],
                        "Organization": u["organization"],
                        "Active": "✓" if u["is_active"] else "✗",
                        "Created": u["created_at"]
                    }
                    for u in users_list
                ])
                st.dataframe(user_disp, hide_index=True, use_container_width=True)

            st.markdown("##### Create Authorized User Account")
            with st.form("admin_create_user_form"):
                u_c1, u_c2, u_c3 = st.columns(3)
                with u_c1:
                    new_uname = st.text_input("Username", placeholder="e.g. duty_officer")
                with u_c2:
                    new_role = st.selectbox("Role", ["Emergency Responder", "Administrator", "Citizen"])
                with u_c3:
                    new_pwd = st.text_input("Password", type="password", placeholder="Min 6 characters")

                u_name = st.text_input("Full Name", placeholder="Inspector Rajesh Kumar")
                u_org = st.text_input("Agency / Organization", placeholder="State Disaster Management Authority (SDMA)")

                create_u_btn = st.form_submit_button("➕ CREATE AUTHORIZED USER", use_container_width=True)

            if create_u_btn:
                if not new_uname or not new_pwd:
                    st.error("Username and password are required.")
                elif len(new_pwd) < 4:
                    st.error("Password must be at least 4 characters long.")
                else:
                    create_res = api_client.create_user(
                        username=new_uname,
                        password=new_pwd,
                        role=new_role,
                        full_name=u_name,
                        organization=u_org
                    )
                    if create_res.get("success"):
                        st.success(f"✓ User '{new_uname}' successfully created with role '{new_role}'. Passwords hashed using PBKDF2-HMAC-SHA256.")
                        st.rerun()
                    else:
                        st.error(create_res.get("error", "Failed to create user."))
    # ============================================================

def data_intelligence_dashboard():
    import time
    from datetime import datetime, timezone

    st.markdown("""
    <div style="background:linear-gradient(135deg,#0a1628 0%,#0d2137 100%);
         border-bottom:2px solid #0e4d8c; padding:24px 28px 20px;">
      <div style="font-size:28px; font-weight:800; color:#f8fafc; letter-spacing:1.5px;">
        🛰️ DATA INTELLIGENCE CENTRE
      </div>
      <div style="color:#7dd3fc; font-size:13px; margin-top:4px;">
        Real-time status of all integrated environmental data pipelines
      </div>
    </div>
    """, unsafe_allow_html=True)

    st.write("")

    # ================================================================
    # SECTION 1 – PIPELINE HEALTH
    # ================================================================
    st.markdown("### 📡 Data Source Status")

    STATUS_COLORS = {
        "INTEGRATED":             ("#052e1a", "#1a7a44", "#86efac", "🟢 LIVE"),
        "ACTIVE_FALLBACK":        ("#0d2a22", "#1f6f54", "#6ee7b7", "🟢 FALLBACK ACTIVE"),
        "PARTIAL":                ("#1a2e05", "#4a7a1a", "#bef264", "🔵 PARTIAL"),
        "OPTIONAL":               ("#1a1a2e", "#3d3d7a", "#a5b4fc", "📋 OPTIONAL"),
        "PENDING":                ("#2e1a05", "#7a4a1a", "#fde68a", "🟡 PENDING"),
        "PENDING_CREDENTIALS":    ("#2e1a05", "#7a4a1a", "#fde68a", "🔑 NEEDS AUTH"),
        "DOCUMENTED":             ("#1a1a2e", "#3d3d7a", "#a5b4fc", "📋 DOCUMENTED"),
        "UNAVAILABLE":            ("#2e0a0a", "#7a1a1a", "#fca5a5", "🔴 UNAVAILABLE"),
    }

    try:
        health = get_pipeline_health_v2()
        sources = health.get("sources", {})

        col1, col2 = st.columns(2)
        source_items = list(sources.items())
        mid = (len(source_items) + 1) // 2

        for col, items in [(col1, source_items[:mid]), (col2, source_items[mid:])]:
            with col:
                for src_key, src_info in items:
                    status = src_info.get("status", "UNAVAILABLE")
                    bg, border, text, label = STATUS_COLORS.get(status, STATUS_COLORS["UNAVAILABLE"])
                    auth = src_info.get("auth", "—")
                    ttl = src_info.get("ttl_seconds")
                    note = src_info.get("note", "")
                    ttl_txt = f"{ttl//60} min cache" if ttl else "No cache"
                    readable = src_key.replace("_", " ").title()
                    st.markdown(f"""
                    <div style="background:{bg}; border:1px solid {border}; border-radius:10px;
                         padding:12px 14px; margin-bottom:8px;">
                      <div style="display:flex; justify-content:space-between; align-items:center;">
                        <span style="color:#f8fafc; font-weight:700; font-size:13px;">{readable}</span>
                        <span style="background:{border}; color:{text}; font-size:11px;
                               font-weight:700; padding:2px 8px; border-radius:6px;">{label}</span>
                      </div>
                      <div style="color:#8fa9c2; font-size:11px; margin-top:5px;">
                        🔑 Auth: {auth} &nbsp;|&nbsp; ⏱️ {ttl_txt}
                        {"&nbsp;|&nbsp; ℹ️ " + note if note else ""}
                      </div>
                    </div>
                    """, unsafe_allow_html=True)
    except Exception as e:
        st.warning(f"Could not load pipeline health: {e}")

    st.divider()

    # ================================================================
    # SECTION 2 – LIVE HUB OBSERVATIONS
    # ================================================================
    st.markdown("### 🌍 Live Regional Observations")

    with st.spinner("Fetching live observations from all monitoring hubs..."):
        try:
            all_obs = ingest_all_hubs_v2()
        except Exception as e:
            all_obs = []
            st.error(f"Hub ingestion failed: {e}")

    if all_obs:
        # Summary metrics row
        live_count = sum(1 for o in all_obs if o.get("data_type") == "LIVE")
        partial_count = sum(1 for o in all_obs if o.get("data_type") == "PARTIAL_LIVE")
        hist_count = len(all_obs) - live_count - partial_count

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Hubs Monitored", len(all_obs))
        c2.metric("🟢 Live", live_count)
        c3.metric("🔵 Partial", partial_count)
        c4.metric("🟡 Historical", hist_count)

        st.write("")

        for obs in all_obs:
            region = obs.get("region", "?")
            badge  = obs.get("provenance_badge", "?")
            dt     = obs.get("data_type", "?")
            ts     = obs.get("fetched_at", "?")
            meas   = obs.get("measurements", {})
            station = obs.get("station_name", "")

            # Choose card border colour by data type
            border_col = "#1a7a44" if dt == "LIVE" else "#2d5a7a" if dt == "PARTIAL_LIVE" else "#5a4a1a"

            with st.expander(f"{badge}  —  {region} ({station})", expanded=False):
                st.markdown(f"""
                <div style="display:flex; gap:12px; margin-bottom:10px; flex-wrap:wrap;">
                  <span style="background:#0d2137; border:1px solid {border_col}; border-radius:6px;
                       color:#7dd3fc; font-size:11px; padding:3px 10px;">
                    🕐 {ts}
                  </span>
                  <span style="background:#0d2137; border:1px solid #1d344d; border-radius:6px;
                       color:#8fa9c2; font-size:11px; padding:3px 10px;">
                    Data: {dt}
                  </span>
                </div>
                """, unsafe_allow_html=True)

                cols = st.columns(4)
                fields = [
                    ("🌧️ Rainfall 24h", "rainfall_24h_mm", "mm"),
                    ("💧 Soil Moisture", "soil_moisture_0_9cm_pct", "%"),
                    ("🌡️ Temperature", "temperature_2m_c", "°C"),
                    ("💨 Wind Speed", "wind_speed_10m_kmh", "km/h"),
                    ("⛰️ Elevation", "elevation_m", "m"),
                    ("📐 Slope", "slope_deg", "°"),
                    ("🌱 Veg. Loss", "vegetation_loss_pct", "%"),
                    ("⚠️ Instability", "terrain_instability_pct", "%"),
                ]
                for idx, (label, key, unit) in enumerate(fields):
                    val = meas.get(key)
                    display = f"{val} {unit}" if val is not None else "N/A"
                    cols[idx % 4].metric(label, display)

                # Source log
                source_log = obs.get("source_log", [])
                if source_log:
                    st.markdown("**Source attribution:**")
                    for s in source_log:
                        col_badge = "🟢" if s["type"] == "LIVE" else "🟡"
                        st.caption(f"{col_badge} `{s['field']}` → {s['source']} ({s['type']})")

                # Caveats
                for cav in obs.get("data_caveats", []):
                    st.caption(f"⚠️ {cav}")

    st.divider()

    # ================================================================
    # SECTION 3 – OPEN-METEO FORECAST PREVIEW
    # ================================================================
    st.markdown("### 📅 7-Day Forecast Explorer")

    sel_region = st.selectbox(
        "Select monitoring hub for forecast:",
        [h["region"] for h in MONITORING_HUBS_V2],
        key="data_intel_forecast_region"
    )
    hub_sel = next(h for h in MONITORING_HUBS_V2 if h["region"] == sel_region)

    with st.spinner(f"Loading 7-day forecast for {sel_region}..."):
        try:
            fc = fetch_daily_forecast(hub_sel["lat"], hub_sel["lon"], days=7)
        except Exception as e:
            fc = {"status": "UNAVAILABLE", "error": str(e)}

    if fc.get("status") in ("LIVE", "CACHED"):
        if fc.get("rate_limit_notice"):
            st.info(f"⏱️ {fc['rate_limit_notice']}")
        daily = fc.get("daily", [])
        if daily:
            df_fc = pd.DataFrame(daily)
            df_fc = df_fc.rename(columns={
                "date": "Date",
                "temperature_max_c": "Max Temp (°C)",
                "temperature_min_c": "Min Temp (°C)",
                "precipitation_total_mm": "Total Rain (mm)",
                "precipitation_probability_max_pct": "Rain Prob (%)",
                "wind_speed_max_kmh": "Wind Max (km/h)",
            })
            show_cols = ["Date", "Max Temp (°C)", "Min Temp (°C)", "Total Rain (mm)", "Rain Prob (%)", "Wind Max (km/h)"]
            st.dataframe(df_fc[[c for c in show_cols if c in df_fc.columns]], use_container_width=True)

            # Simple bar chart of rainfall
            if "Total Rain (mm)" in df_fc.columns:
                st.bar_chart(df_fc.set_index("Date")["Total Rain (mm)"])

        st.caption(f"Source: {fc.get('source')} | Status: {fc.get('status')} | Fetched: {fc.get('fetched_at')} | License: {fc.get('license')}")
    elif fc.get("status") == "RATE_LIMITED":
        st.warning(f"⏱️ Rate-limited by Open-Meteo (HTTP 429): {fc.get('error', 'Too Many Requests')}. Please retry shortly; cached results will be served automatically once populated.")
    else:
        st.warning(f"Forecast unavailable: {fc.get('error', 'Unknown error')}")
        st.info("Status: " + fc.get("status", "UNAVAILABLE"))

    st.divider()

    # ================================================================
    # SECTION 4 – NASA POWER PRECIPITATION
    # ================================================================
    st.markdown("### 🛰️ NASA POWER Precipitation (GPM IMERG-derived)")

    nasa_region = st.selectbox(
        "Region for NASA precipitation:",
        [h["region"] for h in MONITORING_HUBS_V2],
        key="data_intel_nasa_region"
    )
    hub_nasa = next(h for h in MONITORING_HUBS_V2 if h["region"] == nasa_region)

    with st.spinner(f"Querying NASA POWER API for {nasa_region}..."):
        try:
            nasa = fetch_nasa_power_precipitation(hub_nasa["lat"], hub_nasa["lon"], days_back=10)
        except Exception as e:
            nasa = {"status": "UNAVAILABLE", "error": str(e)}

    if nasa.get("status") in ("LIVE", "PARTIAL"):
        avg = nasa.get("average_precipitation_mm_day")
        valid = nasa.get("valid_records", 0)
        st.success(f"✅ NASA POWER API connected — {valid} valid records, avg {avg} mm/day")
        st.caption(nasa.get("data_note", ""))

        daily_nasa = nasa.get("daily", [])
        if daily_nasa:
            df_nasa = pd.DataFrame(daily_nasa)
            df_nasa = df_nasa[["date", "precipitation_mm_day", "temperature_2m_c", "relative_humidity_pct"]]
            df_nasa.columns = ["Date", "Precipitation (mm/day)", "Temperature (°C)", "Humidity (%)"]
            st.dataframe(df_nasa, use_container_width=True)
            st.bar_chart(df_nasa.set_index("Date")["Precipitation (mm/day)"])

        st.caption(f"Source: {nasa.get('source')} | License: {nasa.get('license')}")
    else:
        status = nasa.get("status", "UNAVAILABLE")
        err = nasa.get("error", "Unknown")
        note = nasa.get("note", "")
        st.warning(f"NASA POWER: {status} — {err}")
        if note:
            st.info(note)
        st.markdown("""
        **About NASA POWER:**
        - Public REST API, no authentication required.
        - Delivers GPM IMERG satellite-corrected precipitation.
        - Accessible from public internet (may be blocked in sandboxed environments).
        - URL: https://power.larc.nasa.gov/api/temporal/daily/point
        """)

    st.divider()

    # ================================================================
    # SECTION 5 – HISTORICAL LANDSLIDE DATASET
    # ================================================================
    st.markdown("### 📂 Historical Landslide Dataset Validation")

    with st.spinner("Validating historical landslide CSV..."):
        try:
            report = validate_landslide_csv()
        except Exception as e:
            report = {"status": "ERROR", "error": str(e)}

    status_txt = report.get("status", "ERROR")
    if status_txt == "PASS":
        st.success(f"✅ Dataset VALID — {report.get('records_valid')} records, no issues detected.")
    elif status_txt == "WARNINGS":
        st.warning(f"⚠️ {report.get('records_with_issues')} record(s) with issues. {report.get('records_valid')} valid records.")
    else:
        st.error(f"Dataset error: {report.get('error', status_txt)}")

    if report.get("records_valid"):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Records", report.get("records_total", 0))
        c2.metric("Valid Records", report.get("records_valid", 0))
        c3.metric("NE India + J&K", report.get("ne_jk_coverage", 0))
        c4.metric("Critical Events", report.get("critical_events", 0))

        st.caption(f"**Provenance:** {report.get('provenance', '')}")
        st.caption(f"**License:** {report.get('licensing', '')}")

        if report.get("issues"):
            with st.expander(f"⚠️ {len(report['issues'])} issue(s) found — click to review"):
                for issue in report["issues"]:
                    st.markdown(f"- Row {issue.get('row')}, Event `{issue.get('event_id')}`: {', '.join(issue.get('problems', []))}")

    st.divider()

    # ================================================================
    # SECTION 6 – NRSC/BHUVAN STATUS
    # ================================================================
    st.markdown("### 🗺️ NRSC / Bhuvan Geospatial Platform")

    with st.spinner("Testing Bhuvan WMS connectivity..."):
        try:
            bhuvan = check_bhuvan_wms_connectivity()
        except Exception as e:
            bhuvan = {"status": "ERROR", "error": str(e)}

    bstatus = bhuvan.get("status", "UNREACHABLE")
    if bstatus == "REACHABLE":
        st.success(f"🟢 Bhuvan WMS reachable — HTTP {bhuvan.get('http_status')}")
    else:
        st.warning(f"🟡 Bhuvan WMS: {bstatus} — {bhuvan.get('error', bhuvan.get('note', ''))}")

    st.info(bhuvan.get("note", ""))

    st.markdown("""
    | Dataset | Access | Status | Relevance |
    |---------|--------|--------|-----------|
    | LULC 2015–16 (Land Use) | WMS (Free) | 📋 Planned | Landslide susceptibility feature |
    | GSI Geological Map | Shapefile download | 📋 Planned | Fault lines, rock type |
    | SRTM 30m DEM (Bhuvan) | Download | ✅ Alternative integrated (Open-Elevation) | Elevation/slope |
    | Sentinel-1 SAR | ESA auth required | 🔑 Pending credentials | Damage mapping |
    | NBSS Soil Database | Institutional access | 🔒 Restricted | Soil composition ML feature |
    """)

    st.divider()

    # ================================================================
    # SECTION 7 – LIVE ML PREDICTIONS
    # ================================================================
    st.markdown("### 🤖 Live ML Landslide Risk Predictions (from real environmental data)")

    if st.button("🔄 Run Live Predictions for All Hubs", key="run_live_preds"):
        with st.spinner("Running ML predictions using live environmental data..."):
            try:
                preds = run_all_hub_predictions()
            except Exception as e:
                preds = []
                st.error(f"Prediction error: {e}")

        if preds:
            risk_colors = {
                "CRITICAL": "#7f1d1d",
                "HIGH":     "#451a03",
                "MODERATE": "#1c1917",
                "LOW":      "#052e1a",
            }
            risk_text = {
                "CRITICAL": "#fca5a5",
                "HIGH":     "#fde68a",
                "MODERATE": "#d1d5db",
                "LOW":      "#86efac",
            }

            for pred in preds:
                region = pred.get("region", "?")
                if pred.get("status") == "PREDICTION_SKIPPED":
                    st.warning(f"⏭️ {region}: Skipped — {pred.get('reason')}")
                    continue

                rl = pred.get("risk_level", "LOW")
                score = pred.get("risk_score", 0)
                dt = pred.get("data_type", "?")
                bg = risk_colors.get(rl, "#0d1b2a")
                tc = risk_text.get(rl, "#f8fafc")
                provenance = pred.get("feature_provenance", {})

                live_feats = [k for k, v in provenance.items() if v == "LIVE"]
                hist_feats = [k for k, v in provenance.items() if "HISTORICAL" in str(v)]

                st.markdown(f"""
                <div style="background:{bg}; border-left:4px solid {tc}; border-radius:8px;
                     padding:12px 16px; margin-bottom:8px;">
                  <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="color:{tc}; font-weight:800; font-size:14px;">{region}</span>
                    <span style="color:{tc}; font-size:13px; font-weight:700;">
                      {rl} — {score}/100
                    </span>
                  </div>
                  <div style="color:#8fa9c2; font-size:11px; margin-top:4px;">
                    Data type: {dt} &nbsp;|&nbsp;
                    Live features: {', '.join(live_feats) if live_feats else 'None'} &nbsp;|&nbsp;
                    Historical fallback: {', '.join(hist_feats) if hist_feats else 'None'}
                  </div>
                  {"".join(f'<div style=\"color:#fde68a; font-size:11px;\">⚠️ {c}</div>' for c in pred.get('data_caveats', []))}
                </div>
                """, unsafe_allow_html=True)
    else:
        st.info("Click the button above to run live landslide risk predictions using real Open-Meteo, NASA POWER, and terrain data.")


# ============================================================
# ADMINISTRATOR GOVERNANCE & USER MANAGEMENT
# ============================================================

def admin_governance_panel():
    if st.session_state.get("role") != "Administrator":
        st.error("Access denied: Administrator role required.")
        return

    st.markdown("## 🛡️ Administrator Governance & System Configuration")
    st.caption("Manage GEOSHIELD users, enforce role-based access control, and inspect security & system status.")

    token = st.session_state.get("auth_token")
    users = api_client.get_users(token=token)
    incidents = st.session_state.get("incidents", [])
    resources = st.session_state.get("resources", [])

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Registered Users", len(users))
    c2.metric("Active Users", sum(1 for u in users if u.get("is_active")))
    c3.metric("Tracked Incidents", len(incidents))
    c4.metric("Emergency Resources", len(resources))

    tab_users, tab_create, tab_config = st.tabs([
        "👥 User Management",
        "➕ Provision Account",
        "⚙️ Security & System Configuration",
    ])

    with tab_users:
        if not users:
            st.info("No users returned (verify Administrator session).")
        else:
            pending_users = [u for u in users if u.get("approval_status") == "PENDING_APPROVAL"]
            if pending_users:
                st.warning(f"⏳ **{len(pending_users)} Privileged Account Request(s) Pending Approval**")
                for pu in pending_users:
                    pc1, pc2, pc3 = st.columns([3, 1, 1])
                    pc1.markdown(
                        f"**{pu.get('username')}** ({pu.get('role')}) — Org: `{pu.get('organization') or 'N/A'}` | Duty ID: `{pu.get('duty_id') or 'N/A'}`"
                    )
                    if pc2.button("✓ Approve", key=f"approve_u_{pu['id']}", type="primary"):
                        res = api_client.toggle_user_status(pu["id"], True, token=token, approval_status="APPROVED")
                        if res.get("success"):
                            st.success(f"Approved '{pu['username']}'.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Failed to approve."))
                    if pc3.button("✕ Reject", key=f"reject_u_{pu['id']}"):
                        res = api_client.toggle_user_status(pu["id"], False, token=token, approval_status="REJECTED")
                        if res.get("success"):
                            st.warning(f"Rejected '{pu['username']}'.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Failed to reject."))
                st.divider()

            df_u = pd.DataFrame([
                {
                    "ID": u.get("id"),
                    "Username": u.get("username"),
                    "Role": u.get("role"),
                    "Full Name": u.get("full_name"),
                    "Organization": u.get("organization"),
                    "Duty ID": u.get("duty_id", ""),
                    "Approval": u.get("approval_status", "APPROVED"),
                    "Active": u.get("is_active"),
                    "Must Change Password": u.get("must_change_password", False),
                }
                for u in users
            ])
            st.dataframe(df_u, use_container_width=True, hide_index=True)

            st.markdown("#### Account Activation Controls")
            selectable = [u for u in users if u.get("username") != st.session_state.get("username")]
            if selectable:
                target_u = st.selectbox(
                    "Select User Account",
                    selectable,
                    format_func=lambda x: f"{x['username']} ({x['role']}) — {'Active' if x['is_active'] else 'Inactive'}",
                    key="admin_toggle_user_select"
                )
                col_a1, col_a2 = st.columns(2)
                with col_a1:
                    if st.button("Activate Account", disabled=bool(target_u.get("is_active")), key="btn_activate_user"):
                        res = api_client.toggle_user_status(target_u["id"], True, token=token)
                        if res.get("success"):
                            st.success(f"Activated '{target_u['username']}'.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Failed to activate user."))
                with col_a2:
                    if st.button("Deactivate Account", disabled=not bool(target_u.get("is_active")), key="btn_deactivate_user"):
                        res = api_client.toggle_user_status(target_u["id"], False, token=token)
                        if res.get("success"):
                            st.warning(f"Deactivated '{target_u['username']}'.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Failed to deactivate user."))

    with tab_create:
        st.markdown("#### Provision New GEOSHIELD Account")
        st.caption("Administrator and Emergency Responder accounts require >= 12 characters with upper, lower, digit, and special character.")
        with st.form("admin_provision_user_form"):
            nu = st.text_input("Username", placeholder="Min 3 characters")
            nr = st.selectbox("Role", ["Emergency Responder", "Administrator", "Citizen"])
            npwd = st.text_input("Initial Password", type="password", placeholder="Strong password required")
            nname = st.text_input("Full Name")
            nemail = st.text_input("Official Email")
            norg = st.text_input("Organization", value="GEOSHIELD Operations")
            sub = st.form_submit_button("Create Account", type="primary")
            if sub:
                err = _validate_client_password(npwd, nr)
                if len(nu.strip()) < 3:
                    st.error("Username must be at least 3 characters.")
                elif err:
                    st.error(err)
                else:
                    res = api_client.create_user(
                        username=nu.strip(),
                        password=npwd,
                        role=nr,
                        full_name=nname.strip(),
                        email=nemail.strip(),
                        organization=norg.strip(),
                        token=token,
                    )
                    if res.get("success"):
                        st.success(f"✓ Created '{nu.strip().lower()}' ({nr}).")
                        st.rerun()
                    else:
                        st.error(res.get("error", "Failed to create account."))

    with tab_config:
        health = api_client.check_health()
        st.json({
            "application": "GEOSHIELD 2.0",
            "app_env": os.getenv("APP_ENV", "development"),
            "backend_mode": health.get("mode"),
            "backend_online": health.get("online"),
            "password_policy": {
                "privileged_min_length": 12,
                "privileged_complexity": "uppercase + lowercase + digit + special",
                "citizen_min_length": 8,
                "hashing": "PBKDF2-HMAC-SHA256 (100,000 iterations)",
                "rate_limit": "5 failed attempts -> 10 min lockout",
            },
            "rbac_roles": ["Administrator", "Emergency Responder", "Citizen"],
        })


# ============================================================
# MAIN APPLICATION ROUTER
# ============================================================

if st.session_state.get("logged_in"):
    _tok = st.session_state.get("auth_token")
    api_client.set_token(_tok)
    _sess = api_client.validate_session(_tok)
    if not _sess.get("valid"):
        st.session_state.logged_in = False
        st.session_state.username = None
        st.session_state.role = None
        st.session_state.user_data = None
        st.session_state.auth_token = None
        st.session_state.session_notice = _sess.get("error", "Session expired. Please sign in again.")
    else:
        st.session_state.user_data = _sess.get("user", st.session_state.get("user_data"))
        st.session_state.role = st.session_state.user_data.get("role", st.session_state.get("role"))

if not st.session_state.get("logged_in"):
    login_page()
elif (st.session_state.get("user_data") or {}).get("must_change_password"):
    mandatory_password_change_page()
else:
    selected_page = sidebar_navigation()

    if selected_page in CITIZEN_PAGES:
        render_citizen_page(selected_page)
    elif selected_page == "Admin Governance & Users":
        admin_governance_panel()
    elif selected_page == "Command Center":
        command_center()
    elif selected_page == "Multi-Disaster & Warnings":
        multi_disaster_intelligence()
    elif selected_page == "Landslide Risk Monitoring":
        landslide_risk_monitoring()
    elif selected_page == "NER Risk Map":
        ner_landslide_risk_map()
    elif selected_page == "AI Incident Analyzer":
        ai_incident_analyzer()
    elif selected_page == "Incident Verification":
        incident_verification()
    elif selected_page == "Resource Allocation":
        resource_allocation()
    elif selected_page == "Citizen Reports":
        citizen_reports()
    elif selected_page == "Analytics":
        analytics()
    elif selected_page == "Data Intelligence":
        data_intelligence_dashboard()

