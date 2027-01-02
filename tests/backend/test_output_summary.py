"""Work totals and open-case counts through the real dashboard routes on synthetic SQLite rows."""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from routers.dashboard import register_dashboard_routes


class OutputSummaryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        for model in (models.Role, models.User, models.Client, models.ClientDetails, models.IntakeRecord,
                      models.Case, models.CaseClient, models.Document):
            model.__table__.create(self.engine, checkfirst=True)
        self.sessions = sessionmaker(bind=self.engine)
        self.user = SimpleNamespace(user_id=7, admin=True)
        today = datetime.now().replace(hour=0, minute=0, second=1, microsecond=0)
        with self.sessions() as db:
            for client_id in (1, 2, 3):
                db.add(models.Client(client_id=client_id, name=f"SYNTHETIC {client_id}"))
                db.add(models.ClientDetails(client_id=client_id, address="Gredu Panabo" if client_id < 3 else "Brgy Central Mati City"))
            rows = [  # case, client, filed, status, closed flag
                (1, 1, today, "Pending", False),
                (2, 1, today - timedelta(days=1), "Terminated", False),
                (3, 3, today - timedelta(days=400), "Pending", True),
                (4, 3, today + timedelta(days=5), "Pending", None),
            ]
            for case_id, client_id, filed, status, closed in rows:
                db.add(models.IntakeRecord(intake_id=case_id, client_id=client_id, interviewer_id=7, form_date=filed))
                db.add(models.Case(case_id=case_id, intake_id=case_id, client_id=client_id, title_of_case="SYNTHETIC",
                                   status_of_case=status, is_terminated=closed))
            # Two co-accused at one address share case 1.
            db.add_all([models.CaseClient(case_id=1, client_id=1), models.CaseClient(case_id=1, client_id=2)])
            for document_id, owner, status, when in ((1, 7, "COMPLETED", today), (2, 8, "COMPLETED", today),
                                                     (3, 7, "FAILED", today), (4, 7, "COMPLETED", today - timedelta(days=400))):
                db.add(models.Document(document_id=document_id, document_type="intake_form", uploaded_by=owner,
                                       encrypted_file_path="synthetic", ocr_status=status, uploaded_at=when))
            db.commit()

        def get_db():
            with self.sessions() as db:
                yield db

        def scoped_cases(db, user):
            query = db.query(models.Case).outerjoin(models.IntakeRecord)
            return query if user.admin else query.filter(models.IntakeRecord.interviewer_id == user.user_id)

        clients = lambda db, *_a: db.query(models.Client)
        app = FastAPI()
        register_dashboard_routes(
            app, current_user=lambda: self.user, get_db=get_db, is_admin=lambda user: user.admin,
            scoped_client_query=clients, scoped_case_query=scoped_cases,
            case_date_column=lambda: func.coalesce(models.IntakeRecord.form_date, models.Case.last_updated),
            apply_case_date_filters=lambda query, *_a: query, analytics_client_query=clients,
            parse_date=lambda _v: None, normalize_case_status=str, get_case_payload=dict, get_client_payload=dict,
            barangay_centroids={"Gredu": (7.29, 125.67)}, panabo_center={"lat": 7.3, "lng": 125.68},
        )
        self.client = TestClient(app)

    def tearDown(self):
        self.engine.dispose()

    def test_counts_by_day_week_and_month(self):
        data = self.client.get("/api/dashboard/output-summary").json()
        self.assertEqual(data["today"], {"applications": 1, "documents": 2})
        self.assertEqual(len(data["daily"]), 7)
        self.assertEqual([row["applications"] for row in data["daily"][-2:]], [1, 1])
        self.assertEqual(data["daily"][-1]["documents"], 2)
        # Old and future-dated rows never count.
        self.assertLessEqual(data["month"]["applications"], 2)
        self.assertGreaterEqual(data["month"]["applications"], data["today"]["applications"])
        self.assertEqual(data["month"]["documents"], 2)

    def test_staff_see_only_their_own_scans_and_cases(self):
        self.user = SimpleNamespace(user_id=7, admin=False)
        self.assertEqual(self.client.get("/api/dashboard/output-summary").json()["today"], {"applications": 1, "documents": 1})
        self.user = SimpleNamespace(user_id=9, admin=False)
        self.assertEqual(self.client.get("/api/dashboard/output-summary").json()["month"], {"applications": 0, "documents": 0})

    def test_map_counts_open_cases_once_per_place(self):
        places = {row["barangay"]: row for row in self.client.get("/api/dashboard/heatmap").json()["barangays"]}
        self.assertEqual((places["Gredu"]["total_cases"], places["Gredu"]["active_cases"]), (2, 1))
        self.assertEqual(places["Gredu"]["active_case_ids"], [1])
        # Case 3 is closed by its flag; case 4 has no flag yet and is open.
        self.assertEqual(places["Brgy Central Mati City"]["active_case_ids"], [4])


if __name__ == "__main__":
    unittest.main()
