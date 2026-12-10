from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, Optional

from werkzeug.security import check_password_hash, generate_password_hash

from config import Config

RESET_TOKEN_TTL_MINUTES = 30
VERIFY_TOKEN_TTL_HOURS = 24


class AuthError(Exception):
    """Raised for user-facing signup/login validation failures."""


class EmailNotVerifiedError(AuthError):
    """Raised when login credentials are correct but the email isn't verified yet."""


@lru_cache(maxsize=1)
def _get_client():
    """Create (once) and cache the MongoDB client using MONGO_URI."""
    from pymongo import MongoClient

    return MongoClient(Config.MONGO_URI, serverSelectionTimeoutMS=5000)


def get_db():
    """Return the database selected by the MongoDB URI (or configured fallback)."""
    client = _get_client()
    return client.get_default_database(default=Config.MONGO_DB_NAME)


def get_users_collection():
    """Return the users collection, with a unique index on email."""
    users = get_db()["users"]
    users.create_index("email", unique=True)
    return users


def get_pending_signups_collection():
    """Temporary registrations; these are not active user accounts."""
    pending = get_db()["pending_signups"]
    pending.create_index("email", unique=True)
    pending.create_index("verifyTokenHash", sparse=True)
    # MongoDB automatically removes abandoned pending signups after token expiry.
    pending.create_index("verifyTokenExpiresAt", expireAfterSeconds=0)
    return pending


def _public_user(user_doc: Dict[str, Any]) -> Dict[str, Any]:
    """Strip the password hash before returning a user profile."""
    return {
        "id": str(user_doc["_id"]),
        "name": user_doc.get("name", ""),
        "email": user_doc.get("email", ""),
        "createdAt": user_doc.get("createdAt"),
        "emailVerified": bool(user_doc.get("emailVerified", False)),
    }


