"""End-to-end tests for the GEOSHIELD Citizen Disaster Assistance Platform & RBAC."""
import io
import os
import sys
import unittest
from PIL import Image
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("ENABLE_DEV_SEED", "true")
os.environ["DEV_ADMIN_PASSWORD"] = "Admin@GeoShield#2026!"
os.environ["DEV_RESPONDER_PASSWORD"] = "Responder@GeoShield#2026!"
os.environ["DEV_CITIZEN_PASSWORD"] = "Citizen@2026"

from backend.main import app
from backend.migrations import run_migrations
from backend.seed import seed_database


class TestCitizenPlatform(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run_migrations()
        seed_database(reset=True)
        cls.client = TestClient(app)

        # Login Citizen 1
        r1 = cls.client.post("/auth/login", json={"username": "citizen", "password": os.environ["DEV_CITIZEN_PASSWORD"]})
        assert r1.status_code == 200, r1.text
        cls.cit1_hdr = {"Authorization": f"Bearer {r1.json()['access_token']}"}

        # Register & login Citizen 2 for ownership isolation tests
        cls.client.post("/auth/register", json={"username": "citizen2", "password": "CitizenTwo@2026", "role": "Citizen"})
        r2 = cls.client.post("/auth/login", json={"username": "citizen2", "password": "CitizenTwo@2026"})
        assert r2.status_code == 200, r2.text
        cls.cit2_hdr = {"Authorization": f"Bearer {r2.json()['access_token']}"}

        # Login Responder
        rr = cls.client.post("/auth/login", json={"username": "responder", "password": os.environ["DEV_RESPONDER_PASSWORD"]})
        assert rr.status_code == 200, rr.text
        cls.resp_hdr = {"Authorization": f"Bearer {rr.json()['access_token']}"}

        # Login Admin
        ra = cls.client.post("/auth/login", json={"username": "admin", "password": os.environ["DEV_ADMIN_PASSWORD"]})
        assert ra.status_code == 200, ra.text
        cls.admin_hdr = {"Authorization": f"Bearer {ra.json()['access_token']}"}

    def test_01_profile_and_preferences(self):
        g = self.client.get("/citizen/profile", headers=self.cit1_hdr)
        self.assertEqual(g.status_code, 200)
        u = self.client.put(
            "/citizen/profile",
            headers=self.cit1_hdr,
            json={
                "full_name": "Asha Devi",
                "phone": "+91-9876543210",
                "saved_location": "Guwahati, Assam",
                "saved_latitude": 26.1445,
                "saved_longitude": 91.7362,
                "emergency_contact_name": "Ravi Kumar",
                "emergency_contact_phone": "+91-9123456789",
                "preferred_language": "Hindi",
                "location_permission": True,
            },
        )
        self.assertEqual(u.status_code, 200)
        self.assertEqual(u.json()["saved_location"], "Guwahati, Assam")
        self.assertEqual(u.json()["preferred_language"], "Hindi")

    def test_02_upload_validation_and_ownership(self):
        # Reject invalid file extension
        bad = self.client.post(
            "/citizen/upload-evidence",
            headers=self.cit1_hdr,
            files={"file": ("evil.txt", b"not an image", "text/plain")},
        )
        self.assertEqual(bad.status_code, 400)

        # Accept valid PNG
        buf = io.BytesIO()
        Image.new("RGB", (20, 20), color="red").save(buf, format="PNG")
        ok = self.client.post(
            "/citizen/upload-evidence",
            headers=self.cit1_hdr,
            files={"file": ("flood.png", buf.getvalue(), "image/png")},
        )
        self.assertEqual(ok.status_code, 200)
        photo_path = ok.json()["photo_path"]

        # Submit incident as Citizen 1
        sub = self.client.post(
            "/citizen/incidents",
            headers=self.cit1_hdr,
            json={
                "title": "Road Flooded Near Bridge",
                "description": "Water level rising rapidly.",
                "disaster_type": "Flood",
                "location": "Guwahati, Assam",
                "latitude": 26.1445,
                "longitude": 91.7362,
                "severity": "HIGH",
                "affected_people": 12,
                "photo_path": photo_path,
            },
        )
        self.assertEqual(sub.status_code, 200)
        inc_code = sub.json()["incident_code"]

        # Ownership check: Citizen 1 sees it, Citizen 2 does NOT
        my1 = self.client.get("/citizen/my-incidents", headers=self.cit1_hdr).json()
        my2 = self.client.get("/citizen/my-incidents", headers=self.cit2_hdr).json()
        self.assertTrue(any(i["incident_code"] == inc_code for i in my1))
        self.assertFalse(any(i["incident_code"] == inc_code for i in my2))

        if os.path.exists(photo_path):
            os.remove(photo_path)

    def test_03_sos_and_resource_requests_rbac(self):
        sos = self.client.post(
            "/citizen/sos",
            headers=self.cit1_hdr,
            json={
                "category": "Flood / Drowning Rescue",
                "description": "Family stranded on roof",
                "location": "Guwahati, Assam",
                "latitude": 26.1445,
                "longitude": 91.7362,
                "contact_phone": "+91-9876543210",
            },
        )
        self.assertEqual(sos.status_code, 200)
        sos_id = sos.json()["id"]
        self.assertEqual(sos.json()["status"], "DISPATCH_REQUESTED")

        # Citizen cannot update SOS status (403)
        forb = self.client.patch(
            f"/citizen/sos/{sos_id}",
            headers=self.cit1_hdr,
            json={"status": "RESOLVED"},
        )
        self.assertEqual(forb.status_code, 403)

        # Responder CAN update SOS status (200)
        upd = self.client.patch(
            f"/citizen/sos/{sos_id}",
            headers=self.resp_hdr,
            json={"status": "RESPONDER_DISPATCHED", "responder_notes": "Boat team en route"},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["status"], "RESPONDER_DISPATCHED")

        # Resource request workflow
        rr = self.client.post(
            "/citizen/resource-requests",
            headers=self.cit1_hdr,
            json={
                "category": "Drinking Water",
                "quantity_or_people": 6,
                "urgency": "HIGH",
                "location": "Guwahati, Assam",
                "details": "Need clean drinking water",
            },
        )
        self.assertEqual(rr.status_code, 200)
        req_id = rr.json()["id"]

        # Citizen 2 cannot see Citizen 1's resource request
        r2_list = self.client.get("/citizen/resource-requests", headers=self.cit2_hdr).json()
        self.assertFalse(any(x["id"] == req_id for x in r2_list))

        # Admin can approve
        adm_upd = self.client.patch(
            f"/citizen/resource-requests/{req_id}",
            headers=self.admin_hdr,
            json={"status": "APPROVED", "admin_notes": "Dispatched from depot"},
        )
        self.assertEqual(adm_upd.status_code, 200)
        self.assertEqual(adm_upd.json()["status"], "APPROVED")

    def test_04_alerts_and_nearby_services(self):
        alerts = self.client.get("/citizen/alerts", headers=self.cit1_hdr)
        self.assertEqual(alerts.status_code, 200)
        if alerts.json():
            aid = alerts.json()[0]["id"]
            rd = self.client.post(f"/citizen/alerts/{aid}/read?is_read=true", headers=self.cit1_hdr)
            self.assertEqual(rd.status_code, 200)

        svcs = self.client.get("/citizen/nearby-services?lat=26.1445&lon=91.7362", headers=self.cit1_hdr)
        self.assertEqual(svcs.status_code, 200)
        self.assertGreater(len(svcs.json()), 0)
        self.assertIsNotNone(svcs.json()[0]["distance_km"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
