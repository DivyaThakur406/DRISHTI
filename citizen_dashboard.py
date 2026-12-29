"""GEOSHIELD Citizen Disaster Assistance & Emergency Coordination Dashboard."""
from typing import Any, Dict, List, Optional
import pandas as pd
import plotly.express as px
import streamlit as st

from api_client import api_client

CITIZEN_PAGES = [
    "🏠 Citizen Home",
    "🚨 Emergency SOS",
    "📝 Report Emergency",
    "🗺️ Live Disaster Map",
    "📋 My Incident Reports",
    "🏥 Nearby Emergency Services",
    "🔔 Disaster Alerts",
    "📦 Resource Requests",
    "🛡️ Safety & Awareness",
    "👤 Citizen Profile",
]

LOCATION_PRESETS: Dict[str, tuple[float, float]] = {
    "Srinagar, J&K": (34.0837, 74.7973),
    "Guwahati, Assam": (26.1445, 91.7362),
    "Shillong, Meghalaya": (25.5788, 91.8933),
    "Gangtok, Sikkim": (27.3389, 88.6065),
    "Itanagar, Arunachal Pradesh": (27.0844, 93.6053),
    "Aizawl, Mizoram": (23.7271, 92.7176),
    "Imphal, Manipur": (24.8170, 93.9368),
    "Kohima, Nagaland": (25.6751, 94.1086),
    "Agartala, Tripura": (23.8315, 91.2868),
    "Shimla, Himachal Pradesh": (31.1048, 77.1734),
    "Dehradun, Uttarakhand": (30.3165, 78.0322),
    "New Delhi": (28.6139, 77.2090),
    "Mumbai, Maharashtra": (19.0760, 72.8777),
}

TRACKING_STAGES = [
    "Submitted",
    "Pending Verification",
    "Verified",
    "Assigned",
    "In Progress",
    "Resolved",
]


def _severity_badge(sev: str) -> str:
    s = (sev or "MODERATE").upper()
    colors = {
        "CRITICAL": ("#450a0a", "#ef4444", "#fecaca"),
        "HIGH": ("#431407", "#f97316", "#fed7aa"),
        "MODERATE": ("#422006", "#eab308", "#fef08a"),
        "LOW": ("#052e16", "#22c55e", "#bbf7d0"),
    }
    bg, border, fg = colors.get(s, ("#1e293b", "#475569", "#e2e8f0"))
    return (
        f'<span style="background:{bg};border:1px solid {border};color:{fg};'
        f'padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;">{s}</span>'
    )


def _get_citizen_coords(profile: Dict[str, Any]) -> tuple[str, float, float]:
    loc = profile.get("saved_location") or "Guwahati, Assam"
    lat = float(profile.get("saved_latitude") or 0.0)
    lon = float(profile.get("saved_longitude") or 0.0)
    if lat == 0.0 and lon == 0.0:
        lat, lon = LOCATION_PRESETS.get(loc, (26.1445, 91.7362))
    return loc, lat, lon


def _load_profile_cached() -> Dict[str, Any]:
    if "citizen_profile" not in st.session_state or not st.session_state.citizen_profile:
        st.session_state.citizen_profile = api_client.get_citizen_profile()
    return st.session_state.citizen_profile or {}


def _navigate_to(page_name: str) -> None:
    st.session_state["citizen_nav_target"] = page_name
    st.rerun()


