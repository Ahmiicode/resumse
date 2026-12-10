"""
Standalone SMTP (email-sending) diagnostic.

Run this directly (not through Flask) to see the REAL reason emails
aren't sending, since the web app silently falls back to showing the
verification/reset link on screen when SMTP fails.

Usage:
    python check_smtp.py
    python check_smtp.py your-real-email@example.com   # also sends a test email
"""
from __future__ import annotations

import os
import smtplib
import sys
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv

# Resolve .env / .env.local relative to THIS script's folder, not whatever
# folder you happened to run it from.
BASE_DIR = Path(__file__).resolve().parent
env_path = BASE_DIR / ".env"
env_local_path = BASE_DIR / ".env.local"
load_dotenv(env_path)
load_dotenv(env_local_path, override=True)

print(f"Reading: {env_path} (exists: {env_path.exists()})")
print(f"Reading: {env_local_path} (exists: {env_local_path.exists()})")

if not env_local_path.exists() and not env_path.exists():
    txt_variant = BASE_DIR / ".env.local.txt"
    if txt_variant.exists():
        print()
        print("FOUND THE PROBLEM: there's a file named '.env.local.txt' here --")
        print("Notepad/Windows added a hidden '.txt' extension. Rename it to")
        print("exactly '.env.local' (turn on 'File name extensions' in File")
        print("Explorer's View tab to see and fix the real name), then re-run.")
print()

host = os.getenv("SMTP_HOST", "")
port_raw = os.getenv("SMTP_PORT", "")
username = os.getenv("SMTP_USERNAME", "")
password = os.getenv("SMTP_PASSWORD", "")
from_email = os.getenv("SMTP_FROM_EMAIL", "") or username

print("=" * 60)
print("SkillAlign SMTP (email) connection check")
print("=" * 60)

missing = [name for name, val in [
    ("SMTP_HOST", host),
    ("SMTP_PORT", port_raw),
    ("SMTP_USERNAME", username),
    ("SMTP_PASSWORD", password),
] if not val]

if missing:
    print(f"FAIL: these are not set: {', '.join(missing)}")
    print("-> Make sure they're in a file named exactly '.env' or '.env.local'")
    print("   in the SAME folder as app.py (not .env.example), using EXACTLY")
    print("   these variable names (not EMAIL_HOST/EMAIL_USER/EMAIL_PASS).")
    sys.exit(1)

try:
    port = int(port_raw)
except ValueError:
    print(f"FAIL: SMTP_PORT='{port_raw}' is not a number.")
    sys.exit(1)

print(f"SMTP_HOST     = {host}")
print(f"SMTP_PORT     = {port}")
print(f"SMTP_USERNAME = {username}")
print(f"SMTP_PASSWORD = {'*' * len(password)} ({len(password)} chars)")
print(f"SMTP_FROM     = {from_email}")
print()

try:
    if port == 465:
        print("-> Using implicit SSL (smtplib.SMTP_SSL) since port is 465...")
        server = smtplib.SMTP_SSL(host, port, timeout=10)
    else:
        print("-> Using STARTTLS (smtplib.SMTP) since port is not 465...")
        server = smtplib.SMTP(host, port, timeout=10)
        server.starttls()

    print("-> Connected. Logging in...")
    server.login(username, password)
    print("PASS: Login succeeded! Your SMTP_* credentials are correct.")

    test_to = sys.argv[1] if len(sys.argv) > 1 else None
    if test_to:
        print(f"-> Sending a real test email to {test_to} ...")
        msg = MIMEText("This is a test email from SkillAlign's check_smtp.py script.")
        msg["Subject"] = "SkillAlign SMTP test"
        msg["From"] = from_email
        msg["To"] = test_to
        server.sendmail(from_email, [test_to], msg.as_string())
        print(f"PASS: Test email sent to {test_to}. Check the inbox (and Spam folder).")
    else:
        print("(Pass an email address as an argument to also send a real test email,")
        print(" e.g. 'python check_smtp.py you@gmail.com')")

    server.quit()

except smtplib.SMTPAuthenticationError as exc:
    print(f"FAIL: Authentication failed -- wrong SMTP_USERNAME or SMTP_PASSWORD. ({exc})")
    print("-> Double check the password (some providers need an app-specific")
    print("   password instead of your normal account password).")
except (smtplib.SMTPConnectError, OSError, TimeoutError) as exc:
    print(f"FAIL: Could not connect to {host}:{port} -- {exc}")
    print("-> Check SMTP_HOST/SMTP_PORT, your internet connection, and whether")
    print("   a firewall/antivirus is blocking outgoing SMTP connections.")
except Exception as exc:
    print(f"FAIL: {type(exc).__name__}: {exc}")
