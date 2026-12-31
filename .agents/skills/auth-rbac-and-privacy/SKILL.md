---
name: auth-rbac-and-privacy
description: >-
  Work on JurisGuard authentication, Argon2/JWT/MFA, rate limiting, role and
  ownership permissions, upload validation, audit logs, local HTTPS proxy, or
  offline privacy guarantees. Use when modifying auth/MFA in backend/main.py,
  backend/auth_limits.py, backend/*_permissions.py,
  backend/upload_validation.py, backend/document_storage.py, Caddyfile,
  frontend/src/contexts/AuthContext.tsx, or security/privacy tests.
---

# Auth, RBAC, Upload Validation & Offline Privacy Workflow

## Security & Privacy Invariants

1. **Auth, MFA & Rate Limiting**:
   - Passwords use `argon2-cffi`; tokens use `python-jose`.
   - Preserve `AttemptLimiter` (`auth_attempts`, `source_attempts`) in `backend/auth_limits.py` (hashed identities, bounded memory, `429` with `Retry-After`).
   - Preserve AST-inspected top-level auth symbols in `backend/main.py` (`TokenResponse`, `MfaSetupResponse`, `MfaVerifyPayload`, `hash_password`..`admin_user`).
2. **Role & Ownership Enforcement**:
   - Enforce permission helpers in `backend/case_transfer_permissions.py`, `backend/messaging_permissions.py`, and `backend/reminder_permissions.py` rather than duplicating ad-hoc role checks in routers.
   - Keep dependency injection via `main.current_user` and `main.admin_user` so integration test overrides remain intact.
3. **Upload Safety & Local-Only Privacy**:
   - Validate file type, size, and storage paths through `backend/upload_validation.py` and `backend/document_storage.py`.
   - Keep `Caddyfile` bound to `127.0.0.1` (`https://localhost:8443`) proxying `/api/*` and `/uploads/profiles/*` to `127.0.0.1:8000`.
   - Never commit `.env` values, credentials, profile photos, or real PAO documents; never log raw tokens or legal text.

## Verification Steps

Run the security, permission, upload, and offline privacy test suites:

```powershell
.\backend\venv\Scripts\python.exe -m unittest `
  tests/backend/test_authentication.py `
  tests/backend/test_offline_privacy.py `
  tests/backend/test_upload_validation.py `
  tests/backend/test_case_transfer_permissions.py `
  tests/backend/test_private_messaging.py `
  tests/backend/test_reminder_permissions.py `
  tests/backend/test_audit_logs_pagination.py
```
