"""Case edit, transfer and import routes on an in-memory database with synthetic rows only."""

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import FastAPI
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
        common = {
            "current_user": lambda: SimpleNamespace(
                user_id=7, full_name="Synthetic Staff 7", email="", username="", role=SimpleNamespace(role_name="staff")
            ),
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
            ensure_case_access=lambda record, user: record,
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

    def test_deliberate_status_changes_and_plain_edits_still_save(self):
        self.assertEqual(self._edit("Pending", expected_status="Pending").status_code, 200)
        self.assertEqual(self._edit("Pending").status_code, 200)
        self.assertEqual(self._edit("Terminated", expected_status="Pending").status_code, 200)
        self.assertEqual(self._edit("Terminated", expected_status="Terminated").status_code, 200)
        self.assertEqual(self._case()[:2], ("Terminated", True))
        self.assertEqual(self._edit("Pending", expected_status="Terminated").status_code, 200)
        self.assertEqual(self._case(), ("Pending", False, None, "Synthetic correction"))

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