def _validate_signup(name: str, email: str, password: str):
    name = (name or "").strip()
    email = (email or "").strip().lower()
    password = password or ""

    if not name:
        raise AuthError("Please enter your full name.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise AuthError("Please enter a valid email address.")
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters long.")

    return name, email, password


def create_user(name: str, email: str, password: str) -> Dict[str, Any]:
    """
    Start a pending signup. The user is inserted into `users` only after the
    verification link is opened. Legacy unverified user records are reused.
    """
    name, email, password = _validate_signup(name, email, password)
    users = get_users_collection()
    existing_user = users.find_one({"email": email})

    if existing_user:
        if existing_user.get("emailVerified", False):
            raise AuthError("An account with this email already exists. Please log in instead.")

        # Compatibility for unverified accounts created by older app versions.
        users.update_one(
            {"_id": existing_user["_id"]},
            {
                "$set": {
                    "name": name,
                    "passwordHash": generate_password_hash(password),
                },
                "$unset": {
                    "verifyTokenHash": "",
                    "verifyTokenExpiresAt": "",
                },
            },
        )
        existing_user.update({
            "name": name,
            "passwordHash": generate_password_hash(password),
        })
        return _public_user(existing_user)

    pending = get_pending_signups_collection()
    pending_doc = {
        "name": name,
        "email": email,
        "passwordHash": generate_password_hash(password),
        "createdAt": datetime.now(timezone.utc),
    }

    try:
        pending.update_one(
            {"email": email},
            {
                "$set": pending_doc,
                "$unset": {
                    "verifyTokenHash": "",
                    "verifyTokenExpiresAt": "",
                },
            },
            upsert=True,
        )
    except Exception as exc:
        raise AuthError("Could not start signup. Please try again.") from exc

    # The route only needs the normalized email to send a verification link.
    return {
        "id": None,
        "name": name,
        "email": email,
        "createdAt": pending_doc["createdAt"],
        "emailVerified": False,
    }


def authenticate_user(email: str, password: str) -> Dict[str, Any]:
    """Verify email/password and return the public user profile."""
    email = (email or "").strip().lower()
    password = password or ""

    if not email or not password:
        raise AuthError("Please enter both email and password.")

    users = get_users_collection()
    user_doc = users.find_one({"email": email})

    if not user_doc or not check_password_hash(user_doc.get("passwordHash", ""), password):
        raise AuthError("Invalid email or password.")

    if not user_doc.get("emailVerified", False):
        raise EmailNotVerifiedError(
            "Please verify your email before logging in. Check your inbox for the verification link."
        )

    return _public_user(user_doc)


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    """Look up a user by Mongo ObjectId string."""
    if not user_id:
        return None

    from bson.objectid import ObjectId

    users = get_users_collection()
    try:
        user_doc = users.find_one({"_id": ObjectId(user_id)})
    except Exception:
        return None

    return _public_user(user_doc) if user_doc else None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_aware_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def create_password_reset_token(email: str) -> Optional[str]:
    """Create a one-time password reset token for an existing account."""
    email = (email or "").strip().lower()
    if not email:
        return None

    users = get_users_collection()
    user_doc = users.find_one({"email": email})
    if not user_doc:
        return None

    token = secrets.token_urlsafe(32)
    users.update_one(
        {"_id": user_doc["_id"]},
        {
            "$set": {
                "resetTokenHash": _hash_token(token),
                "resetTokenExpiresAt": datetime.now(timezone.utc)
                + timedelta(minutes=RESET_TOKEN_TTL_MINUTES),
            }
        },
    )
    return token


def verify_password_reset_token(token: str) -> Optional[Dict[str, Any]]:
    """Return the user profile if the reset token is valid and unexpired."""
    if not token:
        return None

    users = get_users_collection()
    user_doc = users.find_one({"resetTokenHash": _hash_token(token)})
    if not user_doc:
        return None

    expires_at = _as_aware_utc(user_doc.get("resetTokenExpiresAt"))
    if not expires_at or expires_at < datetime.now(timezone.utc):
        return None

    return _public_user(user_doc)


def reset_password_with_token(token: str, new_password: str) -> None:
    """
    Reset the password. A successful reset link proves access to this mailbox,
    so it also verifies legacy unverified accounts.
    """
    if len(new_password or "") < 8:
        raise AuthError("Password must be at least 8 characters long.")

    users = get_users_collection()
    user_doc = users.find_one({"resetTokenHash": _hash_token(token)})
    if not user_doc:
        raise AuthError("This reset link is invalid or has expired. Please request a new one.")

    expires_at = _as_aware_utc(user_doc.get("resetTokenExpiresAt"))
    if not expires_at or expires_at < datetime.now(timezone.utc):
        raise AuthError("This reset link is invalid or has expired. Please request a new one.")

    users.update_one(
        {"_id": user_doc["_id"]},
        {
            "$set": {
                "passwordHash": generate_password_hash(new_password),
                "emailVerified": True,
            },
            "$unset": {
                "resetTokenHash": "",
                "resetTokenExpiresAt": "",
                "verifyTokenHash": "",
                "verifyTokenExpiresAt": "",
            },
        },
    )


def create_email_verification_token(email: str) -> Optional[str]:
    """Create a verification token for a pending signup or legacy unverified user."""
    email = (email or "").strip().lower()
    if not email:
        return None

    users = get_users_collection()
    user_doc = users.find_one({"email": email})

    if user_doc:
        if user_doc.get("emailVerified", False):
            raise AuthError("This email is already verified. Please log in.")

        collection = users
        target = {"_id": user_doc["_id"]}
    else:
        collection = get_pending_signups_collection()
        pending_doc = collection.find_one({"email": email})
        if not pending_doc:
            return None
        target = {"_id": pending_doc["_id"]}

    token = secrets.token_urlsafe(32)
    collection.update_one(
        target,
        {
            "$set": {
                "verifyTokenHash": _hash_token(token),
                "verifyTokenExpiresAt": datetime.now(timezone.utc)
                + timedelta(hours=VERIFY_TOKEN_TTL_HOURS),
            }
        },
    )
    return token


def verify_email_with_token(token: str) -> Dict[str, Any]:
    """Verify a legacy user or activate a pending signup using its valid token."""
    if not token:
        raise AuthError("This verification link is invalid or has expired.")

    token_hash = _hash_token(token)
    users = get_users_collection()
    user_doc = users.find_one({"verifyTokenHash": token_hash})

    if user_doc:
        expires_at = _as_aware_utc(user_doc.get("verifyTokenExpiresAt"))
        if not expires_at or expires_at < datetime.now(timezone.utc):
            raise AuthError("This verification link is invalid or has expired. Please request a new one.")

        users.update_one(
            {"_id": user_doc["_id"]},
            {
                "$set": {"emailVerified": True},
                "$unset": {"verifyTokenHash": "", "verifyTokenExpiresAt": ""},
            },
        )
        user_doc["emailVerified"] = True
        return _public_user(user_doc)

    pending = get_pending_signups_collection()
    pending_doc = pending.find_one({"verifyTokenHash": token_hash})
    if not pending_doc:
        raise AuthError("This verification link is invalid or has expired.")

    expires_at = _as_aware_utc(pending_doc.get("verifyTokenExpiresAt"))
    if not expires_at or expires_at < datetime.now(timezone.utc):
        raise AuthError("This verification link is invalid or has expired. Please request a new one.")

    new_user = {
        "name": pending_doc.get("name", ""),
        "email": pending_doc["email"],
        "passwordHash": pending_doc["passwordHash"],
        "createdAt": pending_doc.get("createdAt", datetime.now(timezone.utc)),
        "emailVerified": True,
    }

    try:
        result = users.insert_one(new_user)
        new_user["_id"] = result.inserted_id
    except Exception:
        # If another request already activated the same email, use that record.
        existing = users.find_one({"email": pending_doc["email"]})
        if not existing:
            raise AuthError("Could not activate your account. Please try the verification link again.")
        if not existing.get("emailVerified", False):
            users.update_one(
                {"_id": existing["_id"]},
                {
                    "$set": {
                        "name": new_user["name"],
                        "passwordHash": new_user["passwordHash"],
                        "emailVerified": True,
                    }
                },
            )
            existing.update(new_user)
            new_user = existing
        else:
            new_user = existing

    pending.delete_one({"_id": pending_doc["_id"]})
    return _public_user(new_user)
