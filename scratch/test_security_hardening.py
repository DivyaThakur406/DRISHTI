"""Sandboxed security hardening verification suite for GEOSHIELD.
Tests password policy, secret key enforcement, DB migration/rollback on a copy of drishti.db,
production vs dev seeding, RBAC, mandatory password change enforcement, logout, and reset.
"""
import os
import sys
import shutil
import tempfile
import unittest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

workspace_dir = r"c:\Users\dt588\OneDrive\Desktop\DRISHTI"
if workspace_dir not in sys.path:
    sys.path.insert(0, workspace_dir)

# Isolate DB before importing backend modules
_TEMP_DIR = tempfile.mkdtemp(prefix="geoshield_sec_test_")
_ISO_DB_PATH = os.path.join(_TEMP_DIR, "isolated_security.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_ISO_DB_PATH}"
os.environ["APP_ENV"] = "development"

from backend.database import Base
from backend.models import User, Incident, Resource
from backend.schemas import UserCreate, UserLogin, PasswordChangeRequest
from backend.security import (
    validate_password_strength,
    hash_password,
    verify_password,
    validate_security_config,
)
from backend.migrations import (
    migrate_add_must_change_password,
    rollback_must_change_password,
)
from backend.routes import auth as auth_routes
from backend.seed import seed_database


class TestSecurityHardening(unittest.TestCase):
    def setUp(self):
        self.db_path = os.path.join(_TEMP_DIR, f"case_{self._testMethodName}.db")
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_01_password_strength_all_roles(self):
        # Weak/common passwords rejected for all roles
        for role in ("Administrator", "Emergency Responder", "Citizen"):
            for bad in ("1234", "password", "admin123", ""):
                with self.assertRaises(ValueError):
                    validate_password_strength(bad, role=role, username="tester")

        # Privileged roles require >=12 chars, upper, lower, digit, special
        for role in ("Administrator", "Emergency Responder"):
            for weak in (
                "Short1!a",         # < 12 chars
                "alllowercase12!",  # no uppercase
                "ALLUPPERCASE12!",  # no lowercase
                "NoDigitsHere!!",   # no digit
                "NoSpecialChar12",  # no special char
                "SameAsUser12!",    # username match test below
            ):
                uname = "SameAsUser12!" if weak == "SameAsUser12!" else "officer"
                with self.assertRaises(ValueError):
                    validate_password_strength(weak, role=role, username=uname)

            validate_password_strength("StrongAdmin#2026", role=role, username="officer")

        # Citizen requires >=8 chars + letter + digit
        with self.assertRaises(ValueError):
            validate_password_strength("abc1234", role="Citizen", username="cit1")
        with self.assertRaises(ValueError):
            validate_password_strength("onlyletters", role="Citizen", username="cit1")
        validate_password_strength("CitizenPass1", role="Citizen", username="cit1")

        # Hashing check
        hashed = hash_password("StrongAdmin#2026")
        self.assertTrue(verify_password("StrongAdmin#2026", hashed))
        self.assertFalse(verify_password("1234", hashed))

    def test_02_secret_key_production_enforcement(self):
        orig_env = os.environ.get("APP_ENV")
        orig_key = os.environ.get("SECRET_KEY")
        try:
            os.environ["APP_ENV"] = "production"
            for bad_key in ("", "drishti-secret-key-change-in-production-2026", "short-key"):
                os.environ["SECRET_KEY"] = bad_key
                with self.assertRaises(RuntimeError):
                    validate_security_config()

            os.environ["SECRET_KEY"] = "A" * 40
            validate_security_config()
        finally:
            if orig_env is not None:
                os.environ["APP_ENV"] = orig_env
            else:
                os.environ.pop("APP_ENV", None)
            if orig_key is not None:
                os.environ["SECRET_KEY"] = orig_key
            else:
                os.environ.pop("SECRET_KEY", None)

    def test_03_existing_db_migration_and_rollback(self):
        src_db = os.path.join(workspace_dir, "drishti.db")
        self.assertTrue(os.path.exists(src_db), "Existing drishti.db not found")
        copy_db = os.path.join(_TEMP_DIR, "drishti_copy.db")
        shutil.copy2(src_db, copy_db)

        copy_engine = create_engine(
            f"sqlite:///{copy_db}",
            connect_args={"check_same_thread": False},
        )
        try:
            from sqlalchemy import text
            CopySession = sessionmaker(bind=copy_engine)
            with CopySession() as s:
                orig_users = (
                    s.execute(text("SELECT COUNT(*) FROM users")).scalar()
                    if "users" in inspect(copy_engine).get_table_names()
                    else 0
                )
                orig_incidents = s.execute(text("SELECT COUNT(*) FROM incidents")).scalar()
                orig_resources = s.query(Resource).count()

            # Ensure clean pre-migration state on copy_engine if drishti.db was already migrated
            if "must_change_password" in {c["name"] for c in inspect(copy_engine).get_columns("users")}:
                rollback_must_change_password(copy_engine)

            # Migrate
            from backend.migrations import (
                migrate_add_reporter_user_id,
                migrate_add_verification_metadata,
                migrate_add_user_approval_fields,
                migrate_add_live_location_metadata,
            )
            migrated = migrate_add_must_change_password(copy_engine)
            migrate_add_user_approval_fields(copy_engine)
            migrate_add_reporter_user_id(copy_engine)
            migrate_add_verification_metadata(copy_engine)
            migrate_add_live_location_metadata(copy_engine)
            self.assertTrue(migrated)
            cols = {c["name"] for c in inspect(copy_engine).get_columns("users")}
            self.assertIn("must_change_password", cols)
            # Idempotent second run
            self.assertFalse(migrate_add_must_change_password(copy_engine))

            with CopySession() as s:
                self.assertEqual(s.query(Incident).count(), orig_incidents)
                self.assertEqual(s.query(Resource).count(), orig_resources)
                self.assertEqual(s.query(User).count(), orig_users)

            # Test rollback
            ok, msg = rollback_must_change_password(copy_engine)
            self.assertTrue(ok, f"Rollback failed: {msg}")
            cols_after = {c["name"] for c in inspect(copy_engine).get_columns("users")}
            self.assertNotIn("must_change_password", cols_after)
        finally:
            copy_engine.dispose()

    def test_04_production_vs_dev_seeding(self):
        import backend.seed as seed_mod

        orig_engine = seed_mod.engine
        orig_session = seed_mod.SessionLocal
        orig_env = os.environ.get("APP_ENV")
        try:
            seed_mod.engine = self.engine
            seed_mod.SessionLocal = self.Session

            # Production: zero users seeded
            os.environ["APP_ENV"] = "production"
            seed_mod.seed_database(reset=False)
            self.assertEqual(self.db.query(User).count(), 0)

            # Development: seeds 3 roles with must_change_password=True and NOT '1234'
            os.environ["APP_ENV"] = "development"
            seed_mod.seed_database(reset=False)
            users = {u.username: u for u in self.db.query(User).all()}
            self.assertEqual(set(users.keys()), {"admin", "responder", "citizen"})
            for uname, u in users.items():
                self.assertTrue(u.must_change_password, f"{uname} must_change_password should be True")
                self.assertFalse(verify_password("1234", u.password_hash), f"{uname} must not use 1234")
        finally:
            seed_mod.engine = orig_engine
            seed_mod.SessionLocal = orig_session
            if orig_env is not None:
                os.environ["APP_ENV"] = orig_env

    def test_05_auth_rbac_mandatory_change_logout_reset(self):
        # 1. Setup initial admin rejects weak password
        with self.assertRaises(HTTPException) as ctx:
            auth_routes.setup_initial_admin(
                UserCreate(username="rootadmin", password="WeakPassword", role="Administrator"),
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 400)

        # Setup initial admin with strong password
        admin_user = auth_routes.setup_initial_admin(
            UserCreate(username="rootadmin", password="RootAdmin#2026!", role="Administrator"),
            db=self.db,
        )
        self.assertEqual(admin_user.role, "Administrator")
        self.assertFalse(admin_user.must_change_password)

        # Login as admin
        tok_resp = auth_routes.login(
            UserLogin(username="rootadmin", password="RootAdmin#2026!"),
            db=self.db,
        )
        admin_auth = f"Bearer {tok_resp.access_token}"

        # 2. Unauthenticated privileged registration enters PENDING_APPROVAL (no instant elevation)
        pending_admin_req = auth_routes.register(
            UserCreate(username="rogue_admin_req", password="RogueUser#2026!", role="Administrator"),
            authorization=None,
            db=self.db,
        )
        self.assertEqual(pending_admin_req.approval_status, "PENDING_APPROVAL")
        self.assertFalse(pending_admin_req.is_active)

        with self.assertRaises(HTTPException) as ctx:
            auth_routes.login(UserLogin(username="rogue_admin_req", password="RogueUser#2026!"), db=self.db)
        self.assertEqual(ctx.exception.status_code, 403)

        # Emergency Responder self-registration requires org + duty_id and enters PENDING_APPROVAL
        with self.assertRaises(HTTPException) as ctx:
            auth_routes.register(
                UserCreate(username="bad_resp", password="Responder#2026!", role="Emergency Responder"),
                authorization=None,
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 400)

        pending_resp_req = auth_routes.register(
            UserCreate(
                username="pending_resp",
                password="Responder#2026!",
                role="Emergency Responder",
                organization="NDRF",
                duty_id="NDRF-007",
            ),
            authorization=None,
            db=self.db,
        )
        self.assertEqual(pending_resp_req.approval_status, "PENDING_APPROVAL")
        self.assertFalse(pending_resp_req.is_active)

        # Admin approves pending responder, enabling login
        approved_resp = auth_routes.update_user_status(
            user_id=pending_resp_req.id,
            is_active=True,
            approval_status="APPROVED",
            db=self.db,
            current_user=admin_user,
        )
        self.assertEqual(approved_resp.approval_status, "APPROVED")
        self.assertTrue(approved_resp.is_active)
        auth_routes.login(UserLogin(username="pending_resp", password="Responder#2026!"), db=self.db)

        # Admin can register Emergency Responder
        resp_user = auth_routes.register(
            UserCreate(username="resp1", password="Responder#2026!", role="Emergency Responder"),
            authorization=admin_auth,
            db=self.db,
        )
        self.assertEqual(resp_user.role, "Emergency Responder")

        # Citizen can self-register, but cannot register Responder
        cit_user = auth_routes.register(
            UserCreate(username="cit1", password="CitizenPass1", role="Citizen"),
            authorization=None,
            db=self.db,
        )
        self.assertEqual(cit_user.role, "Citizen")
        cit_tok = auth_routes.login(UserLogin(username="cit1", password="CitizenPass1"), db=self.db)
        cit_auth = f"Bearer {cit_tok.access_token}"

        with self.assertRaises(HTTPException) as ctx:
            auth_routes.require_roles(["Administrator"])(current_user=cit_user)
        self.assertEqual(ctx.exception.status_code, 403)

        # 3. Mandatory password change enforcement
        pending_admin = User(
            username="devadmin",
            password_hash=hash_password("TempDev#2026!"),
            role="Administrator",
            is_active=True,
            must_change_password=True,
        )
        self.db.add(pending_admin)
        self.db.commit()
        pending_tok = auth_routes.login(UserLogin(username="devadmin", password="TempDev#2026!"), db=self.db)
        pending_auth = f"Bearer {pending_tok.access_token}"

        # Direct API access via get_current_user is blocked with 403
        with self.assertRaises(HTTPException) as ctx:
            auth_routes.get_current_user(authorization=pending_auth, db=self.db)
        self.assertEqual(ctx.exception.status_code, 403)

        # /auth/me works so UI knows must_change_password=True
        me = auth_routes.get_profile(
            current_user=auth_routes.get_current_user_allow_pending_change(authorization=pending_auth, db=self.db)
        )
        self.assertTrue(me.must_change_password)

        # /auth/change-password clears flag and unblocks access
        res_chg = auth_routes.change_password(
            PasswordChangeRequest(current_password="TempDev#2026!", new_password="NewStrongAdmin#2026!"),
            current_user=me,
            db=self.db,
        )
        self.assertTrue(res_chg["success"])
        unlocked = auth_routes.get_current_user(authorization=pending_auth, db=self.db)
        self.assertFalse(unlocked.must_change_password)

        # 4. Logout revokes token
        auth_routes.logout(authorization=pending_auth, db=self.db)
        with self.assertRaises(HTTPException) as ctx:
            auth_routes.get_current_user(authorization=pending_auth, db=self.db)
        self.assertEqual(ctx.exception.status_code, 401)

        # 5. Forgot / Reset password enforces strength
        forgot = auth_routes.forgot_password(username="resp1", db=self.db)
        reset_tok = forgot["reset_token"]
        with self.assertRaises(HTTPException) as ctx:
            auth_routes.reset_password(token=reset_tok, new_password="weak", db=self.db)
        self.assertEqual(ctx.exception.status_code, 400)

        reset_ok = auth_routes.reset_password(token=reset_tok, new_password="NewResponder#2026!", db=self.db)
        self.assertTrue(reset_ok["success"])
        resp_login = auth_routes.login(UserLogin(username="resp1", password="NewResponder#2026!"), db=self.db)
        self.assertEqual(resp_login.user.role, "Emergency Responder")


if __name__ == "__main__":
    try:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestSecurityHardening)
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
        sys.exit(0 if result.wasSuccessful() else 1)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
