from __future__ import annotations

import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import Config


class EmailError(Exception):
    """Raised when an email could not be sent."""


def is_email_configured() -> bool:
    """True once SMTP_HOST/USERNAME/PASSWORD are set in .env (or .env.local)."""
    return bool(Config.SMTP_HOST and Config.SMTP_USERNAME and Config.SMTP_PASSWORD)


def send_password_reset_email(to_email: str, reset_url: str) -> None:
    """Send a password-reset email via SMTP (e.g. Gmail). Raises EmailError on failure."""
    if not is_email_configured():
        raise EmailError("SMTP is not configured (SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD missing).")

    text_body = (
        "We received a request to reset your SkillAlign password.\n\n"
        f"Reset your password here (valid for 30 minutes):\n{reset_url}\n\n"
        "If you didn't request this, you can safely ignore this email."
    )
    html_body = f"""
    <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto;">
      <h2 style="color:#5421D6;">Reset your SkillAlign password</h2>
      <p>We received a request to reset your password. This link is valid for 30 minutes.</p>
      <p>
        <a href="{reset_url}"
           style="display:inline-block;padding:12px 24px;background:#5421D6;color:#fff;
                  border-radius:8px;text-decoration:none;font-weight:bold;">
          Reset Password
        </a>
      </p>
      <p style="color:#666;font-size:13px;">If you didn't request this, you can safely ignore this email.</p>
    </div>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Reset your SkillAlign password"
    msg["From"] = Config.SMTP_FROM_EMAIL or Config.SMTP_USERNAME
    msg["To"] = to_email
    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    _send(msg, to_email)


def send_verification_email(to_email: str, verify_url: str) -> None:
    """Send an email-verification link. Raises EmailError on failure."""
    if not is_email_configured():
        raise EmailError("SMTP is not configured (SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD missing).")

    text_body = (
        "Welcome to SkillAlign! Please verify your email address to activate your account.\n\n"
        f"Verify your email here (valid for 24 hours):\n{verify_url}\n\n"
        "If you didn't create this account, you can safely ignore this email."
    )
    html_body = f"""
    <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto;">
      <h2 style="color:#5421D6;">Verify your email</h2>
      <p>Welcome to SkillAlign! Please confirm your email address to activate your account. This link is valid for 24 hours.</p>
      <p>
        <a href="{verify_url}"
           style="display:inline-block;padding:12px 24px;background:#5421D6;color:#fff;
                  border-radius:8px;text-decoration:none;font-weight:bold;">
          Verify Email
        </a>
      </p>
      <p style="color:#666;font-size:13px;">If you didn't create this account, you can safely ignore this email.</p>
    </div>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Verify your SkillAlign email"
    msg["From"] = Config.SMTP_FROM_EMAIL or Config.SMTP_USERNAME
    msg["To"] = to_email
    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    _send(msg, to_email)


def _send(msg: MIMEMultipart, to_email: str) -> None:
    try:
        if Config.SMTP_PORT == 465:
            # Port 465 uses implicit TLS (common with Hostinger mailboxes).
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                Config.SMTP_HOST,
                Config.SMTP_PORT,
                timeout=20,
                context=context,
            ) as server:
                server.ehlo()
                server.login(Config.SMTP_USERNAME.strip(), Config.SMTP_PASSWORD.strip())
                server.send_message(msg, from_addr=msg["From"], to_addrs=[to_email])
        else:
            # Port 587 normally uses STARTTLS (Gmail and many other providers).
            with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20) as server:
                server.ehlo()
                if Config.SMTP_USE_TLS:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                server.login(Config.SMTP_USERNAME.strip(), Config.SMTP_PASSWORD.strip())
                server.send_message(msg, from_addr=msg["From"], to_addrs=[to_email])
    except Exception as exc:
        # Keep the provider's SMTP response in server logs so authentication,
        # DNS, TLS, and sender-policy failures can be diagnosed accurately.
        raise EmailError(f"SMTP delivery failed ({type(exc).__name__}): {exc}") from exc
