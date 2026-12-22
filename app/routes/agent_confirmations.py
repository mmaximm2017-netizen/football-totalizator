from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from app.routes.agent_common import (
    _response,
)


CONFIRMATION_TTL_SECONDS = 300
CONFIRMATION_MIN_AGE_SECONDS = 8
CONFIRMATION_TABLE = "agent_write_confirmations"


def _confirmation_payload_hash(action, payload):
    normalized_payload = payload
    if action in {"create_matches", "create_russian_cup_matches"} and isinstance(payload, dict):
        matches = payload.get("matches")
        if isinstance(matches, list):
            normalized_payload = dict(payload)
            normalized_payload["matches"] = sorted(
                matches,
                key=lambda item: json.dumps(
                    item,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    default=str,
                ),
            )

    canonical = json.dumps(
        {"action": action, "payload": normalized_payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _confirmation_token_hash(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _schedule_confirmation_payload(*, league, match_id, date_value, time_value):
    return {
        "league": league,
        "match_id": int(match_id),
        "date": str(date_value),
        "time": str(time_value),
    }


def _ensure_confirmation_handle_schema(cur):
    cur.execute(
        f"ALTER TABLE {CONFIRMATION_TABLE} "
        "ADD COLUMN IF NOT EXISTS confirmation_ref TEXT"
    )
    cur.execute(
        f"CREATE UNIQUE INDEX IF NOT EXISTS "
        f"uq_{CONFIRMATION_TABLE}_confirmation_ref "
        f"ON {CONFIRMATION_TABLE} (confirmation_ref) "
        "WHERE confirmation_ref IS NOT NULL"
    )


def _issue_schedule_confirmation(cur, conn, *, action, payload):
    _ensure_confirmation_handle_schema(cur)
    token = secrets.token_urlsafe(32)
    handle = "cfm_" + secrets.token_urlsafe(9)
    cur.execute(
        f"""
        INSERT INTO {CONFIRMATION_TABLE}
            (token_hash, confirmation_ref, action, payload_hash, not_before, expires_at)
        VALUES
            (%s, %s, %s, %s,
             NOW() + (%s * INTERVAL '1 second'),
             NOW() + (%s * INTERVAL '1 second'))
        RETURNING id
        """,
        (
            _confirmation_token_hash(token),
            handle,
            action,
            _confirmation_payload_hash(action, payload),
            CONFIRMATION_MIN_AGE_SECONDS,
            CONFIRMATION_TTL_SECONDS,
        ),
    )
    row = cur.fetchone()
    if not row:
        conn.rollback()
        raise RuntimeError("confirmation_insert_failed")
    confirmation_id = row[0]
    conn.commit()
    return {
        "confirmation_id": confirmation_id,
        "confirmation_handle": handle,
        "confirmation_token": token,
        "confirmation_required": True,
        "confirmation_min_age_seconds": CONFIRMATION_MIN_AGE_SECONDS,
        "confirmation_expires_in_seconds": CONFIRMATION_TTL_SECONDS,
    }


def _consume_schedule_confirmation(
    cur, *, confirmation_id=None, handle=None, token=None, action, payload
):
    if confirmation_id is None and not handle and not token:
        return _response({"ok": False, "error": "confirmation_required"}, 409)

    if confirmation_id is not None:
        try:
            lookup_value = int(confirmation_id)
        except (TypeError, ValueError):
            return _response({"ok": False, "error": "invalid_confirmation_id"}, 409)
        lookup_column = "id"
        invalid_error = "invalid_confirmation_id"
    elif handle:
        lookup_column = "confirmation_ref"
        lookup_value = str(handle)
        invalid_error = "invalid_confirmation_handle"
    else:
        lookup_column = "token_hash"
        lookup_value = _confirmation_token_hash(token)
        invalid_error = "invalid_confirmation_token"

    cur.execute(
        f"""
        SELECT action, payload_hash,
               (NOW() >= not_before) AS ready,
               (NOW() < expires_at) AS fresh,
               used_at
        FROM {CONFIRMATION_TABLE}
        WHERE {lookup_column} = %s
        FOR UPDATE
        """,
        (lookup_value,),
    )
    row = cur.fetchone()
    if not row:
        return _response({"ok": False, "error": invalid_error}, 409)

    stored_action, stored_payload_hash, ready, fresh, used_at = row
    expected_payload_hash = _confirmation_payload_hash(action, payload)

    if used_at is not None:
        return _response({"ok": False, "error": "confirmation_already_used"}, 409)
    if not fresh:
        return _response({"ok": False, "error": "confirmation_expired"}, 409)
    if not ready:
        return _response({"ok": False, "error": "confirmation_not_yet_valid"}, 409)
    if stored_action != action or not hmac.compare_digest(stored_payload_hash, expected_payload_hash):
        return _response({"ok": False, "error": "confirmation_payload_mismatch"}, 409)

    cur.execute(
        f"UPDATE {CONFIRMATION_TABLE} SET used_at = NOW() WHERE {lookup_column} = %s AND used_at IS NULL",
        (lookup_value,),
    )
    if getattr(cur, "rowcount", 1) != 1:
        return _response({"ok": False, "error": "confirmation_already_used"}, 409)
    return None


def _result_confirmation_payload(*, league, match_id, home_score, away_score):
    return {
        "league": league,
        "match_id": int(match_id),
        "home_score": int(home_score),
        "away_score": int(away_score),
    }


def _create_confirmation_payload(*, league, prepared):
    return {
        "league": league,
        "matches": [
            {
                "home_team": item["home_team"],
                "away_team": item["away_team"],
                "date": item["date"],
                "time": item["time"],
                "stage": item.get("stage") or "",
                "match_category": item.get("match_category") or league,
            }
            for item in prepared
        ],
    }
