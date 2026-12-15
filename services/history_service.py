from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId

from services.auth_service import get_db

DEFAULT_HISTORY_LIMIT = 5


def get_scans_collection():
    """Return the `scans` collection, indexed for fast per-user history lookups."""
    db = get_db()
    scans = db["scans"]
    scans.create_index([("userId", 1), ("analyzedAt", -1)])
    return scans


def _prune_history(scans, user_id: str, keep: int = DEFAULT_HISTORY_LIMIT) -> None:
    """Delete everything but the `keep` newest scans of one user (oldest go first)."""
    stale = list(
        scans.find({"userId": user_id}, {"_id": 1})
        .sort([("analyzedAt", -1), ("_id", -1)])
        .skip(keep)
    )
    if stale:
        scans.delete_many({"_id": {"$in": [doc["_id"] for doc in stale]}, "userId": user_id})


def save_scan(user_id: str, user_email: str, result: Dict[str, Any]) -> None:
    """
    Persist a resume analysis result tied to the logged-in user.

    The complete analysis payload is stored under `result` so the History "View"
    button can re-open the exact original Analysis Results page. Only the user's
    5 newest scans are kept: saving a 6th removes the oldest automatically.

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
            "result": result,
            "analyzedAt": datetime.now(timezone.utc),
        }
    )
    _prune_history(scans, user_id)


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


def _to_object_id(scan_id: str) -> Optional[ObjectId]:
    try:
        return ObjectId(str(scan_id))
    except (InvalidId, TypeError):
        return None


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return value


def summarize_scan(doc: Dict[str, Any]) -> Dict[str, Any]:
    """JSON-safe summary row for the History list."""
    interpretation = doc.get("interpretation") or {}
    return {
        "id": str(doc["_id"]),
        "fileName": doc.get("fileName") or "Resume",
        "fileType": doc.get("fileType"),
        "fileSizeBytes": doc.get("fileSizeBytes"),
        "overallScore": doc.get("overallScore") or 0,
        "skillCoverage": doc.get("skillCoverage") or 0,
        "interpretationLabel": interpretation.get("label"),
        "interpretationTone": interpretation.get("tone"),
        "matchedCount": len(doc.get("matchedSkills") or []),
        "missingCount": len(doc.get("missingSkills") or []),
        "analyzedAt": _iso(doc.get("analyzedAt")),
    }


def list_user_history(user_id: str) -> List[Dict[str, Any]]:
    """Summaries of the user's saved scans (max 5), newest first."""
    scans = get_scans_collection()
    cursor = (
        scans.find({"userId": user_id})
        .sort([("analyzedAt", -1), ("_id", -1)])
        .limit(DEFAULT_HISTORY_LIMIT)
    )
    return [summarize_scan(doc) for doc in cursor]


def get_user_scan_result(user_id: str, scan_id: str) -> Optional[Dict[str, Any]]:
    """
    Return the full original analysis for one of the user's own scans, or None.

    Scoped by userId, so a user can never read someone else's record.
    """
    oid = _to_object_id(scan_id)
    if oid is None:
        return None

    doc = get_scans_collection().find_one({"_id": oid, "userId": user_id})
    if not doc:
        return None

    result = doc.get("result")
    if isinstance(result, dict):
        return result

    # Older records saved before full results were stored: rebuild what we have.
    return {
        "id": doc.get("scanId"),
        "fileName": doc.get("fileName"),
        "fileType": doc.get("fileType"),
        "fileSizeBytes": doc.get("fileSizeBytes"),
        "overallScore": doc.get("overallScore"),
        "skillCoverage": doc.get("skillCoverage"),
        "cosineSimilarity": doc.get("cosineSimilarity"),
        "interpretation": doc.get("interpretation") or {},
        "matchedSkills": doc.get("matchedSkills") or [],
        "missingSkills": doc.get("missingSkills") or [],
        "analyzedAt": _iso(doc.get("analyzedAt")),
    }


def delete_user_scan(user_id: str, scan_id: str) -> bool:
    """Permanently delete one of the user's own scans. Returns True if removed."""
    oid = _to_object_id(scan_id)
    if oid is None:
        return False
    deleted = get_scans_collection().delete_one({"_id": oid, "userId": user_id})
    return deleted.deleted_count == 1
