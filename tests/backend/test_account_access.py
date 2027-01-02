"""Password reset, suspension and moving a suspended person's cases, on synthetic in-memory rows."""

import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from routers.admin import register_admin_routes
from routers.transfers import register_transfer_routes

ADMIN, OTHER_ADMIN, LEAVER, TAKER, THIRD = 1, 2, 7, 8, 9


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


class AccountAccessTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(self.engine.dispose)
        models.Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session() as db:
            admin, staff = models.Role(role_id=1, role_name="admin"), models.Role(role_id=2, role_name="staff")
            for number in (ADMIN, OTHER_ADMIN, LEAVER, TAKER, THIRD):
                db.add(models.User(user_id=number, role=admin if number < 5 else staff, username=f"synthetic{number}",
                                   password_hash="old-hash", email=f"synthetic{number}@example.test",
                                   full_name=f"Synthetic Person {number}", approval_status="approved", is_active=True))
            db.add(models.Client(client_id=1, name="Synthetic Client", created_by_user_id=LEAVER))
            for number, owner, closed in ((1, LEAVER, False), (2, LEAVER, True), (3, TAKER, False)):
                db.add(models.IntakeRecord(intake_id=number, client_id=1, interviewer_id=owner,
                                           control_no=f"SYN-{number}", form_date=datetime(2026, 11, 1)))
                db.add(models.Case(case_id=number, intake_id=number, client_id=1, case_type="Criminal",
                                   title_of_case=f"Synthetic Case {number}", is_terminated=closed,
                                   status_of_case="Terminated" if closed else "Pending"))
            db.commit()
        self.actor = ADMIN
        self.audit = Mock()

        def get_db():
            with self.Session() as db:
                yield db

        def current_user(db=Depends(get_db)):
            user = db.get(models.User, self.actor)
            if user.approval_status != "approved":
                raise HTTPException(status_code=401, detail="Could not validate credentials")
            return user

        def is_admin(user):
            return user.role.role_name == "admin"

        def admin_user(user=Depends(current_user)):
            if not is_admin(user):
                raise HTTPException(status_code=403, detail="Admin access required")
            return user

        def ensure_case_access(record, user):
            if not is_admin(user) and record.intake.interviewer_id != user.user_id:
                raise HTTPException(status_code=403, detail="Record access denied")
            return record

        app = FastAPI()
        common = {"get_db": get_db, "is_admin": is_admin, "write_audit": self.audit}
        register_admin_routes(
            app, **common, admin_user=admin_user, hash_password=lambda password: f"hashed:{password}",
            user_to_admin=lambda user: {"user_id": user.user_id},
            user_to_details=lambda user: {"user_id": user.user_id, "approval_status": user.approval_status},
        )
        register_transfer_routes(
            app, **common, current_user=current_user, ensure_case_access=ensure_case_access,
            get_case_payload=lambda record: {"intake_record": {}},
            parse_date=lambda value, default=None: datetime.fromisoformat(value) if value else default,
        )
        self.api = TestClient(app)
        notifier = patch("routers.transfers.create_user_notification")
        self.notify = notifier.start()
        self.addCleanup(notifier.stop)

    def _user(self, user_id):
        with self.Session() as db:
            return db.get(models.User, user_id)

    def _set(self, user_id, status):
        return self.api.patch(f"/api/admin/users/{user_id}/approval", json={"approval_status": status})

    def _create(self, sender, receiver, case_id):
        return self.api.post("/api/case-transfers", json={
            "title": "SYNTHETIC", "report_date": "2027-01-03", "from_user_id": sender, "to_user_id": receiver,
            "case_ids": [case_id], "administrative_entries": []})

    def _pending(self, sender, receiver, case_id):
        self.actor = sender
        report_id = self._create(sender, receiver, case_id).json()["report_id"]
        self.assertEqual(self.api.post(f"/api/case-transfers/{report_id}/submit").status_code, 200)
        self.actor = ADMIN
        return report_id

    def _told(self):
        return [call.args[1] for call in self.notify.call_args_list]

    # --- password reset ---------------------------------------------------

    def test_reset_gives_a_one_time_password_and_stores_only_its_hash(self):
        first = self.api.post(f"/api/admin/users/{LEAVER}/reset-password")
        second = self.api.post(f"/api/admin/users/{LEAVER}/reset-password")
        password = second.json()["temporary_password"]
        self.assertNotEqual(first.json()["temporary_password"], password)
        self.assertRegex(password, r"^[A-HJKMNP-Z2-9]{4}(-[A-HJKMNP-Z2-9]{4}){2}$")
        self.assertIn("no-store", second.headers["cache-control"])
        user = self._user(LEAVER)
        self.assertEqual((user.password_hash, user.must_change_password), (f"hashed:{password}", True))
        self.assertNotIn(password, str(self.audit.call_args_list))
        self.assertEqual(self.audit.call_args.args[2], "Reset Password")

    def test_reset_is_refused_for_staff_for_yourself_and_for_accounts_not_in_use(self):
        self.assertEqual(self.api.post(f"/api/admin/users/{ADMIN}/reset-password").status_code, 400)
        self.assertEqual(self.api.post("/api/admin/users/404/reset-password").status_code, 404)
        self._set(LEAVER, "suspended")
        self.assertEqual(self.api.post(f"/api/admin/users/{LEAVER}/reset-password").status_code, 409)
        self.actor = TAKER
        self.assertEqual(self.api.post(f"/api/admin/users/{THIRD}/reset-password").status_code, 403)
        for number in (ADMIN, LEAVER, THIRD):
            self.assertEqual(self._user(number).password_hash, "old-hash")

    # --- suspension -------------------------------------------------------

    def test_suspend_and_restore_are_recorded_in_their_own_words(self):
        response = self._set(LEAVER, "suspended")
        self.assertEqual((response.json()["approval_status"], response.json()["open_case_count"]), ("suspended", 1))
        self.assertEqual(self.audit.call_args.args[2], "Suspended Account")
        self.assertEqual(self._set(LEAVER, "approved").status_code, 200)
        self.assertEqual(self.audit.call_args.args[2], "Restored Account")

    def test_an_administrator_cannot_suspend_themselves(self):
        self.assertEqual(self._set(ADMIN, "suspended").status_code, 400)
        self.assertEqual(self._user(ADMIN).approval_status, "approved")

    def test_transfer_waiting_for_a_suspended_person_returns_to_its_sender(self):
        report_id = self._pending(TAKER, LEAVER, 3)
        self.notify.reset_mock()
        self._set(LEAVER, "suspended")
        report = self.api.get(f"/api/case-transfers/{report_id}").json()
        self.assertEqual(report["status"], "Returned for Correction")
        self.assertIn("suspended", report["remarks"])
        self.assertEqual(self._told(), [TAKER])
        self.assertEqual(self.api.post(f"/api/case-transfers/{report_id}/submit").status_code, 403)

    # --- moving a suspended person's cases --------------------------------

    def test_admin_moves_cases_for_a_suspended_sender_and_the_receiver_confirms(self):
        self.assertEqual([row["user_id"] for row in self.api.get("/api/case-transfers/attorneys").json()],
                         [LEAVER, TAKER, THIRD])
        self._set(LEAVER, "suspended")
        people = self.api.get("/api/case-transfers/attorneys").json()
        self.assertEqual([row["user_id"] for row in people if row["suspended"]], [LEAVER])
        listed = self.api.get("/api/case-transfers/cases", params={"case_type": "Criminal", "source_user_id": LEAVER})
        self.assertEqual([row["case_id"] for row in listed.json()], [1])
        report = self._create(LEAVER, TAKER, 1).json()
        self.assertEqual(self._told(), [])
        path = f"/api/case-transfers/{report['report_id']}"
        self.assertEqual(self.api.post(path + "/submit").status_code, 200)
        self.assertIn("on behalf of Synthetic Person 7", self.notify.call_args.args[4])
        self.actor = TAKER
        self.assertEqual(self.api.post(path + "/return", json={"remarks": "Synthetic correction"}).status_code, 200)
        self.assertEqual(self._told(), [TAKER, ADMIN])
        self.actor = OTHER_ADMIN
        self.assertEqual(self.api.post(path + "/submit").status_code, 200)
        self.actor = TAKER
        self.assertEqual(self.api.post(path + "/confirm").status_code, 200)
        with self.Session() as db:
            self.assertEqual(db.get(models.IntakeRecord, 1).interviewer_id, TAKER)
            self.assertEqual(db.get(models.IntakeRecord, 2).interviewer_id, LEAVER)
        self.actor = ADMIN
        self.assertNotIn(LEAVER, [row["user_id"] for row in self.api.get("/api/case-transfers/attorneys").json()])

    def test_transfer_returned_after_its_sender_was_suspended_reaches_the_administrators(self):
        report_id = self._pending(LEAVER, TAKER, 1)
        self._set(LEAVER, "suspended")
        self.notify.reset_mock()
        self.actor = TAKER
        self.api.post(f"/api/case-transfers/{report_id}/return", json={"remarks": "Synthetic correction"})
        self.assertEqual(self._told(), [ADMIN, OTHER_ADMIN])

    def test_admin_still_cannot_submit_for_working_staff_and_staff_see_no_suspended_people(self):
        report = self._create(LEAVER, TAKER, 1).json()
        self.assertEqual(self.api.post(f"/api/case-transfers/{report['report_id']}/submit").status_code, 403)
        self._set(LEAVER, "suspended")
        self.actor = TAKER
        self.assertEqual([row["user_id"] for row in self.api.get("/api/case-transfers/attorneys").json()],
                         [TAKER, THIRD])
        self.actor = ADMIN
        self.assertEqual(self._create(TAKER, LEAVER, 3).status_code, 422)


if __name__ == "__main__":
    unittest.main()
