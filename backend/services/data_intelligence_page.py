"""
GEOSHIELD Data Intelligence Dashboard – appended to app.py

Displays all integrated data sources with live/historical/unavailable labels,
connection status, freshness, latest readings, and regional ML predictions.
"""

# This content is imported into app.py via exec() injection at startup.
# The function data_intelligence_dashboard() is defined below and registered
# by being appended to the end of app.py.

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
        "PARTIAL":                ("#1a2e05", "#4a7a1a", "#bef264", "🔵 PARTIAL"),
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

    if fc.get("status") == "LIVE":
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

        st.caption(f"Source: {fc.get('source')} | Fetched: {fc.get('fetched_at')} | License: {fc.get('license')}")
    else:
        st.warning(f"Forecast unavailable: {fc.get('error', 'Unknown error')}")
        st.info("Open-Meteo forecast requires internet access. Status: " + fc.get("status", "?"))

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

