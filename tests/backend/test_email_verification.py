"""Registration needs a one-time code sent to the address. Real functions, no network or database."""
import ast
import os
import re
import unittest
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import MagicMock, Mock, patch

from fastapi import HTTPException

import email_verification
import models
from auth_limits import AttemptLimiter
from email_verification import EmailCodes, send_code, send_registration_code, verification_required
from schemas import RegisterPayload, RegistrationEmailPayload

EMAIL = "synthetic@example.test"
MAIN = Path(__file__).resolve().parents[2] / "backend/main.py"


class EmailCodeTests(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]
        self.codes = EmailCodes(clock=lambda: self.now[0])

    def refused(self, email, code):
        with self.assertRaises(HTTPException) as error:
            self.codes.redeem(email, code)
        self.assertEqual(error.exception.status_code, 400)

    def test_right_code_works_once_and_only_for_its_email(self):
        code = self.codes.issue(EMAIL)
        self.assertRegex(code, r"^\d{6}$")
        self.refused("other@example.test", code)
        self.codes.redeem(EMAIL, f" {code} ")
        self.refused(EMAIL, code)

    def test_code_expires_after_ten_minutes(self):
        code = self.codes.issue(EMAIL)
        self.now[0] += 600
        self.refused(EMAIL, code)

    def test_five_wrong_tries_cancel_the_code(self):
        code = self.codes.issue(EMAIL)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.refused(EMAIL, wrong)
        self.refused(EMAIL, code)

    def test_missing_code_is_refused(self):
        self.codes.issue(EMAIL)
        self.refused(EMAIL, None)

    def test_resend_waits_a_minute_then_replaces_the_old_code(self):
        with patch.object(email_verification.secrets, "randbelow", side_effect=[1, 2]):
            first = self.codes.issue(EMAIL)
            with self.assertRaises(HTTPException) as error:
                self.codes.issue(EMAIL)
            self.assertEqual(error.exception.status_code, 429)
            self.assertEqual(error.exception.headers["Retry-After"], "60")
            self.now[0] += 60
            second = self.codes.issue(EMAIL)
        self.refused(EMAIL, first)
        self.codes.redeem(EMAIL, second)

    def test_plain_codes_are_not_kept(self):
        code = self.codes.issue(EMAIL)
        self.assertNotIn(code, repr(self.codes.entries))


class SendCodeTests(unittest.TestCase):
    settings = {"SMTP_HOST": "mail.example.test", "SMTP_PORT": "587", "SMTP_USERNAME": "office@example.test",
                "SMTP_PASSWORD": "synthetic-mail-password", "SMTP_FROM": ""}

    def test_connection_is_encrypted_before_the_password_is_sent(self):
        with patch.dict(os.environ, self.settings), patch.object(email_verification.smtplib, "SMTP") as smtp:
            server = MagicMock()
            smtp.return_value = server
            server.__enter__.return_value = server
            send_code(EMAIL, "123456")
        steps = [call[0] for call in server.method_calls if call[0] in {"starttls", "login", "send_message"}]
        self.assertEqual(steps, ["starttls", "login", "send_message"])
        message = server.send_message.call_args.args[0]
        self.assertEqual(message["To"], EMAIL)
        self.assertIn("123456", message.get_content())

    def test_missing_mail_settings_close_registration(self):
        with patch.dict(os.environ, {**self.settings, "SMTP_HOST": ""}):
            with self.assertRaises(HTTPException) as error:
                send_code(EMAIL, "123456")
        self.assertEqual(error.exception.status_code, 503)

    def test_failed_send_hides_the_reason_and_frees_the_address(self):
        codes = EmailCodes()
        with patch.dict(os.environ, self.settings), \
                patch.object(email_verification, "email_codes", codes), \
                patch.object(email_verification, "code_sends_per_email", AttemptLimiter(5, 3600)), \
                patch.object(email_verification, "code_sends_per_source", AttemptLimiter(20, 3600)), \
                patch.object(email_verification.smtplib, "SMTP", side_effect=OSError("secret-host refused")), \
                self.assertLogs("email_verification", "WARNING") as logs:
            with self.assertRaises(HTTPException) as error:
                send_registration_code(EMAIL, "127.0.0.1")
        self.assertEqual(error.exception.status_code, 502)
        self.assertNotIn("secret-host", error.exception.detail + "".join(logs.output))
        self.assertEqual(codes.entries, {})

    def test_verification_is_on_unless_turned_off_on_purpose(self):
        for value, expected in (("", True), ("true", True), ("typo", True), ("false", False), ("0", False)):
            with self.subTest(value=value), patch.dict(os.environ, {"REQUIRE_EMAIL_VERIFICATION": value}):
                self.assertIs(verification_required(), expected)
        with patch.dict(os.environ):
            os.environ.pop("REQUIRE_EMAIL_VERIFICATION", None)
            self.assertTrue(verification_required())