# ============================================================
# 1. CITIZEN HOME DASHBOARD
# ============================================================
def render_citizen_home() -> None:
    profile = _load_profile_cached()
    display_name = profile.get("full_name") or st.session_state.get("full_name") or st.session_state.get("username", "Citizen")
    saved_loc, lat, lon = _get_citizen_coords(profile)

    with st.spinner("Loading live GEOSHIELD situational data..."):
        alerts = api_client.get_citizen_alerts()
        all_incidents = api_client.get_incidents()
        my_incidents = api_client.get_my_incidents()
        services = api_client.get_nearby_services(lat=lat, lon=lon)

    verified_incidents = [
        i for i in all_incidents
        if (i.get("verification_status") or "").upper() == "VERIFIED"
        or (i.get("status") or "").upper() in ("VERIFIED", "RESOURCE_ASSIGNED", "DISPATCHED", "RESPONSE_IN_PROGRESS")
    ]
    unread_alerts = [a for a in alerts if not a.get("is_read")]
    critical_alerts = [a for a in alerts if (a.get("risk_level") or "").upper() in ("CRITICAL", "HIGH")]

    st.markdown(
        f"""
        <div class="hero">
            <h1>🛡️ Welcome, {display_name}</h1>
            <p>GEOSHIELD Citizen Disaster Assistance &amp; Early Warning Portal &bull; Saved Region: <b>{saved_loc}</b></p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if critical_alerts:
        top = critical_alerts[0]
        st.error(
            f"🚨 **ACTIVE {top.get('risk_level')} ALERT ({top.get('location')}):** {top.get('title')} — {top.get('message')}"
        )

    # Plain-language regional ML risk summary for Citizen's saved hub
    hub_region = saved_loc.split(",")[-1].strip() if "," in saved_loc else saved_loc
    if hub_region in ("J&K", "Jammu & Kashmir"):
        hub_region = "Jammu & Kashmir"
    risk_summary = api_client.get_hub_risk_summary(hub_region)
    if risk_summary and risk_summary.get("status") == "PREDICTED":
        rl = risk_summary.get("risk_level", "MODERATE")
        rscore = risk_summary.get("risk_score", 0)
        st.info(
            f"🤖 **Local Landslide Risk Estimate ({hub_region}):** `{rl}` ({rscore}/100) — "
            f"{risk_summary.get('explanation', 'Monitor local weather advisories.')}"
        )

    # Top KPI summary
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Active Alerts", len(alerts), f"{len(unread_alerts)} unread")
    c2.metric("Verified Incidents", len(verified_incidents), "Confirmed only")
    c3.metric("My Reports", len(my_incidents), "Tracked live")
    c4.metric("Nearby Services", len(services), saved_loc.split(",")[0])

    st.markdown("### ⚡ Quick Emergency Actions")
    qa1, qa2, qa3, qa4 = st.columns(4)
    if qa1.button("🚨 Emergency SOS", type="primary", use_container_width=True):
        _navigate_to("🚨 Emergency SOS")
    if qa2.button("📝 Report Incident", use_container_width=True):
        _navigate_to("📝 Report Emergency")
    if qa3.button("📦 Request Supplies", use_container_width=True):
        _navigate_to("📦 Resource Requests")
    if qa4.button("🏥 Find Help Nearby", use_container_width=True):
        _navigate_to("🏥 Nearby Emergency Services")

    st.divider()
    left, right = st.columns([1.2, 1.0])

    with left:
        st.markdown("#### ✅ Nearby Verified Incidents")
        if not verified_incidents:
            st.info("No verified active incidents reported right now. Always stay alert to official warnings.")
        else:
            for inc in verified_incidents[:4]:
                st.markdown(
                    f"""
                    <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:12px;margin-bottom:8px;">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <b>{inc.get('disaster_type')} &bull; {inc.get('location')}</b>
                            {_severity_badge(inc.get('severity', 'MODERATE'))}
                        </div>
                        <div style="color:#94a3b8;font-size:13px;margin-top:4px;">{inc.get('title')}</div>
                        <div style="color:#64748b;font-size:12px;margin-top:4px;">Status: {inc.get('status')} &bull; Code: {inc.get('incident_code')}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        st.markdown("#### 📋 My Recent Reports")
        if not my_incidents:
            st.caption("You haven't submitted any incident reports yet.")
        else:
            for my in my_incidents[:3]:
                st.markdown(
                    f"- **{my.get('incident_code')}** ({my.get('disaster_type')} in {my.get('location')}) — Stage: **`{my.get('citizen_stage')}`**"
                )

    with right:
        st.markdown("#### 🏥 Closest Emergency Services")
        for svc in services[:4]:
            dist = f"{svc['distance_km']} km" if svc.get("distance_km") is not None else "Regional"
            st.markdown(
                f"""
                <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:10px;margin-bottom:8px;">
                    <b>{svc.get('name')}</b><br/>
                    <span style="color:#38bdf8;font-size:12px;">{svc.get('category')} &bull; {dist}</span><br/>
                    <span style="color:#cbd5e1;font-size:12px;">📞 {svc.get('phone')} &bull; {svc.get('hours')}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown("#### 🛡️ Local Safety Reminder")
        st.info(
            "Keep an emergency go-bag ready (water, flashlight, first-aid, medicines, ID copies). "
            "Dial **112** (National Emergency) or **108** (Ambulance) for immediate life-threatening emergencies."
        )


# ============================================================
# 2. EMERGENCY SOS
# ============================================================
def render_citizen_sos() -> None:
    profile = _load_profile_cached()
    saved_loc, lat, lon = _get_citizen_coords(profile)

    st.markdown(
        """
        <div class="hero" style="border-left:4px solid #ef4444;">
            <h1>🚨 Emergency SOS &amp; Rescue Assistance</h1>
            <p>Request immediate rescue dispatch from GEOSHIELD Emergency Command or call national emergency helplines directly.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("### 📞 Direct Emergency Helplines (Instant Call)")
    h1, h2, h3, h4 = st.columns(4)
    h1.markdown("[**📞 Call 112 — National Emergency**](tel:112)")
    h2.markdown("[**🚑 Call 108 — Ambulance**](tel:108)")
    h3.markdown("[**🚒 Call 101 — Fire Brigade**](tel:101)")
    h4.markdown("[**🛟 Call 1078 — Disaster Helpline**](tel:1078)")

    st.warning(
        "If someone is in immediate danger, **call 112 / 108 first**, then submit the SOS below so GEOSHIELD responders receive your location and details."
    )

    with st.form("citizen_sos_form"):
        col1, col2 = st.columns(2)
        category = col1.selectbox(
            "Emergency Category",
            [
                "Medical Emergency",
                "Flood / Drowning Rescue",
                "Fire Rescue",
                "Trapped / Building Collapse",
                "Landslide Rescue",
                "Road Accident",
                "Other Critical Emergency",
            ],
        )
        contact_phone = col2.text_input(
            "Your Contact Phone",
            value=profile.get("phone", ""),
            placeholder="e.g. +91-9876543210",
        )

        use_saved = st.checkbox(
            f"Share my saved location ({saved_loc}: {lat:.4f}, {lon:.4f})",
            value=bool(profile.get("share_location_on_sos", True)),
        )
        loc_input = st.text_input("Current Location / Landmark", value=saved_loc if use_saved else "")
        c_lat, c_lon = st.columns(2)
        sos_lat = c_lat.number_input("Latitude", value=float(lat if use_saved else 0.0), format="%.5f")
        sos_lon = c_lon.number_input("Longitude", value=float(lon if use_saved else 0.0), format="%.5f")
        desc = st.text_area(
            "Describe Situation & People Needing Rescue",
            placeholder="Example: 3 family members stranded on roof due to rising floodwater near river bridge.",
        )

        if profile.get("emergency_contact_name"):
            st.caption(
                f"Emergency Contact on file: {profile['emergency_contact_name']} ({profile.get('emergency_contact_phone', '')})"
            )

        submitted = st.form_submit_button("🆘 SEND SOS TO RESPONDER QUEUE", type="primary", use_container_width=True)

    if submitted:
        if not loc_input.strip():
            st.error("Please provide your current location or landmark so responders can locate you.")
        else:
            with st.spinner("Transmitting SOS to GEOSHIELD Emergency Command..."):
                res = api_client.create_sos_request(
                    {
                        "category": category,
                        "description": desc.strip(),
                        "location": loc_input.strip(),
                        "latitude": float(sos_lat),
                        "longitude": float(sos_lon),
                        "contact_phone": contact_phone.strip(),
                    }
                )
            if res.get("success") is False:
                st.error(f"SOS submission failed: {res.get('error')}. Please call 112 immediately.")
            else:
                st.success(
                    f"SOS logged in GEOSHIELD Command Queue (**{res.get('sos_code')}**, status: **{res.get('status')}**). "
                    "Responders have been notified in the Incident Queue; monitor status below or call 112 for voice dispatch."
                )

    st.markdown("### 📡 My SOS Requests Status")
    sos_list = api_client.get_sos_requests()
    if not sos_list:
        st.caption("No SOS requests submitted from your account.")
    else:
        for s in sos_list:
            st.markdown(
                f"**{s.get('sos_code')}** — {s.get('category')} at **{s.get('location')}** | Status: **`{s.get('status')}`** | {s.get('responder_notes', '')}"
            )


# ============================================================
# 3. EMERGENCY REPORTING
# ============================================================
def render_citizen_report() -> None:
    profile = _load_profile_cached()
    saved_loc, saved_lat, saved_lon = _get_citizen_coords(profile)

    st.markdown(
        """
        <div class="hero">
            <h1>📝 Report an Emergency Incident</h1>
            <p>Submit verified field observations to GEOSHIELD. Reports are stored in PostgreSQL and routed to authorized responders.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    loc_mode = st.radio(
        "Location Method",
        [
            "Select Regional Hub / Preset",
            "Capture Browser / Device GPS",
            "Enter Custom Location & GPS Coordinates",
        ],
        horizontal=True,
    )

    if loc_mode == "Capture Browser / Device GPS":
        import streamlit.components.v1 as components
        components.html(
            """
            <div style="background:#0f172a;border:1px solid #1e3a5f;border-radius:8px;padding:10px;color:#e2e8f0;font-family:sans-serif;font-size:13px;">
              <button onclick="getLoc()" style="background:#0284c7;color:#fff;border:none;padding:6px 12px;border-radius:6px;cursor:pointer;font-weight:600;">
                📍 Capture Live Device GPS
              </button>
              <span id="gps_out" style="margin-left:10px;color:#7dd3fc;">Click to read browser GPS (HTTPS/permission required).</span>
              <script>
              function getLoc(){
                const out = document.getElementById('gps_out');
                if(!navigator.geolocation){ out.innerText='Geolocation not supported by browser.'; return; }
                out.innerText='Requesting GPS fix...';
                navigator.geolocation.getCurrentPosition(
                  p => { out.innerText = 'Lat: ' + p.coords.latitude.toFixed(5) + ', Lon: ' + p.coords.longitude.toFixed(5) + ' (Accuracy: ±' + Math.round(p.coords.accuracy) + ' m)'; },
                  e => { out.innerText = 'GPS blocked/unavailable (' + e.message + '). Use manual coordinates below.'; },
                  {enableHighAccuracy:true, timeout:8000}
                );
              }
              </script>
            </div>
            """,
            height=64,
        )

    with st.form("citizen_report_form"):
        c1, c2 = st.columns(2)
        disaster_type = c1.selectbox(
            "Incident Category",
            [
                "Flood",
                "Earthquake",
                "Fire",
                "Landslide",
                "Cyclone",
                "Road Accident",
                "Building Collapse",
                "Other",
            ],
        )
        severity = c2.selectbox("Estimated Severity", ["LOW", "MODERATE", "HIGH", "CRITICAL"], index=1)

        title = st.text_input("Short Incident Title", placeholder="Example: Flash flood blocking main highway")

        accuracy_m = None
        if loc_mode == "Select Regional Hub / Preset":
            preset = st.selectbox("Select Location", list(LOCATION_PRESETS.keys()))
            location_str = preset
            lat, lon = LOCATION_PRESETS[preset]
            location_source = "hub"
        elif loc_mode == "Capture Browser / Device GPS":
            location_str = st.text_input("Location / Landmark", value=saved_loc)
            g1, g2, g3 = st.columns(3)
            lat = g1.number_input("GPS Latitude", value=float(saved_lat), format="%.5f")
            lon = g2.number_input("GPS Longitude", value=float(saved_lon), format="%.5f")
            accuracy_m = g3.number_input("GPS Accuracy (m)", min_value=1.0, max_value=50000.0, value=25.0)
            location_source = "gps"
        else:
            location_str = st.text_input("Location / Address / Landmark", value=saved_loc)
            g1, g2 = st.columns(2)
            lat = g1.number_input("GPS Latitude", value=float(saved_lat), format="%.5f")
            lon = g2.number_input("GPS Longitude", value=float(saved_lon), format="%.5f")
            location_source = "manual"

        description = st.text_area(
            "Detailed Description",
            height=130,
            placeholder="Describe what happened, blocked roads, trapped people, or immediate hazards...",
        )
        c3, c4 = st.columns(2)
        affected_people = c3.number_input("Estimated People Affected", min_value=1, max_value=100000, value=10)
        contact = c4.text_input("Reporter Contact (optional)", value=profile.get("phone", ""))

        photo = st.file_uploader("Upload Photo Evidence (optional, JPG/PNG/WEBP, max 5MB)", type=["jpg", "jpeg", "png", "webp"])
        submit_btn = st.form_submit_button("🚨 SUBMIT EMERGENCY REPORT", type="primary", use_container_width=True)

    if submit_btn:
        if not location_str.strip() or not description.strip():
            st.error("Please provide both the incident location and a description.")
            return

        photo_path = None
        if photo is not None:
            with st.spinner("Validating and uploading photo evidence..."):
                up = api_client.upload_citizen_evidence(photo.name, photo.getvalue(), photo.type or "image/jpeg")
            if not up.get("success"):
                st.error(f"Photo upload rejected: {up.get('error')}")
                return
            photo_path = up.get("photo_path")
            meta = up.get("metadata") or {}
            if meta.get("spoofing_flag") == "NO_EXIF_REVIEW_REQUIRED":
                st.info("ℹ️ Photo uploaded without camera EXIF metadata — flagged for responder review (never auto-verified).")

        with st.spinner("Submitting incident report to GEOSHIELD..."):
            res = api_client.submit_citizen_incident(
                {
                    "title": title.strip() or f"{disaster_type} Emergency at {location_str.strip()}",
                    "description": description.strip(),
                    "disaster_type": disaster_type,
                    "location": location_str.strip(),
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "location_source": location_source,
                    "location_accuracy_m": float(accuracy_m) if accuracy_m is not None else None,
                    "severity": severity,
                    "affected_people": int(affected_people),
                    "reporter_contact": contact.strip(),
                    "photo_path": photo_path,
                }
            )
        if res.get("success") is False:
            st.error(f"Could not submit report: {res.get('error')}")
        else:
            st.success(
                f"Report submitted! Tracking Code: **{res.get('incident_code')}** (Status: `{res.get('status')}`). "
                "Track live progress in **My Incident Reports**."
            )
            st.session_state.pop("incidents", None)


# ============================================================
# 4. LIVE DISASTER MAP
# ============================================================
def render_citizen_map() -> None:
    st.markdown(
        """
        <div class="hero">
            <h1>🗺️ Live Disaster &amp; Safe-Zone Map</h1>
            <p>View verified active emergencies alongside nearby shelters, hospitals, and relief centers.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.spinner("Loading verified incidents and emergency facilities..."):
        all_incidents = api_client.get_incidents()
        services = api_client.get_nearby_services()

    verified = [
        i for i in all_incidents
        if (i.get("verification_status") or "").upper() == "VERIFIED"
        or (i.get("status") or "").upper() in ("VERIFIED", "RESOURCE_ASSIGNED", "DISPATCHED", "RESPONSE_IN_PROGRESS")
    ]

    f1, f2, f3 = st.columns(3)
    search_q = f1.text_input("Search Location / Keyword", placeholder="e.g. Sikkim, Guwahati, Flood")
    cat_filter = f2.selectbox("Category Filter", ["All", "Flood", "Fire", "Landslide", "Earthquake", "Cyclone", "Services Only"])
    sev_filter = f3.selectbox("Severity Filter", ["All", "CRITICAL", "HIGH", "MODERATE", "LOW"])

    points: List[Dict[str, Any]] = []
    if cat_filter != "Services Only":
        for inc in verified:
            lat, lon = float(inc.get("latitude") or 0.0), float(inc.get("longitude") or 0.0)
            if lat == 0.0 and lon == 0.0:
                continue
            if cat_filter != "All" and cat_filter.lower() not in (inc.get("disaster_type") or "").lower():
                continue
            if sev_filter != "All" and (inc.get("severity") or "").upper() != sev_filter:
                continue
            if search_q and search_q.lower() not in f"{inc.get('location')} {inc.get('title')} {inc.get('disaster_type')}".lower():
                continue
            points.append(
                {
                    "Name": f"[{inc.get('incident_code')}] {inc.get('title')}",
                    "Kind": f"Verified {inc.get('disaster_type')}",
                    "Severity": inc.get("severity", "MODERATE"),
                    "Location": inc.get("location", ""),
                    "lat": lat,
                    "lon": lon,
                    "Group": "Verified Incident",
                }
            )

    for svc in services:
        lat, lon = float(svc.get("latitude") or 0.0), float(svc.get("longitude") or 0.0)
        if lat == 0.0 and lon == 0.0:
            continue
        if search_q and search_q.lower() not in f"{svc.get('location')} {svc.get('name')} {svc.get('category')}".lower():
            continue
        points.append(
            {
                "Name": svc.get("name"),
                "Kind": svc.get("category"),
                "Severity": "SAFE FACILITY",
                "Location": svc.get("location"),
                "lat": lat,
                "lon": lon,
                "Group": "Emergency Service / Shelter",
            }
        )

    if not points:
        st.info("No verified incidents or services match your current map filters.")
    else:
        df = pd.DataFrame(points)
        fig = px.scatter_mapbox(
            df,
            lat="lat",
            lon="lon",
            color="Group",
            hover_name="Name",
            hover_data={"Kind": True, "Severity": True, "Location": True, "lat": False, "lon": False},
            zoom=4,
            height=480,
            color_discrete_map={
                "Verified Incident": "#ef4444",
                "Emergency Service / Shelter": "#22c55e",
            },
        )
        fig.update_layout(mapbox_style="carto-darkmatter", margin={"r": 0, "t": 0, "l": 0, "b": 0})
        st.plotly_chart(fig, use_container_width=True)

    st.caption("Only verified incidents are displayed as confirmed emergencies. Unverified citizen submissions remain hidden from public map alerts until reviewed.")


# ============================================================
# 5. MY INCIDENT REPORTS
# ============================================================
def render_my_reports() -> None:
    st.markdown(
        """
        <div class="hero">
            <h1>📋 My Incident Reports</h1>
            <p>Track only your own submitted emergency reports, verification progress, and responder updates.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.spinner("Loading your submitted reports..."):
        reports = api_client.get_my_incidents()

    if not reports:
        st.info("You have not submitted any incident reports yet. Use **Report Emergency** if you see a hazard.")
        return

    for rep in reports:
        stage = rep.get("citizen_stage", "Submitted")
        with st.expander(
            f"{rep.get('incident_code')} | {rep.get('disaster_type')} — {rep.get('location')} | Stage: {stage}",
            expanded=True,
        ):
            st.markdown(f"**Title:** {rep.get('title')} &nbsp; {_severity_badge(rep.get('severity'))}", unsafe_allow_html=True)
            st.write(rep.get("description"))
            st.caption(f"Submitted: {str(rep.get('created_at', ''))[:19].replace('T', ' ')} UTC")

            if stage in ("Rejected", "Additional Information Required"):
                st.warning(f"Status Notice: **{stage}** — {rep.get('latest_update')}")
            else:
                idx = TRACKING_STAGES.index(stage) if stage in TRACKING_STAGES else 0
                st.progress((idx + 1) / len(TRACKING_STAGES), text=f"Progress: {stage} ({idx + 1}/{len(TRACKING_STAGES)})")

            st.info(f"**Latest Update:** {rep.get('latest_update')}")
            logs = rep.get("audit_logs", [])
            if logs:
                st.markdown("**Status History:**")
                for log in logs:
                    ts = str(log.get("timestamp", ""))[:16].replace("T", " ")
                    st.caption(f"• `{ts}` — **{log.get('action')}**: {log.get('notes')}")

            with st.form(f"followup_form_{rep.get('id')}"):
                fu_note = st.text_input("Add Follow-up Update / Field Note", key=f"fu_note_{rep.get('id')}")
                fu_photo = st.file_uploader("Attach Follow-up Photo (optional)", type=["jpg", "jpeg", "png", "webp"], key=f"fu_photo_{rep.get('id')}")
                if st.form_submit_button("Submit Follow-up"):
                    if not fu_note.strip():
                        st.error("Please enter a follow-up note.")
                    else:
                        fu_path = None
                        if fu_photo is not None:
                            up = api_client.upload_citizen_evidence(fu_photo.name, fu_photo.getvalue(), fu_photo.type or "image/jpeg")
                            if not up.get("success"):
                                st.error(up.get("error", "Photo rejected."))
                                st.stop()
                            fu_path = up.get("photo_path")
                        fu_res = api_client.add_citizen_incident_followup(rep["id"], fu_note.strip(), photo_path=fu_path)
                        if fu_res.get("success"):
                            st.success("Follow-up recorded!")
                            st.rerun()
                        else:
                            st.error(fu_res.get("error", "Failed to add follow-up."))


# ============================================================
# 6. NEARBY EMERGENCY SERVICES
# ============================================================
def render_nearby_services() -> None:
    profile = _load_profile_cached()
    saved_loc, lat, lon = _get_citizen_coords(profile)

    st.markdown(
        """
        <div class="hero">
            <h1>🏥 Nearby Emergency Services Directory</h1>
            <p>Verified hospitals, ambulances, fire &amp; police stations, shelters, and food/water relief centers.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns(2)
    ref_loc = c1.selectbox("Reference Location", list(LOCATION_PRESETS.keys()), index=list(LOCATION_PRESETS.keys()).index(saved_loc) if saved_loc in LOCATION_PRESETS else 0)
    cat = c2.selectbox(
        "Service Category",
        [
            "All",
            "Hospital",
            "Ambulance",
            "Fire",
            "Police",
            "Shelter",
            "Rescue",
            "Food",
            "Water",
        ],
    )
    rlat, rlon = LOCATION_PRESETS[ref_loc]
    services = api_client.get_nearby_services(lat=rlat, lon=rlon, category=None if cat == "All" else cat)

    if not services:
        st.info("No emergency services matched this category.")
        return

    for svc in services:
        dist = f"{svc['distance_km']} km away" if svc.get("distance_km") is not None else "Regional Coverage"
        maps_url = f"https://www.google.com/maps/dir/?api=1&destination={svc['latitude']},{svc['longitude']}"
        st.markdown(
            f"""
            <div style="background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:14px;margin-bottom:10px;">
                <div style="display:flex;justify-content:space-between;">
                    <b>{svc['name']}</b>
                    <span style="color:#38bdf8;font-weight:700;">{dist}</span>
                </div>
                <div style="color:#94a3b8;font-size:13px;margin-top:4px;">
                    <b>Category:</b> {svc['category']} &bull; <b>Address:</b> {svc['address']}<br/>
                    <b>Contact:</b> {svc['phone']} &bull; <b>Availability:</b> {svc['hours']}<br/>
                    <b>Source:</b> {svc['source']}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        b1, b2 = st.columns([1, 3])
        b1.link_button("📍 Directions", maps_url)
        b2.markdown(f"[📞 Call {svc['phone']}](tel:{str(svc['phone']).split('/')[0].strip()})")


# ============================================================
# 7. DISASTER ALERTS & NOTIFICATIONS
# ============================================================
def render_citizen_alerts() -> None:
    st.markdown(
        """
        <div class="hero">
            <h1>🔔 Disaster Alerts &amp; Notifications</h1>
            <p>Stay informed with official disaster warnings, evacuation notices, and incident updates.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    alerts = api_client.get_citizen_alerts()
    unread = [a for a in alerts if not a.get("is_read")]
    st.caption(f"Total active alerts: **{len(alerts)}** | Unread: **{len(unread)}**")

    filter_opt = st.radio("Show Alerts", ["All", "Unread Only", "Critical & High"], horizontal=True)
    shown = alerts
    if filter_opt == "Unread Only":
        shown = unread
    elif filter_opt == "Critical & High":
        shown = [a for a in alerts if (a.get("risk_level") or "").upper() in ("CRITICAL", "HIGH")]

    if not shown:
        st.success("You are all caught up — no matching alerts.")
        return

    for a in shown:
        is_read = bool(a.get("is_read"))
        badge = "READ" if is_read else "NEW"
        with st.container(border=True):
            c1, c2 = st.columns([4, 1])
            c1.markdown(
                f"**[{badge}] {a.get('title')}** &nbsp; {_severity_badge(a.get('risk_level'))}",
                unsafe_allow_html=True,
            )
            c1.write(a.get("message"))
            c1.caption(
                f"Code: {a.get('alert_code')} | Type: {a.get('disaster_type')} | Region: {a.get('location')} | Channels: {a.get('channels')}"
            )
            btn_label = "Mark Unread" if is_read else "✓ Mark Read"
            if c2.button(btn_label, key=f"alert_read_{a['id']}", use_container_width=True):
                api_client.set_alert_read_state(a["id"], is_read=not is_read)
                st.rerun()


# ============================================================
# 8. EMERGENCY RESOURCE REQUESTS
# ============================================================
def render_resource_requests() -> None:
    profile = _load_profile_cached()
    saved_loc, lat, lon = _get_citizen_coords(profile)

    st.markdown(
        """
        <div class="hero">
            <h1>📦 Emergency Resource &amp; Relief Requests</h1>
            <p>Request food, drinking water, medicines, medical aid, rescue, or temporary shelter directly from relief coordinators.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("citizen_resource_req_form"):
        c1, c2, c3 = st.columns(3)
        category = c1.selectbox(
            "Essential Resource Needed",
            ["Food", "Drinking Water", "Medicines", "Medical Assistance", "Rescue Assistance", "Temporary Shelter", "Other"],
        )
        qty = c2.number_input("People / Units Needed", min_value=1, max_value=5000, value=4)
        urgency = c3.selectbox("Urgency Level", ["MODERATE", "HIGH", "CRITICAL"], index=1)

        loc = st.text_input("Delivery / Shelter Location", value=saved_loc)
        phone = st.text_input("Contact Phone", value=profile.get("phone", ""))
        details = st.text_area("Additional Details (medical needs, infants, elderly, access notes)")
        submit = st.form_submit_button("📦 SUBMIT RESOURCE REQUEST", type="primary", use_container_width=True)

    if submit:
        if not loc.strip():
            st.error("Please enter a delivery or shelter location.")
        else:
            res = api_client.create_resource_request(
                {
                    "category": category,
                    "quantity_or_people": int(qty),
                    "urgency": urgency,
                    "location": loc.strip(),
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "contact_phone": phone.strip(),
                    "details": details.strip(),
                }
            )
            if res.get("success") is False:
                st.error(f"Request failed: {res.get('error')}")
            else:
                st.success(f"Resource request **{res.get('request_code')}** submitted (Status: `{res.get('status')}`).")

    st.markdown("### 📊 My Resource Request Status")
    reqs = api_client.get_resource_requests()
    if not reqs:
        st.caption("No resource requests submitted yet.")
    else:
        for r in reqs:
            st.markdown(
                f"- **{r.get('request_code')}** — {r.get('category')} (Qty/People: {r.get('quantity_or_people')}, {r.get('urgency')}) "
                f"at {r.get('location')} | Status: **`{r.get('status')}`** — _{r.get('admin_notes', '')}_"
            )


# ============================================================
# 9. DISASTER SAFETY & AWARENESS CENTER
# ============================================================
def render_safety_center() -> None:
    st.markdown(
        """
        <div class="hero">
            <h1>🛡️ Disaster Safety &amp; Awareness Center</h1>
            <p>Clear Before, During, and After survival guides, first-aid steps, and emergency checklists.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tabs = st.tabs([
        "🌍 Earthquake",
        "🌊 Flood",
        "🔥 Fire",
        "🌀 Cyclone",
        "🩹 First Aid & Evacuation",
        "✅ Survival Checklist",
    ])

    guides = [
        ("Earthquake", [
            "Before: Anchor heavy furniture, identify safe spots under sturdy tables, keep shoes & flashlight beside bed.",
            "During: **DROP, COVER, and HOLD ON**. Stay away from glass, windows, and elevators.",
            "After: Expect aftershocks, check for gas leaks/structural cracks, move to open ground if building is damaged.",
        ]),
        ("Flood", [
            "Before: Store important documents in waterproof bags, know high-ground evacuation routes.",
            "During: Move immediately to higher ground. Never walk or drive through moving floodwater.",
            "After: Avoid downed power lines, boil drinking water, disinfect surfaces before returning home.",
        ]),
        ("Fire", [
            "Before: Test smoke alarms monthly, keep fire extinguishers accessible, plan two exits per room.",
            "During: Stay low under smoke, touch doors with back of hand before opening, never use elevators.",
            "After: Call 101, do not re-enter until fire officials declare the building safe.",
        ]),
        ("Cyclone", [
            "Before: Board up windows, charge power banks, stock 3 days of water and non-perishable food.",
            "During: Stay indoors away from windows; do not go outside during the calm 'eye' of the storm.",
            "After: Watch for fallen trees, broken power cables, and contaminated water.",
        ]),
    ]

    for tab, (_, steps) in zip(tabs[:4], guides):
        with tab:
            for s in steps:
                st.markdown(f"- {s}")

    with tabs[4]:
        st.markdown("#### 🩹 Essential First Aid & Evacuation")
        st.markdown(
            "- **Severe Bleeding:** Apply firm, direct pressure with a clean cloth; elevate limb if possible.\n"
            "- **Burns:** Cool under clean running water for 10-20 minutes; do not apply ice or butter.\n"
            "- **Evacuation:** Shut off gas/electricity if safe, grab your emergency kit, and follow DDMA/NDMA routes."
        )

    with tabs[5]:
        st.markdown("#### ✅ 72-Hour Family Emergency Go-Bag Checklist")
        items = [
            "Drinking water (3 liters per person per day)",
            "Non-perishable dry food & ORS packets",
            "First-aid kit & essential prescription medicines",
            "Flashlight, extra batteries & power bank",
            "Copies of IDs, medical records & emergency cash",
            "Whistle & N95 dust masks",
        ]
        done = sum(st.checkbox(item, key=f"chk_{i}") for i, item in enumerate(items))
        st.progress(done / len(items), text=f"{done}/{len(items)} items ready")


# ============================================================
# 10. CITIZEN PROFILE
# ============================================================
def render_citizen_profile() -> None:
    profile = api_client.get_citizen_profile()
    st.session_state.citizen_profile = profile

    st.markdown(
        """
        <div class="hero">
            <h1>👤 Citizen Profile &amp; Safety Preferences</h1>
            <p>Manage your contact details, emergency contacts, saved location, notifications, and privacy settings.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("citizen_profile_form"):
        c1, c2 = st.columns(2)
        full_name = c1.text_input("Full Name", value=profile.get("full_name", ""))
        email = c2.text_input("Email Address", value=profile.get("email", ""))
        phone = c1.text_input("Mobile Phone", value=profile.get("phone", ""))
        lang = c2.selectbox(
            "Preferred Language",
            ["English", "Hindi", "Assamese", "Bengali", "Kashmiri", "Nepali", "Mizo"],
            index=0 if profile.get("preferred_language", "English") not in ["English", "Hindi", "Assamese", "Bengali", "Kashmiri", "Nepali", "Mizo"] else ["English", "Hindi", "Assamese", "Bengali", "Kashmiri", "Nepali", "Mizo"].index(profile.get("preferred_language", "English")),
        )
        address = st.text_input("Home / Residential Address", value=profile.get("address", ""))

        st.markdown("#### 📍 Saved Location")
        loc_choices = list(LOCATION_PRESETS.keys())
        cur_loc = profile.get("saved_location") or "Guwahati, Assam"
        saved_location = st.selectbox("Primary Region", loc_choices, index=loc_choices.index(cur_loc) if cur_loc in loc_choices else 0)
        slat, slon = LOCATION_PRESETS[saved_location]

        st.markdown("#### 🆘 Emergency Contact")
        ec1, ec2, ec3 = st.columns(3)
        ec_name = ec1.text_input("Contact Name", value=profile.get("emergency_contact_name", ""))
        ec_phone = ec2.text_input("Contact Phone", value=profile.get("emergency_contact_phone", ""))
        ec_rel = ec3.text_input("Relationship", value=profile.get("emergency_contact_relation", ""))

        st.markdown("#### 🔔 Notifications, Location & Privacy")
        n1, n2, n3 = st.columns(3)
        n_crit = n1.checkbox("Critical Emergency Alerts", value=bool(profile.get("notify_critical_alerts", True)))
        n_loc = n2.checkbox("Local Disaster Warnings", value=bool(profile.get("notify_local_warnings", True)))
        n_inc = n3.checkbox("Incident Status Updates", value=bool(profile.get("notify_incident_updates", True)))

        p1, p2, p3 = st.columns(3)
        loc_perm = p1.checkbox("Enable Saved Location Services", value=bool(profile.get("location_permission", False)))
        sos_loc = p2.checkbox("Share Location on SOS", value=bool(profile.get("share_location_on_sos", True)))
        hide_priv = p3.checkbox("Anonymize Name on Public Reports", value=bool(profile.get("hide_personal_details_publicly", True)))

        save = st.form_submit_button("💾 SAVE PROFILE & PREFERENCES", type="primary", use_container_width=True)

    if save:
        res = api_client.update_citizen_profile(
            {
                "full_name": full_name.strip(),
                "email": email.strip(),
                "phone": phone.strip(),
                "address": address.strip(),
                "saved_location": saved_location,
                "saved_latitude": float(slat),
                "saved_longitude": float(slon),
                "emergency_contact_name": ec_name.strip(),
                "emergency_contact_phone": ec_phone.strip(),
                "emergency_contact_relation": ec_rel.strip(),
                "preferred_language": lang,
                "notify_critical_alerts": n_crit,
                "notify_local_warnings": n_loc,
                "notify_incident_updates": n_inc,
                "location_permission": loc_perm,
                "share_location_on_sos": sos_loc,
                "hide_personal_details_publicly": hide_priv,
            }
        )
        if res.get("success") is False:
            st.error(f"Could not save profile: {res.get('error')}")
        else:
            st.session_state.citizen_profile = res
            st.success("Profile and safety preferences saved!")


def render_citizen_page(selected_page: str) -> None:
    dispatch = {
        "🏠 Citizen Home": render_citizen_home,
        "🚨 Emergency SOS": render_citizen_sos,
        "📝 Report Emergency": render_citizen_report,
        "🗺️ Live Disaster Map": render_citizen_map,
        "📋 My Incident Reports": render_my_reports,
        "🏥 Nearby Emergency Services": render_nearby_services,
        "🔔 Disaster Alerts": render_citizen_alerts,
        "📦 Resource Requests": render_resource_requests,
        "🛡️ Safety & Awareness": render_safety_center,
        "👤 Citizen Profile": render_citizen_profile,
    }
    handler = dispatch.get(selected_page, render_citizen_home)
    handler()
