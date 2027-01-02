"""Case edit, transfer and import routes on an in-memory database with synthetic rows only."""

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from routers.cases import register_case_and_client_routes
from routers.imports import register_import_routes
from routers.transfers import register_transfer_routes


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


def _parse_date(value, default=None):
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return default


def _status(value):
    return "Terminated" if str(value or "").strip().lower() == "terminated" else "Pending"


def _apply_case_payload(record, payload):
    """The status part of main.apply_case_payload."""
    record.status_of_case = _status(payload.cases.get("status_of_case"))
    record.is_terminated = record.status_of_case == "Terminated"
    record.terminated_at = (record.terminated_at or datetime.now()) if record.is_terminated else None
    record.remarks = payload.cases.get("remarks")


class CaseRecordSafetyTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(self.engine.dispose)
        models.Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session() as db:
            role = models.Role(role_id=1, role_name="staff")
            people = [
                models.User(user_id=number, role=role, username=f"synthetic{number}", password_hash="unused",
                            email=f"synthetic{number}@example.test", full_name=f"Synthetic Staff {number}",
                            approval_status="approved", is_active=True)
                for number in (7, 8)
            ]
            client = models.Client(client_id=1, name="Synthetic Client", age=40, sex="Female", created_by_user_id=7)
            intake = models.IntakeRecord(intake_id=1, client_id=1, interviewer_id=7, control_no="SYN-1",
                                         form_date=datetime(2026, 11, 1))
            case = models.Case(case_id=1, intake_id=1, client_id=1, case_type="Criminal",
                               title_of_case="Synthetic Case", status_of_case="Pending", is_terminated=False)
            db.add_all([role, *people, client, intake, case])
            db.commit()

        def get_db():
            with self.Session() as db:
                yield db

        app = FastAPI()
        self.actor = self._person(7)

        def admin_user():
            if self.actor.role.role_name != "admin":
                raise HTTPException(status_code=403, detail="Admin access required")
            return self.actor

        def ensure_case_access(record, user):
            if record is None:
                raise HTTPException(status_code=404, detail="Case not found")
            if user.role.role_name != "admin" and record.intake.interviewer_id != user.user_id:
                raise HTTPException(status_code=403, detail="Record access denied")
            return record

        def scoped_case_query(db, user):
            query = db.query(models.Case).outerjoin(models.IntakeRecord)
            return query if user.role.role_name == "admin" else query.filter(
                models.IntakeRecord.interviewer_id == user.user_id
            )

        common = {
            "current_user": lambda: self.actor,
            "get_db": get_db,
            "parse_date": _parse_date,
            "write_audit": Mock(),
        }
        limit_text = lambda value, size: None if value is None else str(value)[:size]
        needed = register_case_and_client_routes.__kwdefaults__ or {}
        names = register_case_and_client_routes.__code__.co_varnames[1:1 + register_case_and_client_routes.__code__.co_kwonlyargcount]
        case_deps = {name: Mock() for name in names if name not in needed}
        case_deps.update(common)
        case_deps.update(
            admin_user=admin_user,
            ensure_case_access=ensure_case_access,
            scoped_case_query=scoped_case_query,
            ensure_client_access=lambda client, user, db: client,
            limit_text=limit_text,
            represented_party_from_role=lambda role, other=None: other if role == "Others" else role,
            generated_case_title_for_case=lambda record: record.title_of_case,
            commit_or_case_error=lambda db, action: db.commit(),
            apply_case_payload=_apply_case_payload,
            normalize_case_type=lambda value: value,
            normalize_case_status=_status,
            get_case_payload=lambda record: {"status": record.status_of_case, "remarks": record.remarks},
        )
        register_case_and_client_routes(app, **case_deps)
        register_import_routes(
            app, **common,
            scoped_client_query=lambda db, user: db.query(models.Client),
            limit_text=limit_text,
            normalize_sex=lambda value: value,
            normalize_case_status=_status,
            display_role_name=lambda user: "Staff",
        )
        register_transfer_routes(
            app, **common,
            is_admin=lambda user: False,
            scoped_case_query=lambda db, user: db.query(models.Case),
            ensure_case_access=lambda record, user: record,
            get_case_payload=lambda record: {"intake_record": {}},
        )
        self.api = TestClient(app)
        notifier = patch("routers.cases.create_user_notification")
        self.notify = notifier.start()
        self.addCleanup(notifier.stop)

    @staticmethod
    def _person(user_id, role="staff"):
        return SimpleNamespace(user_id=user_id, full_name=f"Synthetic {role.title()} {user_id}", email="", username="",
                               role=SimpleNamespace(role_name=role))

    # --- editing a case -------------------------------------------------

    def _edit(self, status, **extra):
        return self.api.patch("/api/cases/1", json={
            "client_id": 1, "intake_record": {}, "representative": {}, "adverse_party": {},
            "cases": {"status_of_case": status, "remarks": "Synthetic correction"}, **extra,
        })

    def _terminate(self):
        with self.Session() as db:
            case = db.get(models.Case, 1)
            case.status_of_case, case.is_terminated, case.terminated_at = "Terminated", True, datetime(2026, 12, 1)
            db.commit()

    def _case(self):
        with self.Session() as db:
            case = db.get(models.Case, 1)
            return case.status_of_case, case.is_terminated, case.terminated_at, case.remarks

    def test_form_opened_before_termination_cannot_reopen_the_case(self):
        self._terminate()
        for extra in ({}, {"expected_status": "Pending"}):
            with self.subTest(extra=extra):
                response = self._edit("Pending", **extra)
                self.assertEqual(response.status_code, 409, response.text)
                self.assertIn("terminated", response.json()["detail"])
                self.assertEqual(self._case(), ("Terminated", True, datetime(2026, 12, 1), None))

    def test_form_opened_before_termination_cannot_replace_the_termination(self):
        self._terminate()
        self.assertEqual(self._edit("Terminated", expected_status="Pending").status_code, 409)
        self.assertIsNone(self._case()[3])

    def test_form_opened_before_reopening_cannot_terminate_again(self):
        response = self._edit("Terminated", expected_status="Terminated")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self._case()[:2], ("Pending", False))

    def test_plain_edits_still_save(self):
        self.assertEqual(self._edit("Pending", expected_status="Pending").status_code, 200)
        self.assertEqual(self._edit("Pending").status_code, 200)
        self.assertEqual(self._case(), ("Pending", False, None, "Synthetic correction"))

    def test_an_edit_cannot_close_a_case(self):
        response = self._edit("Terminated", expected_status="Pending")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("use Terminate", response.json()["detail"])
        self.assertEqual(self._case(), ("Pending", False, None, None))

    def test_an_edit_cannot_reopen_a_case(self):
        self._terminate()
        response = self._edit("Pending", expected_status="Terminated")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("administrator", response.json()["detail"])
        self.assertEqual(self._case(), ("Terminated", True, datetime(2026, 12, 1), None))

    # --- closing, reopening and history ------------------------------------

    def _close(self, **extra):
        return self.api.post("/api/cases/1/terminate", json={
            "termination_reason": "Synthetic closing reason", "resolution_type": "Dismissed",
            "date_terminated": "2026-12-05", "final_remarks": "", **extra,
        })

    def _reopen(self, reason="Synthetic mistake"):
        return self.api.post("/api/cases/1/reopen", json={"reason": reason})

    def test_closing_without_final_remarks_keeps_the_case_remarks(self):
        self._edit("Pending")
        self.assertEqual(self._close().status_code, 200)
        self.assertEqual(self._case()[3], "Synthetic correction")

    def test_closing_with_final_remarks_still_records_them(self):
        self.assertEqual(self._close(final_remarks="Synthetic final").status_code, 200)
        self.assertEqual(self._case()[3], "Synthetic final")

    def test_only_an_administrator_can_reopen(self):
        self._close()
        self.assertEqual(self._reopen().status_code, 403)
        self.assertEqual(self._case()[:2], ("Terminated", True))

    def test_reopening_needs_a_reason_and_a_closed_case(self):
        self.actor = self._person(8, "admin")
        self.assertEqual(self._reopen().status_code, 409)
        self._close()
        for reason in ("", "   "):
            with self.subTest(reason=reason):
                self.assertEqual(self._reopen(reason).status_code, 422)
        self.assertEqual(self._case()[:2], ("Terminated", True))

    def test_reopening_clears_the_closing_but_keeps_it_in_history_and_tells_the_owner(self):
        self._close(final_remarks="Synthetic final", supporting_document_path="synthetic.pdf")
        self.actor = self._person(8, "admin")
        self.assertEqual(self._reopen().status_code, 200)
        with self.Session() as db:
            case = db.get(models.Case, 1)
            self.assertEqual((case.status_of_case, case.case_status, case.is_terminated, case.pending_in_court),
                             ("Pending", "Pending", False, True))
            for field in ("terminated_at", "date_of_termination", "termination_reason", "cause_of_termination",
                          "termination_remarks", "resolution_type", "terminated_by", "handled_by",
                          "supporting_document_path"):
                self.assertIsNone(getattr(case, field), field)
        latest = self.api.get("/api/cases/1/history").json()[0]
        self.assertEqual((latest["action_taken"], latest["previous_status"], latest["new_status"], latest["updated_by"]),
                         ("Case reopened", "Terminated", "Pending", "Synthetic Staff 8"))
        for text in ("Synthetic mistake", "2026-12-05", "Synthetic Staff 7", "Synthetic closing reason", "Dismissed",
                     "Synthetic final", "synthetic.pdf"):
            self.assertIn(text, latest["remarks"])
        self.notify.assert_called_once()
        self.assertEqual(self.notify.call_args.args[1], 7)
        self.assertEqual(self.notify.call_args.args[5], "/criminal-cases?case=1")
        self.actor = self._person(7)
        self.assertEqual(self._edit("Pending", expected_status="Pending").status_code, 200)

    def test_history_is_newest_first_and_only_for_people_with_the_case(self):
        self._edit("Pending")
        self._close()
        self.assertEqual([row["action_taken"] for row in self.api.get("/api/cases/1/history").json()],
                         ["Case terminated", "Case updated"])
        self.actor = self._person(8)
        self.assertEqual(self.api.get("/api/cases/1/history").status_code, 403)
        self.assertEqual(self.api.get("/api/cases/99/history").status_code, 404)

    # --- hearings -----------------------------------------------------------

    def _hearing(self, value):
        with self.Session() as db:
            db.get(models.Case, 1).hearing_schedule = value
            db.commit()
        return [(row["case_id"], row["date"], row["start_time"]) for row in self.api.get("/api/cases/hearings").json()]

    def test_hearings_list_only_picked_dates(self):
        self.assertEqual(self._hearing("2027-01-05T09:30"), [("1", "2027-01-05", "09:30")])
        for value in (None, "", "next Monday", "2027-01-05", "January 5, 2027 9:30 AM", "2027-13-45T99:99", "abcd-ef-ghTij:kl"):
            with self.subTest(value=value):
                self.assertEqual(self._hearing(value), [])

    def test_hearings_follow_the_owner_and_stop_when_the_case_closes(self):
        self.assertEqual(len(self._hearing("2027-01-05T09:30")), 1)
        self.actor = self._person(8)
        self.assertEqual(self.api.get("/api/cases/hearings").json(), [])
        with self.Session() as db:
            db.get(models.IntakeRecord, 1).interviewer_id = 8
            db.commit()
        self.assertEqual(len(self.api.get("/api/cases/hearings").json()), 1)
        self._close()
        self.assertEqual(self.api.get("/api/cases/hearings").json(), [])

    # --- attaching a client --------------------------------------------------

    def test_attaching_a_client_needs_a_stated_role(self):
        with self.Session() as db:
            db.add(models.Client(client_id=2, name="Synthetic Client 2", age=30, sex="Male", created_by_user_id=7))
            db.commit()
        for values in ({}, {"applicant_role": " "}, {"applicant_role": "Others", "applicant_role_other": " "}):
            with self.subTest(values=values):
                self.assertEqual(self.api.post("/api/cases/1/clients", json={"client_id": 2, **values}).status_code, 422)
        with self.Session() as db:
            self.assertEqual(db.query(models.CaseClient).count(), 0)
        response = self.api.post("/api/cases/1/clients", json={"client_id": 2, "applicant_role": "Defendant"})
        self.assertEqual(response.status_code, 200, response.text)
        with self.Session() as db:
            self.assertEqual(db.query(models.CaseClient).one().applicant_role, "Defendant")

    # --- transfer reports ------------------------------------------------

    def _transfer(self, **entry):
        return self.api.post("/api/case-transfers", json={
            "title": "Synthetic transfer", "report_date": "2026-12-01", "to_user_id": 8, "case_ids": [1],
            "administrative_entries": [{"section": "ADMIN 1", "row_number": 1, **entry}],
        })

    def test_transfer_entry_keeps_values_that_fit_the_record(self):
        entry = {"control_no": "C" * 100, "docket_no": "D" * 100, "status_of_case": "S" * 100, "title_of_case": "T" * 2000}
        response = self._transfer(**entry)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()["administrative_entries"][0]
        self.assertEqual({key: saved[key] for key in entry}, entry)

    def test_transfer_entry_that_is_too_long_is_refused_by_name(self):
        for field, label in (("control_no", "Control No."), ("docket_no", "Docket No."), ("status_of_case", "Status of the Case")):
            with self.subTest(field=field):
                response = self._transfer(**{field: "X" * 101})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn(label, response.json()["detail"])
        with self.Session() as db:
            self.assertEqual(db.query(models.CaseTransferReport).count(), 0)

    # --- workbook import --------------------------------------------------

    def _import(self, **client):
        response = self.api.post("/api/case-imports", json={
            "case_type": "Criminal", "source_filename": "synthetic.xlsx",
            "cases": [{
                "control_no": "SYN-2", "title": "Synthetic v. Client", "status": "Pending", "case_received": "2026-12-01",
                "location_type": "Urban", "incident_barangay": "Quezon",
                "clients": [{"client_name": "Synthetic Client", "party_represented": "Accused", "female": 1,
                             "flags_reviewed": False, **client}],
            }],
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_import_links_an_existing_client_without_reviewing_unused_indicators(self):
        result = self._import(existing_client_id=1)
        self.assertEqual((result["cases_imported"], result["existing_clients_linked"], result["failures"]), (1, 1, []))
        with self.Session() as db:
            self.assertEqual(db.query(models.ClientClassification).count(), 0)

    def test_import_of_a_new_client_still_requires_the_indicator_review(self):
        result = self._import()
        self.assertEqual(result["cases_imported"], 0)
        self.assertIn("Review the Female, Senior, and CICL indicators", result["failures"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