class RegistrationRouteTests(unittest.TestCase):
    def setUp(self):
        names = {"registration_email", "registered_user", "refuse_taken_email", "request_registration_code", "register"}
        nodes = [n for n in ast.parse(MAIN.read_text(encoding="utf-8")).body
                 if isinstance(n, ast.FunctionDef) and n.name in names]
        for node in nodes:
            node.decorator_list = []
            node.returns = None
            node.args.defaults = []
            for arg in node.args.args:
                arg.annotation = None
        self.existing, self.user_count, self.required = None, 1, True
        self.codes, self.sent = EmailCodes(), []
        self.ns = dict(
            re=re, os=os, HTTPException=HTTPException, models=models, text=lambda s: s, CODE_MINUTES=10,
            auth_attempts=Mock(), source_attempts=Mock(), write_audit=Mock(), email_codes=self.codes,
            send_registration_code=lambda email, source: self.sent.append((email, self.codes.issue(email))),
            verification_required=lambda: self.required, _validate_employee_id_path=lambda raw: raw,
            role_id=lambda db, name: 2, hash_password=lambda raw: "hash", make_username=lambda email: "synthetic",
        )
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "backend/main.py", "exec"), self.ns)
        self.ns["registered_user"] = lambda db, email: self.existing
        self.db = Mock()
        self.db.query.return_value.count.side_effect = lambda: self.user_count
        self.request = S(client=S(host="127.0.0.1"))

    def ask(self, email=EMAIL):
        return self.ns["request_registration_code"](RegistrationEmailPayload(email=email), self.request, self.db)

    def register(self, code=None):
        payload = RegisterPayload(full_name="Synthetic Staff", email=EMAIL, password="synthetic-password",
                                  employee_id_path="synthetic", email_code=code)
        return self.ns["register"](payload, self.request, self.db)

    def test_no_account_is_created_without_the_emailed_code(self):
        self.ask()
        for code in (None, "", "12345"):
            with self.subTest(code=code), self.assertRaises(HTTPException) as error:
                self.register(code)
            self.assertEqual(error.exception.status_code, 400)
        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_emailed_code_creates_one_pending_account(self):
        self.assertTrue(self.ask()["code_required"])
        code = self.sent[0][1]
        self.assertIn("approval", self.register(code)["message"])
        user = self.db.add.call_args.args[0]
        self.assertEqual((user.email, user.approval_status), (EMAIL, "pending"))
        with self.assertRaises(HTTPException):
            self.register(code)
        self.assertEqual(self.db.add.call_count, 1)

    def test_resubmitting_a_rejected_registration_also_needs_a_code(self):
        self.existing = S(user_id=4, approval_status="rejected", last_login_at=None)
        with self.assertRaises(HTTPException):
            self.register()
        self.assertEqual(self.existing.approval_status, "rejected")
        self.ask()
        self.register(self.sent[0][1])
        self.assertEqual(self.existing.approval_status, "pending")

    def test_taken_addresses_get_no_email(self):
        for status in ("pending", "under_review", "approved", "suspended"):
            self.existing = S(approval_status=status, last_login_at=None)
            with self.subTest(status=status), self.assertRaises(HTTPException) as error:
                self.ask()
            self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(self.sent, [])

    def test_one_request_cannot_reach_several_inboxes(self):
        for email in ("a@x.test,b@y.test", "a@x.test;b@y.test", "a@x.test b@y.test", "<a@x.test>", "a@x", "a@x.test\nBcc:b@y.test"):
            with self.subTest(email=email), self.assertRaises(HTTPException) as error:
                self.ask(email)
            self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(self.sent, [])

    def test_first_administrator_uses_the_bootstrap_key_instead(self):
        self.user_count = 0
        with patch.dict(os.environ, {"ADMIN_BOOTSTRAP_KEY": ""}), self.assertRaises(HTTPException) as error:
            self.register()
        self.assertEqual(error.exception.status_code, 503)
        self.assertIn("bootstrap", error.exception.detail)

    def test_office_without_email_can_turn_it_off(self):
        self.required = False
        self.assertFalse(self.ask()["code_required"])
        self.assertEqual(self.sent, [])
        self.register()
        self.db.add.assert_called_once()


if __name__ == "__main__":
    unittest.main()
