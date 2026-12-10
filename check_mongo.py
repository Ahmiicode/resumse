"""
Standalone MongoDB connection diagnostic.

Run this directly (not through Flask) to see the REAL connection error,
since the web app's signup/login pages only show a generic message.

Usage:
    python check_mongo.py
"""
from __future__ import annotations

import os
import sys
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

mongo_uri = os.getenv("MONGO_URI")

print("=" * 60)
print("SkillAlign MongoDB connection check")
print("=" * 60)

if not mongo_uri:
    print("FAIL: MONGO_URI is not set.")
    print("-> Make sure it's in a file named exactly '.env' or '.env.local'")
    print("   in the SAME folder as app.py (not .env.example).")
    sys.exit(1)

# Mask the password before printing, for safety.
safe_uri = mongo_uri
if "@" in mongo_uri and "//" in mongo_uri:
    scheme, rest = mongo_uri.split("//", 1)
    creds, host_part = rest.split("@", 1)
    user = creds.split(":")[0] if ":" in creds else creds
    safe_uri = f"{scheme}//{user}:****@{host_part}"

print(f"Found MONGO_URI: {safe_uri}")

try:
    import pymongo
except ImportError:
    print("FAIL: pymongo is not installed.")
    print("-> Run: pip install -r requirements.txt")
    sys.exit(1)

if mongo_uri.startswith("mongodb+srv://"):
    try:
        import dns  # noqa: F401
    except ImportError:
        print("FAIL: dnspython is not installed (required for mongodb+srv:// URIs).")
        print("-> Run: pip install dnspython")
        sys.exit(1)

print("Attempting to connect (5 second timeout)...")

from pymongo import MongoClient
from pymongo.errors import PyMongoError

try:
    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
except PyMongoError as exc:
    print("FAIL: Could not connect to MongoDB.")
    print(f"-> Real error: {type(exc).__name__}: {exc}")
    print()
    print("Common causes:")
    print("  1. Your IP is not whitelisted in Atlas -> Network Access -> Add IP Address (or 0.0.0.0/0 for testing)")
    print("  2. Wrong username/password in the connection string")
    print("  3. Cluster is paused in Atlas")
    print("  4. No internet access / firewall blocking outbound connections")
    sys.exit(1)

db = client.get_default_database(default=os.getenv("MONGO_DB_NAME", "skillalign"))
print(f"SUCCESS: Connected! Using database: '{db.name}'")
print(f"Existing collections in '{db.name}': {db.list_collection_names()}")
print(f"Active user records: {db['users'].count_documents({})}")
print(f"Pending email verifications: {db['pending_signups'].count_documents({})}")
print()
print("NOTE: If MONGO_URI contains a database name after the host (for example /ai-chatbot),")
print("that URI database is used. MONGO_DB_NAME is only the fallback when the URI has no database.")
