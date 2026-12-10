from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from services.auth_service import get_db

DEFAULT_HISTORY_LIMIT = 5


def get_scans_collection():
    """Return the `scans` collection, indexed for fast per-user history lookups."""
    db = get_db()
    scans = db["scans"]
    scans.create_index([("userId", 1), ("analyzedAt", -1)])
    return scans


def save_scan(user_id: str, user_email: str, result: Dict[str, Any]) -> None:
    """
    Persist a resume analysis result tied to the logged-in user.

    Best-effort: failures here must never break the /api/analyze response,
    so callers should wrap this in a try/except.
    """
    scans = get_scans_collection()
    scans.insert_one(
        {
            "userId": user_id,
            "userEmail": user_email,
            "scanId": result.get("id"),
            "fileName": result.get("fileName"),
            "fileType": result.get("fileType"),
            "fileSizeBytes": result.get("fileSizeBytes"),
            "overallScore": result.get("overallScore"),
            "skillCoverage": result.get("skillCoverage"),
            "cosineSimilarity": result.get("cosineSimilarity"),
            "interpretation": result.get("interpretation"),
            "matchedSkills": result.get("matchedSkills"),
            "missingSkills": result.get("missingSkills"),
            "resumeTextPreview": (result.get("stats") or {}).get("extractedTextPreview"),
            "analyzedAt": datetime.now(timezone.utc),
        }
    )


def _serialize_scan(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "userEmail": doc.get("userEmail"),
        "fileName": doc.get("fileName"),
        "fileType": doc.get("fileType"),
        "overallScore": doc.get("overallScore"),
        "skillCoverage": doc.get("skillCoverage"),
        "cosineSimilarity": doc.get("cosineSimilarity"),
        "interpretation": doc.get("interpretation"),
        "matchedSkills": doc.get("matchedSkills") or [],
        "missingSkills": doc.get("missingSkills") or [],
        "resumeTextPreview": doc.get("resumeTextPreview"),
        "analyzedAt": doc.get("analyzedAt"),
    }


def get_user_history(user_id: str, limit: int = DEFAULT_HISTORY_LIMIT) -> List[Dict[str, Any]]:
    """Return the most recent scans for a single user, newest first."""
    scans = get_scans_collection()
    safe_limit = max(1, min(int(limit), DEFAULT_HISTORY_LIMIT))
    cursor = scans.find({"userId": user_id}).sort(
        [("analyzedAt", -1), ("_id", -1)]
    ).limit(safe_limit)
    return [_serialize_scan(doc) for doc in cursor]
