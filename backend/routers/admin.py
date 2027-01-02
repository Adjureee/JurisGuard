import json
import secrets

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from sqlalchemy.orm import Session, joinedload

import models
from routers.transfers import return_transfers_waiting_for, transferable_cases
from schemas import ApprovalUpdatePayload, ResolveClientOwnerPayload

# Without characters that are easily mistaken for each other when read aloud or copied by hand.
TEMPORARY_PASSWORD_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_temporary_password() -> str:
    return "-".join("".join(secrets.choice(TEMPORARY_PASSWORD_LETTERS) for _ in range(4)) for _ in range(3))


def register_admin_routes(
    app: FastAPI,
    *,
    admin_user,
    get_db,
    hash_password,
    is_admin,
    user_to_admin,
    user_to_details,
    write_audit,
) -> None:
    def account_details(db: Session, user: models.User) -> dict:
        return {**user_to_details(user), "open_case_count": transferable_cases(db, user.user_id).count()}

    def lock_accounts(db: Session, user_id: int, admin: models.User) -> models.User:
        """Lock both rows, so two administrators cannot suspend each other at the same moment."""
        people = {
            person.user_id: person
            for person in db.query(models.User)
            .filter(models.User.user_id.in_({user_id, admin.user_id}))
            .order_by(models.User.user_id)
            .populate_existing()
            .with_for_update(key_share=True)
            .all()
        }
        if user_id not in people:
            raise HTTPException(status_code=404, detail="User not found")
        if people[admin.user_id].approval_status != "approved":
            raise HTTPException(status_code=403, detail="Your account can no longer make this change")
        return people[user_id]

    @app.get("/api/admin/clients/unresolved-owners")
    def list_unresolved_client_owners(
        response: Response,
        _: models.User = Depends(admin_user),
        db: Session = Depends(get_db),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        return [
            {
                "client_id": client.client_id,
                "name": client.name,
                "created_at": client.created_at,
                "interviewers": [
                    {"user_id": person.user_id, "full_name": person.full_name}
                    for person in db.query(models.User)
                    .filter(
                        models.User.user_id.in_(
                            {i.interviewer_id for i in client.intakes if i.interviewer_id is not None}
                        )
                    )
                    .order_by(models.User.user_id)
                    .all()
                ],
                "case_ids": sorted(case.case_id for case in client.cases),
            }
            for client in db.query(models.Client)
            .filter(models.Client.created_by_user_id.is_(None), models.Client.deleted_at.is_(None))
            .order_by(models.Client.client_id)
            .all()
        ]

    @app.get("/api/admin/clients/owner-candidates")
    def list_client_owner_candidates(
        response: Response,
        _: models.User = Depends(admin_user),
        db: Session = Depends(get_db),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        return [
            {"user_id": person.user_id, "full_name": person.full_name, "email": person.email}
            for person in db.query(models.User)
            .join(models.Role)
            .filter(
                models.User.is_active.is_(True),
                models.User.approval_status == "approved",
            )
            .order_by(models.User.user_id)
            .all()
            if not is_admin(person)
        ]

    @app.post("/api/admin/clients/{client_id}/resolve-owner")
    def resolve_client_owner(
        client_id: int,
        payload: ResolveClientOwnerPayload,
        request: Request,
        admin: models.User = Depends(admin_user),
        db: Session = Depends(get_db),
    ):
        reason = payload.reason.strip()
        evidence = payload.evidence_reference.strip()
        if not (10 <= len(reason) <= 1000) or not (3 <= len(evidence) <= 500):
            raise HTTPException(
                status_code=422,
                detail="Provide a reason (10–1000 characters) and trusted evidence reference (3–500 characters)",
            )
        # PostgreSQL row lock serializes competing resolutions. Audit and owner change
        # commit together; a stale second request returns 409 without an audit entry.
        try:
            client = (
                db.query(models.Client)
                .filter(models.Client.client_id == client_id)
                .with_for_update()
                .first()
            )
            if not client or client.deleted_at is not None:
                raise HTTPException(status_code=404, detail="Client not found")
            if client.created_by_user_id is not None:
                raise HTTPException(status_code=409, detail="Owner already resolved; reload the investigation")
            owner = db.get(models.User, payload.owner_user_id)
            if not owner or not owner.is_active or owner.approval_status != "approved" or is_admin(owner):
                raise HTTPException(status_code=422, detail="Select an active approved staff owner")
            previous_owner = client.created_by_user_id
            client.created_by_user_id = owner.user_id
            write_audit(
                db,
                admin.user_id,
                "Resolve Client Owner",
                "client",
                json.dumps(
                    {
                        "previous_owner_user_id": previous_owner,
                        "new_owner_user_id": owner.user_id,
                        "reason": reason,
                        "evidence_reference": evidence,
                    },
                    ensure_ascii=False,
                ),
                str(client_id),
                request,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        return {
            "client_id": client_id,
            "previous_owner_user_id": previous_owner,
            "owner_user_id": owner.user_id,
        }

    @app.get("/api/admin/verification")
    def list_applicants(
        approval_status: str | None = None,
        _: models.User = Depends(admin_user),
        db: Session = Depends(get_db),
    ):
        query = db.query(models.User).options(joinedload(models.User.role)).order_by(models.User.created_at.desc())
        if approval_status:
            query = query.filter(models.User.approval_status == approval_status)
        return [user_to_admin(user) for user in query.all()]

    @app.get("/api/admin/users/{user_id}")
    def get_applicant(user_id: int, _: models.User = Depends(admin_user), db: Session = Depends(get_db)):
        user = db.get(models.User, user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return account_details(db, user)

    @app.patch("/api/admin/users/{user_id}/approval")
    def update_applicant_approval(
        user_id: int,
        payload: ApprovalUpdatePayload,
        request: Request,
        current: models.User = Depends(admin_user),
        db: Session = Depends(get_db),
    ):
        user = lock_accounts(db, user_id, current)
        previous_status = user.approval_status
        if user.user_id == current.user_id and payload.approval_status != "approved":
            raise HTTPException(status_code=400, detail="Administrators cannot revoke their own account approval")
        user.approval_status = payload.approval_status
        action = "Update Approval"
        subject = "registration for"
        if payload.approval_status == "suspended":
            action, subject = "Suspended Account", "the account of"
            return_transfers_waiting_for(db, user, current, is_admin, write_audit, request)
        elif payload.approval_status == "approved" and previous_status == "suspended":
            action, subject = "Restored Account", "the suspended account of"
        elif payload.approval_status == "approved":
            action = "Approved Registration"
        elif payload.approval_status == "rejected":
            action = "Rejected Registration"
        write_audit(
            db,
            current.user_id,
            action,
            "user",
            f"{current.full_name or current.email or current.username} {payload.approval_status} {subject} {user.full_name or user.email or user.username}",
            str(user.user_id),
            request,
        )
        db.commit()
        db.refresh(user)
        return account_details(db, user)

    @app.post("/api/admin/users/{user_id}/reset-password")
    def reset_password(
        user_id: int,
        request: Request,
        response: Response,
        current: models.User = Depends(admin_user),
        db: Session = Depends(get_db),
    ):
        if user_id == current.user_id:
            raise HTTPException(status_code=400, detail="Another administrator must reset your password")
        user = lock_accounts(db, user_id, current)
        if user.approval_status != "approved" or not user.is_active:
            raise HTTPException(status_code=409, detail="Only an approved account can have its password reset")
        temporary_password = new_temporary_password()
        user.password_hash = hash_password(temporary_password)
        user.must_change_password = True
        write_audit(
            db,
            current.user_id,
            "Reset Password",
            "user",
            f"{current.full_name or current.email or current.username} reset the password of {user.full_name or user.email or user.username}",
            str(user.user_id),
            request,
        )
        db.commit()
        # Shown to the administrator once. Only its hash is stored.
        response.headers["Cache-Control"] = "private, no-store"
        return {"temporary_password": temporary_password}
