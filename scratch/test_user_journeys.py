"""Sandboxed End-to-End User Journey & Data Intelligence Tests for GEOSHIELD.
Tests Administrator, Emergency Responder, and Citizen workflows via api_client.py
against an isolated temporary SQLite database, plus Data Intelligence pipeline health.
"""
import os
import sys
import shutil
import tempfile
import unittest

workspace_dir = r"c:\Users\dt588\OneDrive\Desktop\DRISHTI"
if workspace_dir not in sys.path:
    sys.path.insert(0, workspace_dir)

_TEMP_DIR = tempfile.mkdtemp(prefix="geoshield_journey_test_")
_DB_PATH = os.path.join(_TEMP_DIR, "journey_isolated.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_PATH}"
os.environ["APP_ENV"] = "development"
os.environ["DEV_ADMIN_PASSWORD"] = "JourneyAdmin#2026!"
os.environ["DEV_RESPONDER_PASSWORD"] = "JourneyResp#2026!"
os.environ["DEV_CITIZEN_PASSWORD"] = "JourneyCit2026"

from backend.database import Base, engine
from backend.migrations import migrate_add_must_change_password
from backend.seed import seed_database
from api_client import DrishtiClient
from backend.services.data_sources.landslide_validator import validate_landslide_csv
from backend.services.ingestion_v2 import get_pipeline_health as get_pipeline_health_v2


class TestUserJourneys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        migrate_add_must_change_password(engine)
        seed_database(reset=False)
        # Point client at an unused local port so it exercises Direct-DB fallback deterministically
        cls.client = DrishtiClient(backend_url="http://127.0.0.1:59999")

    def test_01_admin_responder_citizen_journeys(self):
        # --- ADMINISTRATOR JOURNEY ---
        admin_login = self.client.login("admin", os.environ["DEV_ADMIN_PASSWORD"])
        self.assertTrue(admin_login["success"])
        admin_tok = admin_login["token"]
        self.assertTrue(admin_login["user"]["must_change_password"])

        # Blocked from privileged get_users before password change
        self.assertEqual(self.client.get_users(token=admin_tok), [])

        # Mandatory password change
        chg = self.client.change_password(
            os.environ["DEV_ADMIN_PASSWORD"], "AdminRotated#2026!", token=admin_tok
        )
        self.assertTrue(chg["success"])

        # Admin governance & user management
        users = self.client.get_users(token=admin_tok)
        self.assertGreaterEqual(len(users), 3)

        # Create a new responder via Admin
        created_resp = self.client.create_user(
            username="field_resp_1",
            password="FieldResp#2026!",
            role="Emergency Responder",
            full_name="Field Responder One",
            token=admin_tok,
        )
        self.assertTrue(created_resp["success"])

        # Admin creates & approves a critical alert, and verifies an incident
        alert_res = self.client.create_alert({
            "title": "Test Critical Landslide Warning",
            "disaster_type": "Landslide",
            "risk_level": "CRITICAL",
            "location": "Sikkim",
            "latitude": 27.53,
            "longitude": 88.51,
            "affected_population": 500,
            "message": "Test warning",
        })
        self.assertIn("id", alert_res)
        app_res = self.client.approve_alert(alert_res["id"], approver_name="admin")
        self.assertEqual(app_res.get("status"), "APPROVED")

        # --- CITIZEN JOURNEY ---
        cit_reg = self.client.register_citizen({
            "username": "cit_observer_1",
            "password": "CitizenObs1",
            "full_name": "Citizen Observer",
            "email": "cit@example.com",
        })
        self.assertTrue(cit_reg["success"])

        cit_login = self.client.login("cit_observer_1", "CitizenObs1")
        self.assertTrue(cit_login["success"])
        cit_tok = cit_login["token"]

        # Citizen can view alerts & report incidents & track reports
        alerts = self.client.get_alerts()
        self.assertGreater(len(alerts), 0)

        inc_res = self.client.create_incident({
            "title": "Citizen Landslide Sighting",
            "description": "Road crack observed near Mangan",
            "disaster_type": "Landslide",
            "location": "Sikkim",
            "latitude": 27.53,
            "longitude": 88.51,
            "severity": "HIGH",
            "affected_people": 12,
            "reporter_name": "cit_observer_1",
        })
        self.assertIn("id", inc_res)
        tracked = self.client.get_incidents()
        self.assertTrue(any(i["id"] == inc_res["id"] for i in tracked))

        # Citizen is BLOCKED from privileged operations
        self.assertEqual(self.client.get_users(token=cit_tok), [])
        self.assertIn("error", self.client.verify_incident(inc_res["id"], "VERIFIED", "cit_observer_1"))
        self.assertIn("error", self.client.approve_alert(alert_res["id"], "cit_observer_1"))

        # --- EMERGENCY RESPONDER JOURNEY ---
        resp_login = self.client.login("field_resp_1", "FieldResp#2026!")
        self.assertTrue(resp_login["success"])
        resp_tok = resp_login["token"]

        # Responder can verify incident, update status, acknowledge alert, dispatch resource
        ver = self.client.verify_incident(inc_res["id"], "VERIFIED", "field_resp_1", "Confirmed")
        self.assertEqual(ver.get("verification_status"), "VERIFIED")

        upd = self.client.update_incident_status(inc_res["id"], "PRIORITIZED", "field_resp_1", "Prioritized")
        self.assertEqual(upd.get("status"), "PRIORITIZED")

        ack = self.client.acknowledge_alert(alert_res["id"], "field_resp_1")
        self.assertEqual(ack.get("status"), "ACKNOWLEDGED")

        resources = self.client.get_resources(status="AVAILABLE")
        self.assertGreater(len(resources), 0)
        disp = self.client.dispatch_resource(resources[0]["id"], inc_res["id"], "En route")
        self.assertTrue(disp.get("success"))

        # Responder is BLOCKED from Admin-only operations (user list, alert approval)
        self.assertEqual(self.client.get_users(token=resp_tok), [])
        self.assertIn("error", self.client.approve_alert(alert_res["id"], "field_resp_1"))

        # Logout revokes session
        self.client.logout(resp_tok)
        self.assertFalse(self.client.validate_session(resp_tok)["valid"])

    def test_02_data_intelligence_offline_components(self):
        csv_report = validate_landslide_csv()
        self.assertEqual(csv_report.get("status"), "PASS")
        self.assertGreater(csv_report.get("records_total", 0), 0)

        health = get_pipeline_health_v2()
        self.assertIsInstance(health, dict)
        self.assertIn("sources", health)


if __name__ == "__main__":
    try:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestUserJourneys)
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
        sys.exit(0 if result.wasSuccessful() else 1)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
