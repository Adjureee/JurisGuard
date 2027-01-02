"""One-time email codes that prove a registrant can read the address they typed.

Codes live in this process only, like auth_limits: a restart cancels codes that
were not used yet, and a multi-worker deployment would need a shared store.
"""
import hashlib
import hmac
import logging
import os
import secrets
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage

from fastapi import HTTPException

from auth_limits import AttemptLimiter

logger = logging.getLogger(__name__)

CODE_MINUTES = 10
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Without these caps the public form could be used to flood someone's inbox.
code_sends_per_email = AttemptLimiter(attempts=5, window=3600)
code_sends_per_source = AttemptLimiter(attempts=20, window=3600)


class EmailCodes:
    def __init__(self, ttl=CODE_MINUTES * 60, cooldown=60, tries=5, capacity=10000, clock=time.monotonic):
        self.ttl, self.cooldown, self.tries, self.capacity = ttl, cooldown, tries, capacity
        self.clock = clock
        self.key = secrets.token_bytes(32)
        self.entries = {}
        self.lock = threading.Lock()

    def _digest(self, email, code):
        return hmac.new(self.key, f"{email}\n{code}".encode("utf-8"), hashlib.sha256).digest()

    def issue(self, email):
        """Return a new code for this email. It replaces any earlier one."""
        with self.lock:
            now = self.clock()
            self.entries = {k: v for k, v in self.entries.items() if v["expires"] > now}
            current = self.entries.get(email)
            if current and now - current["sent"] < self.cooldown:
                wait = max(1, int(self.cooldown - (now - current["sent"])))
                raise HTTPException(
                    429, f"A code was just sent. Wait {wait} seconds before asking for another.",
                    headers={"Retry-After": str(wait)},
                )
            if current is None and len(self.entries) >= self.capacity:
                raise HTTPException(429, "Too many registrations right now. Please try again later.")
            code = f"{secrets.randbelow(1_000_000):06d}"
            self.entries[email] = {
                "digest": self._digest(email, code), "sent": now, "expires": now + self.ttl, "left": self.tries,
            }
            return code

    def discard(self, email):
        with self.lock:
            self.entries.pop(email, None)

    def redeem(self, email, code):
        """Accept the right code once. Anything else raises 400."""
        with self.lock:
            entry = self.entries.get(email)
            if entry is None or entry["expires"] <= self.clock() or entry["left"] <= 0:
                raise HTTPException(400, "This code has expired or was not requested. Ask for a new code.")
            if not hmac.compare_digest(entry["digest"], self._digest(email, (code or "").strip())):
                entry["left"] -= 1
                raise HTTPException(400, "That code is not correct. Check the latest email and try again.")
            del self.entries[email]


email_codes = EmailCodes()


def verification_required():
    """On unless an office without outgoing email turns it off on purpose."""
    return os.getenv("REQUIRE_EMAIL_VERIFICATION", "true").strip().lower() not in {"false", "0", "no"}


def send_code(email, code):
    host = os.getenv("SMTP_HOST", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM", "").strip() or username
    if not host or not sender:
        raise HTTPException(503, "Registration is closed because email verification is not set up. Contact the administrator.")

    message = EmailMessage()
    message["Subject"] = "Your JurisGuard verification code"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"Your JurisGuard verification code is {code}\n\n"
        f"Type it on the registration page within {CODE_MINUTES} minutes.\n"
        "An administrator still has to approve your account after this.\n\n"
        "If you did not ask for this code, ignore this email.\n"
    )
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=15)
        with server:
            # Codes and the mailbox password never cross a network unencrypted.
            if port != 465 and host not in LOOPBACK_HOSTS:
                server.starttls(context=ssl.create_default_context())
            if username:
                server.login(username, password)
            server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as error:
        # The reason can name the mailbox or server, so it stays in the server log.
        logger.warning("Verification email could not be sent: %s", type(error).__name__)
        raise HTTPException(502, "The verification email could not be sent. Check the address and try again.") from None


def send_registration_code(email, source):
    code_sends_per_source.consume(source)
    code_sends_per_email.consume(email)
    code = email_codes.issue(email)
    try:
        send_code(email, code)
    except HTTPException:
        email_codes.discard(email)
        raise
