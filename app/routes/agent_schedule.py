from __future__ import annotations

from datetime import datetime
from app.services.manual_match_creation_service import ManualMatchValidationError, build_manual_deadline_utc
from app.routes.agent_common import (
    MSK,
    _audit,
    _match_json,
    _response,
)


EDITABLE_SCHEDULE_STATUSES = {"SCHEDULED", "TIMED", "POSTPONED"}


def _schedule_update_preview(cur, *, tournament_id, league, match_id, date_value, time_value):
    try:
        kickoff_utc, deadline_utc = build_manual_deadline_utc(
            date_value,
            time_value,
            reject_early_auto=True,
        )
    except (ValueError, ManualMatchValidationError) as exc:
        return None, _response({"ok": False, "error": "invalid_schedule", "details": str(exc)}, 422)

    cur.execute(
        """
        SELECT id, home_team, away_team, kickoff_time, deadline, status,
               home_score, away_score, playoff_stage_manual, match_category,
               league, tournament_id
        FROM matches
        WHERE id = %s AND tournament_id = %s AND league = %s
        """,
        (match_id, tournament_id, league),
    )
    row = cur.fetchone()
    if not row:
        return None, _response({"ok": False, "error": "match_not_found"}, 404)

    current = _match_json(row)
    if current["status"] not in EDITABLE_SCHEDULE_STATUSES:
        return None, _response({
            "ok": False,
            "error": "schedule_update_not_allowed_for_status",
            "status": current["status"],
            "allowed_statuses": sorted(EDITABLE_SCHEDULE_STATUSES),
        }, 409)

    cur.execute(
        """
        SELECT id
        FROM matches
        WHERE tournament_id = %s
          AND league = %s
          AND home_team = %s
          AND away_team = %s
          AND kickoff_time = %s
          AND id <> %s
        LIMIT 1
        """,
        (
            tournament_id,
            league,
            current["home_team"],
            current["away_team"],
            kickoff_utc,
            match_id,
        ),
    )
    duplicate = cur.fetchone()
    if duplicate:
        return None, _response({
            "ok": False,
            "error": "schedule_update_would_create_duplicate",
            "duplicate_match_id": duplicate[0],
        }, 409)

    changed = current["kickoff_time"] != kickoff_utc.isoformat()
    preview = {
        "ok": True,
        "dry_run": True,
        "changed": changed,
        "scope": league,
        "match_id": match_id,
        "home_team": current["home_team"],
        "away_team": current["away_team"],
        "status": current["status"],
        "current": {
            "kickoff_time": current["kickoff_time"],
            "kickoff_time_msk": current["kickoff_time_msk"],
            "deadline": current["deadline"],
        },
        "requested": {
            "date": date_value,
            "time": time_value,
            "kickoff_time_utc": kickoff_utc.isoformat(),
            "kickoff_time_msk": kickoff_utc.astimezone(MSK).isoformat(),
            "deadline_utc": deadline_utc.isoformat(),
            "deadline_msk": deadline_utc.astimezone(MSK).isoformat(),
        },
    }
    return preview, None


def _apply_schedule_update(cur, conn, *, tournament_id, league, match_id, date_value, time_value, audit_action):
    preview, error = _schedule_update_preview(
        cur,
        tournament_id=tournament_id,
        league=league,
        match_id=match_id,
        date_value=date_value,
        time_value=time_value,
    )
    if error:
        return error

    if not preview["changed"]:
        conn.rollback()
        return _response({
            "ok": True,
            "changed": False,
            "scope": league,
            "match_id": match_id,
            "message": "schedule_already_matches",
            "match": preview,
        })

    kickoff_utc = datetime.fromisoformat(preview["requested"]["kickoff_time_utc"])
    deadline_utc = datetime.fromisoformat(preview["requested"]["deadline_utc"])

    cur.execute(
        """
        UPDATE matches
        SET kickoff_time = %s,
            deadline = %s
        WHERE id = %s
          AND tournament_id = %s
          AND league = %s
          AND status IN ('SCHEDULED', 'TIMED', 'POSTPONED')
        """,
        (kickoff_utc, deadline_utc, match_id, tournament_id, league),
    )
    if getattr(cur, "rowcount", 1) == 0:
        conn.rollback()
        return _response({"ok": False, "error": "schedule_update_conflict"}, 409)

    conn.commit()
    _audit(
        audit_action,
        details={
            "match_id": match_id,
            "teams": [preview["home_team"], preview["away_team"]],
            "before": preview["current"],
            "after": preview["requested"],
        },
    )
    return _response({
        "ok": True,
        "changed": True,
        "scope": league,
        "match_id": match_id,
        "home_team": preview["home_team"],
        "away_team": preview["away_team"],
        "before": preview["current"],
        "after": preview["requested"],
        "points_recalculated": False,
    })
