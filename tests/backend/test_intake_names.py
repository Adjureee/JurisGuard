"""Opposing party, name warnings and the clients list, through the real app on synthetic in-memory rows."""

import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
os.environ.setdefault("SECRET_KEY", "s" * 40)

import models  # noqa: E402
from name_check import name_words, names_match, split_names  # noqa: E402

# Importing the app prepares the configured database; these tests never touch it.
with (
    patch("database.engine"),
    patch("models.Base.metadata.create_all"),
    patch("bootstrap.ensure_schema_compatibility"),
    patch("bootstrap.seed_roles"),
    patch("bootstrap.seed_calendar_holidays"),
):
    import main

ADMIN, ANA, BEN, GONE = 1, 7, 8, 9


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kw):
    return "JSON"


def match(first, second):
    return names_match(name_words(first), name_words(second))


class NameComparisonTests(unittest.TestCase):
    def test_the_same_name_written_differently_matches(self):
        for other in ("DELA CRUZ, JUAN", "Juan S. Dela Cruz", "Juan de la Cruz", "  juan   dela-cruz ", "Juán Dela Cruz",
                      "Juan Santos Dela Cruz"):
            self.assertTrue(match("Juan Dela Cruz", other), other)
        self.assertTrue(match("Niña D'Souza", "NINA DSOUZA"))

    def test_different_people_do_not_match(self):
        for other in ("Juan", "Dela Cruz", "Pedro Dela Cruz", "Juana Dela Cruz", "", None, "---"):
            self.assertFalse(match("Juan Dela Cruz", other), other)
        self.assertFalse(match("Juan Cruz Jr.", "Juan Cruz Sr."))
        self.assertFalse(match("", ""))

    def test_several_opposing_parties_are_split(self):
        self.assertEqual(split_names("Juan Cruz; Maria Reyes ;\n Acme Trading;"), ["Juan Cruz", "Maria Reyes", "Acme Trading"])
        self.assertEqual(split_names("Dela Cruz, Juan"), ["Dela Cruz, Juan"])
        self.assertEqual(split_names(None), [])


class IntakeNameTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        event.listen(self.engine, "connect", lambda connection, _record: connection.create_function(
            "pg_advisory_xact_lock", 1, lambda _key: None))
        models.Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session() as db:
            roles = {"admin": models.Role(role_id=1, role_name="admin"), "staff": models.Role(role_id=2, role_name="staff")}
            for number, name, role, status in ((ADMIN, "Synthetic Admin", "admin", "approved"), (ANA, "Synthetic Ana", "staff", "approved"),
                                               (BEN, "Synthetic Ben", "staff", "approved"), (GONE, "Synthetic Gone", "staff", "suspended")):
                db.add(models.User(user_id=number, role=roles[role], username=f"synthetic{number}", password_hash="unused",
                                   email=f"synthetic{number}@example.test", full_name=name, approval_status=status, is_active=True))
            for number, name, owner in ((1, "Juan Dela Cruz", ANA), (2, "Maria Reyes", BEN), (3, "Carlo Gone", GONE), (4, "Lito Walkin", ANA)):
                db.add(models.Client(client_id=number, name=name, age=30, sex="Male", created_by_user_id=owner))
                db.add(models.ClientDetails(client_id=number, address="Synthetic address", contact_no="00000000000"))
                db.add(models.ClientClassification(client_id=number))
            for number, client, owner, opponent in ((1, 1, ANA, "Pedro Santos"), (2, 2, BEN, "Lito Walkin; Acme Trading"), (3, 3, GONE, "Not provided")):
                db.add(models.IntakeRecord(intake_id=number, client_id=client, interviewer_id=owner, control_no=f"{number}", form_date=datetime(2026, 11, 1)))
                db.add(models.AdverseParty(intake_id=number, name=opponent))
                db.add(models.Case(case_id=number, intake_id=number, client_id=client, case_type="Criminal", title_of_case="Synthetic",
                                   status_of_case="Pending", is_terminated=False))
            db.commit()
        self.actor = ANA

        def get_db():
            with self.Session() as db:
                yield db

        def current_user():
            with self.Session() as db:
                user = db.get(models.User, self.actor)
                user.role  # load before the session closes
                return user

        main.app.dependency_overrides.update({main.get_db: get_db, main.current_user: current_user})
        self.addCleanup(main.app.dependency_overrides.clear)
        self.api = TestClient(main.app)

    def check(self, **payload):
        response = self.api.post("/api/clients/name-check", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return [(item["kind"], item["name"], item["yours"], item["handled_by"]) for item in response.json()["matches"]]

    def save(self, adverse, case=None, **cases):
        body = {"client_id": 4, "client_ids": [4], "case_type": "Civil", "representative": {}, "adverse_party": adverse,
                "intake_record": {"control_no": "77", "form_date": "2027-01-03", "applicant_role": "Plaintiff"},
                "cases": {"status_of_case": "Pending", "last_action_taken": "Synthetic", **cases}}
        response = self.api.patch(f"/api/cases/{case}", json=body) if case else self.api.post("/api/cases/", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_a_colleagues_client_is_named_only_by_who_handles_it(self):
        self.assertEqual(self.check(new_client="REYES, Maria"), [("duplicate_client", "REYES, Maria", False, ["Synthetic Ben"])])
        body = self.api.post("/api/clients/name-check", json={"new_client": "Maria Reyes"}).json()["matches"][0]
        self.assertEqual(set(body), {"kind", "name", "yours", "handled_by"})

    def test_an_own_duplicate_says_it_is_yours(self):
        self.assertEqual(self.check(new_client="Juan Dela Cruz"), [("duplicate_client", "Juan Dela Cruz", True, [])])

    def test_conflicts_are_found_in_both_directions(self):
        self.assertEqual(self.check(opposing_party="Nobody Known; Maria Reyes"), [("opposing_is_client", "Maria Reyes", False, ["Synthetic Ben"])])
        self.assertEqual(self.check(client_ids=[4]), [("client_is_opposing", "Lito Walkin", False, ["Synthetic Ben"])])
        self.assertEqual(self.check(new_client="Pedro Santos"), [("client_is_opposing", "Pedro Santos", True, [])])

    def test_no_match_and_an_unknown_opponent_stay_quiet(self):
        self.assertEqual(self.check(new_client="Somebody New", opposing_party="Another Person"), [])
        self.assertEqual(self.check(new_client="Not Provided"), [])
        self.assertEqual(self.check(), [])
        with self.Session() as db:
            self.assertEqual(db.query(models.AuditLog).filter_by(action="Name Check").count(), 0)

    def test_listing_more_clients_does_not_take_more_queries(self):
        statements = []
        event.listen(self.Session.kw["bind"], "before_cursor_execute", lambda *args: statements.append(args[2]))

        def load():
            statements.clear()
            response = self.api.get("/api/clients/")
            self.assertEqual(response.status_code, 200, response.text)
            return response.json(), len(statements)

        self.actor = ADMIN
        before, queries = load()
        with self.Session() as db:
            for number in range(50, 70):
                db.add(models.Client(client_id=number, name=f"Synthetic {number}", age=70, sex="Female", created_by_user_id=ANA))
                db.add(models.ClientDetails(client_id=number, address=f"Synthetic address {number}", contact_no="00000000000"))
                db.add(models.ClientClassification(client_id=number))
            db.commit()
        after, more_queries = load()
        self.assertEqual(len(after), len(before) + 20)
        added = next(item for item in after if item["client_id"] == "69")
        self.assertEqual(added["client_details"]["address"], "Synthetic address 69")
        self.assertEqual(more_queries, queries)

    def test_a_suspended_handler_is_not_named(self):
        self.assertEqual(self.check(new_client="Carlo Gone"), [("duplicate_client", "Carlo Gone", False, [])])

    def test_a_colleagues_client_cannot_be_looked_up_by_id(self):
        self.assertEqual(self.api.post("/api/clients/name-check", json={"client_ids": [2]}).status_code, 403)

    def test_the_opposing_party_is_saved_changed_kept_and_cleared(self):
        party = {"role": "Defendant/Respondent/Accused", "name": "Rosa Opponent", "address": "Synthetic street"}
        saved = self.save(party)
        case = saved["case_id"]
        self.assertEqual(saved["adverse_party"], party)
        changed = {**party, "role": "Oppositor/Others", "name": "Rosa O. Opponent"}
        self.assertEqual(self.save(changed, case)["adverse_party"], changed)
        self.assertEqual(self.save({}, case)["adverse_party"], changed)
        blank = {"role": "", "name": "", "address": ""}
        self.assertEqual(self.save(blank, case)["adverse_party"], blank)
        with self.Session() as db:
            self.assertEqual(db.query(models.AdverseParty).filter_by(name="Not provided").count(), 2)

    def test_a_case_without_an_opposing_party_adds_no_row(self):
        self.save({"role": "", "name": " ", "address": ""})
        with self.Session() as db:
            self.assertEqual(db.query(models.AdverseParty).count(), 3)

    def test_case_number_and_court_can_wait(self):
        saved = self.save({}, case_no="", court_body="")
        self.assertEqual((saved["cases"]["case_no"], saved["cases"]["court_body"]), ("", ""))

    def clients(self, **params):
        response = self.api.get("/api/clients/paged", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return {item["name"]: (item["criminal_cases"], item["civil_cases"], item["has_case"]) for item in response.json()["items"]}

    def test_the_clients_list_shows_only_reachable_clients_and_cases(self):
        self.assertEqual(self.clients(), {"Juan Dela Cruz": (1, 0, True), "Lito Walkin": (0, 0, False)})
        self.assertEqual(self.clients(without_case=True), {"Lito Walkin": (0, 0, False)})
        self.assertEqual(self.clients(search="reyes"), {})
        self.assertEqual(self.clients(search="dela"), {"Juan Dela Cruz": (1, 0, True)})
        self.assertEqual(self.clients(search="4"), {"Lito Walkin": (0, 0, False)})
        self.assertEqual(self.clients(search="%"), {})
        self.assertEqual(self.clients(search="09171234567"), {})
        self.actor = ADMIN
        self.assertEqual(len(self.clients()), 4)

    def test_a_case_moved_to_a_colleague_is_not_shown_as_no_case(self):
        with self.Session() as db:
            db.get(models.IntakeRecord, 1).interviewer_id = BEN
            db.commit()
        self.assertEqual(self.clients(search="Juan"), {"Juan Dela Cruz": (0, 0, True)})
        self.assertEqual(self.clients(without_case=True), {"Lito Walkin": (0, 0, False)})

    def test_pages_do_not_repeat_or_skip_clients(self):
        self.actor = ADMIN
        pages = [self.api.get("/api/clients/paged", params={"page": page, "page_size": 3}).json() for page in (1, 2)]
        names = [item["name"] for page in pages for item in page["items"]]
        self.assertEqual((pages[0]["total"], len(names), len(set(names))), (4, 4, 4))


if __name__ == "__main__":
    unittest.main()
