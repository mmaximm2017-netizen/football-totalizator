"""Authenticated RPL and Russian Cup agent endpoints."""
from __future__ import annotations

import hmac
import logging
import os
from datetime import datetime
from functools import wraps
from flask import Blueprint, jsonify, request
from app.db import close_db, get_db
from app.models.scoring import has_valid_finished_score
from app.services.manual_match_creation_service import ManualMatchCreateData, ManualMatchValidationError, create_manual_match
from app.services.rpl_admin_service import get_rpl_tournament
from app.services.rpl_team_catalog import RPL_CANONICAL_TEAMS, match_rpl_team
from app.services.russian_cup_admin_service import get_russian_cup_tournament
from app.services.russian_cup_team_catalog import RUSSIAN_CUP_CANONICAL_TEAMS, match_russian_cup_team
from app.services.scoring_recalculation_service import recalc_match_points
from app.routes.agent_common import (
    MSK,
    _audit,
    _match_json,
    _response,
    audit_logger,
)
from app.routes.agent_confirmations import (
    CONFIRMATION_MIN_AGE_SECONDS,
    _consume_schedule_confirmation,
    _create_confirmation_payload,
    _issue_schedule_confirmation,
    _result_confirmation_payload,
    _schedule_confirmation_payload,
)
from app.routes.agent_batches import (
    _find_matches,
    _find_rcup_matches,
    _normalize_batch_item,
    _normalize_rcup_batch_item,
    _prepare_batch,
    _prepare_rcup_batch,
    _reconcile_candidate_batch,
)
from app.routes.agent_schedule import (
    _apply_schedule_update,
    _schedule_update_preview,
)
from app.routes.agent_activity import (
    _activity_time_json,
    _collect_admin_attention,
    _get_visible_participants,
    _match_identity,
)
from app.routes.agent_schema import (
    _openapi_spec,
)


logger = logging.getLogger(__name__)


agent_api_bp = Blueprint("agent_api", __name__, url_prefix="/api/agent/v1")


MAX_MATCH_LIST = 200


def _configured_token():
    return (os.getenv("TOTISH_AGENT_TOKEN") or "").strip()


def _provided_token():
    header = request.headers.get("Authorization") or ""
    if not header.startswith("Bearer "):
        return ""
    return header[7:].strip()


def _token_is_valid():
    expected = _configured_token()
    provided = _provided_token()
    return bool(expected and provided and hmac.compare_digest(expected, provided))


def agent_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not _configured_token():
            logger.error("Agent API disabled: TOTISH_AGENT_TOKEN is not configured")
            return _response({"ok": False, "error": "agent_api_disabled"}, 503)
        if not _token_is_valid():
            auth_header = request.headers.get("Authorization") or ""
            scheme = auth_header.split(" ", 1)[0] if auth_header else ""
            token_len = len(auth_header.split(" ", 1)[1].strip()) if " " in auth_header else 0
            audit_logger.warning(
                "agent_request_denied method=%s path=%s remote=%s auth_present=%s scheme=%s token_len=%s",
                request.method,
                request.path,
                request.remote_addr,
                bool(auth_header),
                scheme,
                token_len,
            )
            return _response({"ok": False, "error": "unauthorized"}, 401)
        return view(*args, **kwargs)

    return wrapped


def _require_json_object():
    if not request.is_json:
        return None, _response({"ok": False, "error": "json_required"}, 415)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None, _response({"ok": False, "error": "invalid_json_object"}, 400)
    return payload, None


def _preview_result_change(cur, *, tournament_id, league, match_id, home_score, away_score):
    if not has_valid_finished_score("FINISHED", home_score, away_score):
        return None, _response({"ok": False, "error": "invalid_score"}, 422)
    cur.execute(
        """
        SELECT id, home_team, away_team, status, home_score, away_score
        FROM matches
        WHERE id = %s AND tournament_id = %s AND league = %s
        """,
        (match_id, tournament_id, league),
    )
    row = cur.fetchone()
    if not row:
        return None, _response({"ok": False, "error": "match_not_found"}, 404)
    previous = {"status": row[3], "home_score": row[4], "away_score": row[5]}
    if row[4] is not None or row[5] is not None:
        if row[4] == home_score and row[5] == away_score and row[3] == "FINISHED":
            return {
                "ok": True, "dry_run": True, "changed": False,
                "match_id": match_id, "home_team": row[1], "away_team": row[2],
                "current": previous,
                "requested": {"status": "FINISHED", "home_score": home_score, "away_score": away_score},
                "confirmation_required": False,
            }, None
        return None, _response(
            {"ok": False, "error": "existing_result_requires_manual_review", "current": previous}, 409
        )
    return {
        "ok": True, "dry_run": True, "changed": True,
        "match_id": match_id, "home_team": row[1], "away_team": row[2],
        "current": previous,
        "requested": {"status": "FINISHED", "home_score": home_score, "away_score": away_score},
    }, None


def _rpl_or_error(cur):
    tournament = get_rpl_tournament(cur)
    if not tournament:
        return None, _response({"ok": False, "error": "rpl_tournament_not_found"}, 404)
    return tournament, None


def _rcup_or_error(cur):
    tournament = get_russian_cup_tournament(cur)
    if not tournament:
        return None, _response({"ok": False, "error": "russian_cup_tournament_not_found"}, 404)
    return tournament, None


@agent_api_bp.after_request
def _agent_no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@agent_api_bp.get("/openapi.json")
def openapi_schema():
    response = jsonify(_openapi_spec())
    response.headers["Cache-Control"] = "public, max-age=300"
    return response


@agent_api_bp.get("/health")
@agent_required
def health():
    return _response({"ok": True, "service": "totish-agent-api", "version": 2})


@agent_api_bp.get("/capabilities")
@agent_required
def capabilities():
    return _response({
        "ok": True,
        "version": 2,
        "scope": "rpl",
        "scopes": ["rpl", "rcup"],
        "russian_cup": {
            "read": ["get_teams", "get_matches", "get_upcoming_matches", "get_recent_matches", "find_match"],
            "write": ["preview_matches", "create_matches", "set_match_result"],
        },
        "read": [
            "get_teams",
            "get_matches",
            "get_upcoming_matches",
            "get_recent_matches",
            "find_match",
        ],
        "write": ["preview_matches", "create_matches", "set_match_result"],
        "forbidden": [
            "delete_match", "delete_prediction", "edit_user",
            "edit_points_directly", "arbitrary_sql",
            "overwrite_existing_different_result",
        ],
        "safety": {
            "preview_before_create": True,
            "explicit_confirmation_before_write": True,
            "schedule_confirmation_token_required": True,
            "schedule_confirmation_token_single_use": True,
            "schedule_confirmation_min_age_seconds": CONFIRMATION_MIN_AGE_SECONDS,
            "result_confirmation_token_required": True,
            "result_confirmation_token_single_use": True,
            "result_confirmation_min_age_seconds": CONFIRMATION_MIN_AGE_SECONDS,
            "create_confirmation_token_required": True,
            "create_confirmation_token_single_use": True,
            "create_confirmation_min_age_seconds": CONFIRMATION_MIN_AGE_SECONDS,
            "confirmation_handle_v2": True,
            "confirmation_handle_preferred": True,
            "confirmation_id_v3": True,
            "confirmation_id_preferred": True,
            "existing_different_result_requires_manual_review": True,
        },
    })


@agent_api_bp.get("/tournaments")
@agent_required
def tournaments():
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, name, is_active, start_date, end_date
            FROM tournaments
            ORDER BY id DESC
            """
        )
        rows = cur.fetchall()
        return _response({
            "ok": True,
            "tournaments": [
                {
                    "id": row[0],
                    "name": row[1],
                    "is_active": bool(row[2]),
                    "start_date": row[3],
                    "end_date": row[4],
                }
                for row in rows
            ],
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/teams")
@agent_required
def teams():
    tournament = (request.args.get("tournament") or "rpl").strip().lower()
    if tournament != "rpl":
        return _response({"ok": False, "error": "unsupported_tournament"}, 400)
    return _response({
        "ok": True,
        "tournament": "rpl",
        "teams": list(RPL_CANONICAL_TEAMS),
    })


def _read_limit(default=20, maximum=100):
    try:
        return min(max(int(request.args.get("limit", default)), 1), maximum), None
    except (TypeError, ValueError):
        return None, _response({"ok": False, "error": "invalid_limit"}, 400)


@agent_api_bp.get("/matches/upcoming")
@agent_required
def upcoming_matches():
    limit, error = _read_limit()
    if error:
        return error

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error

        cur.execute(
            """
            SELECT id, home_team, away_team, kickoff_time, deadline, status,
                   home_score, away_score, playoff_stage_manual, match_category,
                   league, tournament_id
            FROM matches
            WHERE tournament_id = %s
              AND league = 'rpl'
              AND kickoff_time >= NOW()
            ORDER BY kickoff_time ASC, id ASC
            LIMIT %s
            """,
            (tournament["id"], limit),
        )
        rows = cur.fetchall()
        return _response({
            "ok": True,
            "kind": "upcoming",
            "tournament": tournament,
            "count": len(rows),
            "matches": [_match_json(row) for row in rows],
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/matches/recent")
@agent_required
def recent_matches():
    limit, error = _read_limit()
    if error:
        return error

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error

        cur.execute(
            """
            SELECT id, home_team, away_team, kickoff_time, deadline, status,
                   home_score, away_score, playoff_stage_manual, match_category,
                   league, tournament_id
            FROM matches
            WHERE tournament_id = %s
              AND league = 'rpl'
              AND status = 'FINISHED'
              AND kickoff_time <= NOW()
            ORDER BY kickoff_time DESC, id DESC
            LIMIT %s
            """,
            (tournament["id"], limit),
        )
        rows = cur.fetchall()
        return _response({
            "ok": True,
            "kind": "recent",
            "tournament": tournament,
            "count": len(rows),
            "matches": [_match_json(row) for row in rows],
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/matches/find")
@agent_required
def find_match():
    home_raw = (request.args.get("home_team") or "").strip()
    away_raw = (request.args.get("away_team") or "").strip()
    date_filter = (request.args.get("date") or "").strip()

    if not home_raw or not away_raw:
        return _response({"ok": False, "error": "home_team_and_away_team_required"}, 400)

    home_team, home_status = match_rpl_team(home_raw)
    away_team, away_status = match_rpl_team(away_raw)
    if home_status != "ready" or not home_team:
        return _response({"ok": False, "error": "unknown_home_team", "value": home_raw}, 422)
    if away_status != "ready" or not away_team:
        return _response({"ok": False, "error": "unknown_away_team", "value": away_raw}, 422)
    if home_team == away_team:
        return _response({"ok": False, "error": "teams_must_differ"}, 422)

    if date_filter:
        try:
            datetime.strptime(date_filter, "%Y-%m-%d")
        except ValueError:
            return _response({"ok": False, "error": "invalid_date"}, 400)

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error
        found = _find_matches(cur, tournament["id"], home_team, away_team, date_filter)
        return _response({
            "ok": True,
            "query": {"home_team": home_team, "away_team": away_team, "date": date_filter or None},
            "count": len(found),
            "matches": found,
            "unique": len(found) == 1,
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/matches")
@agent_required
def matches():
    status = (request.args.get("status") or "").strip().upper()
    date_filter = (request.args.get("date") or "").strip()
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), MAX_MATCH_LIST)
    except (TypeError, ValueError):
        return _response({"ok": False, "error": "invalid_limit"}, 400)

    if date_filter:
        try:
            datetime.strptime(date_filter, "%Y-%m-%d")
        except ValueError:
            return _response({"ok": False, "error": "invalid_date"}, 400)

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error

        clauses = ["tournament_id = %s", "league = 'rpl'"]
        params = [tournament["id"]]
        if status:
            clauses.append("status = %s")
            params.append(status)
        if date_filter:
            clauses.append("(kickoff_time AT TIME ZONE 'Europe/Moscow')::date = %s::date")
            params.append(date_filter)

        params.append(limit)
        cur.execute(
            f"""
            SELECT id, home_team, away_team, kickoff_time, deadline, status,
                   home_score, away_score, playoff_stage_manual, match_category,
                   league, tournament_id
            FROM matches
            WHERE {' AND '.join(clauses)}
            ORDER BY kickoff_time NULLS LAST, id
            LIMIT %s
            """,
            tuple(params),
        )
        return _response({
            "ok": True,
            "tournament": tournament,
            "matches": [_match_json(row) for row in cur.fetchall()],
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/matches/preview")
@agent_required
def preview_matches():
    payload, error = _require_json_object()
    if error:
        return error

    raw_matches = payload.get("matches")
    if not isinstance(raw_matches, list) or not raw_matches:
        return _response(
            {"ok": False, "dry_run": True, "ready_count": 0, "error_count": 1,
             "matches": [], "errors": ["Поле matches должно быть непустым массивом"]},
            422,
        )

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error
        prepared, errors = _prepare_batch(cur, tournament["id"], raw_matches)
        result = {
            "ok": not errors,
            "dry_run": True,
            "ready_count": len(prepared),
            "error_count": len(errors),
            "matches": prepared,
            "errors": errors,
        }
        if not errors and prepared:
            result.update(_issue_schedule_confirmation(
                cur,
                conn,
                action="create_matches",
                payload=_create_confirmation_payload(
                    league="rpl",
                    prepared=prepared,
                ),
            ))
        else:
            result["confirmation_required"] = False
        _audit(
            "preview_matches",
            status="success" if not errors else "rejected",
            details={"ready_count": len(prepared), "error_count": len(errors)},
        )
        return _response(result, 200 if not errors else 422)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/matches")
@agent_required
def create_matches():
    payload, error = _require_json_object()
    if error:
        return error

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error

        prepared, errors = _prepare_batch(cur, tournament["id"], payload.get("matches"))
        if errors:
            conn.rollback()
            _audit("create_matches", status="rejected", details={"errors": errors})
            return _response(
                {"ok": False, "created_count": 0, "errors": errors},
                422,
            )

        confirmation_error = _consume_schedule_confirmation(
            cur,
            confirmation_id=payload.get("confirmation_id"),
            handle=payload.get("confirmation_handle"),
            token=payload.get("confirmation_token"),
            action="create_matches",
            payload=_create_confirmation_payload(
                league="rpl",
                prepared=prepared,
            ),
        )
        if confirmation_error:
            conn.rollback()
            return confirmation_error

        created = []
        for item in prepared:
            match_id = create_manual_match(
                cur,
                ManualMatchCreateData(
                    tournament_id=tournament["id"],
                    league="rpl",
                    home_team=item["home_team"],
                    away_team=item["away_team"],
                    match_date=item["date"],
                    match_time=item["time"],
                    status="SCHEDULED",
                    stage=item["stage"],
                    match_category="rpl",
                    reject_early_auto_deadline=True,
                ),
            )
            created.append({
                "id": match_id,
                "home_team": item["home_team"],
                "away_team": item["away_team"],
                "date": item["date"],
                "time": item["time"],
                "stage": item["stage"],
            })

        conn.commit()
        _audit("create_matches", details={"created": created})
        return _response({
            "ok": True,
            "created_count": len(created),
            "matches": created,
        }, 201)
    except ManualMatchValidationError as exc:
        conn.rollback()
        _audit("create_matches", status="rejected", details={"error": str(exc)})
        return _response({"ok": False, "error": str(exc)}, 422)
    except Exception:
        conn.rollback()
        logger.exception("Agent API create_matches failed")
        _audit("create_matches", status="error")
        return _response({"ok": False, "error": "internal_error"}, 500)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/matches/<int:match_id>/result/preview")
@agent_required
def preview_rpl_match_result(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    try:
        home_score = int(payload.get("home_score"))
        away_score = int(payload.get("away_score"))
    except (TypeError, ValueError):
        return _response({"ok": False, "error": "invalid_score"}, 422)
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error
        preview, error = _preview_result_change(
            cur, tournament_id=tournament["id"], league="rpl",
            match_id=match_id, home_score=home_score, away_score=away_score,
        )
        if error:
            return error
        if preview["changed"]:
            preview.update(_issue_schedule_confirmation(
                cur, conn, action="set_match_result",
                payload=_result_confirmation_payload(
                    league="rpl", match_id=match_id,
                    home_score=home_score, away_score=away_score,
                ),
            ))
        return _response(preview)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/matches/<int:match_id>/result")
@agent_required
def set_match_result(match_id):
    payload, error = _require_json_object()
    if error:
        return error

    try:
        home_score = int(payload.get("home_score"))
        away_score = int(payload.get("away_score"))
    except (TypeError, ValueError):
        return _response({"ok": False, "error": "invalid_score"}, 422)

    if not has_valid_finished_score("FINISHED", home_score, away_score):
        return _response({"ok": False, "error": "invalid_score"}, 422)

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error

        confirmation_error = _consume_schedule_confirmation(
            cur,
            confirmation_id=payload.get("confirmation_id"),
            handle=payload.get("confirmation_handle"),
            token=payload.get("confirmation_token"),
            action="set_match_result",
            payload=_result_confirmation_payload(
                league="rpl", match_id=match_id,
                home_score=home_score, away_score=away_score,
            ),
        )
        if confirmation_error:
            conn.rollback()
            return confirmation_error

        cur.execute(
            """
            SELECT id, home_team, away_team, status, home_score, away_score
            FROM matches
            WHERE id = %s
              AND tournament_id = %s
              AND league = 'rpl'
            FOR UPDATE
            """,
            (match_id, tournament["id"]),
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            return _response({"ok": False, "error": "match_not_found"}, 404)

        previous = {
            "status": row[3],
            "home_score": row[4],
            "away_score": row[5],
        }
        if row[4] is not None or row[5] is not None:
            if row[4] == home_score and row[5] == away_score and row[3] == "FINISHED":
                conn.rollback()
                return _response({
                    "ok": True,
                    "changed": False,
                    "match_id": match_id,
                    "home_score": home_score,
                    "away_score": away_score,
                })
            conn.rollback()
            _audit(
                "set_match_result",
                status="rejected",
                details={
                    "match_id": match_id,
                    "reason": "existing_result_requires_manual_review",
                    "previous": previous,
                    "requested": [home_score, away_score],
                },
            )
            return _response({
                "ok": False,
                "error": "existing_result_requires_manual_review",
                "current": previous,
            }, 409)

        cur.execute(
            """
            UPDATE matches
            SET home_score = %s,
                away_score = %s,
                status = 'FINISHED',
                manual_result_override = 1
            WHERE id = %s
              AND tournament_id = %s
              AND league = 'rpl'
            """,
            (home_score, away_score, match_id, tournament["id"]),
        )
        recalc_match_points(
            match_id,
            tournament_id=tournament["id"],
            conn=conn,
            cur=cur,
        )
        conn.commit()
        _audit(
            "set_match_result",
            details={
                "match_id": match_id,
                "teams": [row[1], row[2]],
                "previous": previous,
                "new": {
                    "status": "FINISHED",
                    "home_score": home_score,
                    "away_score": away_score,
                },
            },
        )
        return _response({
            "ok": True,
            "changed": True,
            "match_id": match_id,
            "home_team": row[1],
            "away_team": row[2],
            "home_score": home_score,
            "away_score": away_score,
            "points_recalculated": True,
        })
    except Exception:
        conn.rollback()
        logger.exception("Agent API set_match_result failed match_id=%s", match_id)
        _audit("set_match_result", status="error", details={"match_id": match_id})
        return _response({"ok": False, "error": "internal_error"}, 500)
    finally:
        close_db(conn, cur)

# ---------------------------------------------------------------------------
# Russian Cup agent actions
# ---------------------------------------------------------------------------

@agent_api_bp.get("/russian-cup/teams")
@agent_required
def russian_cup_teams():
    return _response({"ok": True, "tournament": "rcup", "teams": list(RUSSIAN_CUP_CANONICAL_TEAMS)})


@agent_api_bp.get("/russian-cup/matches/upcoming")
@agent_required
def upcoming_russian_cup_matches():
    limit, error = _read_limit()
    if error:
        return error
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        cur.execute(
            """
            SELECT id, home_team, away_team, kickoff_time, deadline, status,
                   home_score, away_score, playoff_stage_manual, match_category,
                   league, tournament_id
            FROM matches
            WHERE tournament_id = %s AND league = 'rcup' AND kickoff_time >= NOW()
            ORDER BY kickoff_time ASC, id ASC
            LIMIT %s
            """,
            (tournament["id"], limit),
        )
        rows = cur.fetchall()
        return _response({"ok": True, "kind": "upcoming", "scope": "rcup", "tournament": tournament, "count": len(rows), "matches": [_match_json(row) for row in rows]})
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/russian-cup/matches/recent")
@agent_required
def recent_russian_cup_matches():
    limit, error = _read_limit()
    if error:
        return error
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        cur.execute(
            """
            SELECT id, home_team, away_team, kickoff_time, deadline, status,
                   home_score, away_score, playoff_stage_manual, match_category,
                   league, tournament_id
            FROM matches
            WHERE tournament_id = %s AND league = 'rcup'
              AND status = 'FINISHED' AND kickoff_time <= NOW()
            ORDER BY kickoff_time DESC, id DESC
            LIMIT %s
            """,
            (tournament["id"], limit),
        )
        rows = cur.fetchall()
        return _response({"ok": True, "kind": "recent", "scope": "rcup", "tournament": tournament, "count": len(rows), "matches": [_match_json(row) for row in rows]})
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/russian-cup/matches/find")
@agent_required
def find_russian_cup_match():
    home_raw = (request.args.get("home_team") or "").strip()
    away_raw = (request.args.get("away_team") or "").strip()
    date_filter = (request.args.get("date") or "").strip()
    if not home_raw or not away_raw:
        return _response({"ok": False, "error": "home_team_and_away_team_required"}, 400)
    home_team, home_status = match_russian_cup_team(home_raw)
    away_team, away_status = match_russian_cup_team(away_raw)
    if home_status != "ready" or not home_team:
        return _response({"ok": False, "error": "unknown_home_team", "value": home_raw}, 422)
    if away_status != "ready" or not away_team:
        return _response({"ok": False, "error": "unknown_away_team", "value": away_raw}, 422)
    if home_team == away_team:
        return _response({"ok": False, "error": "teams_must_differ"}, 422)
    if date_filter:
        try:
            datetime.strptime(date_filter, "%Y-%m-%d")
        except ValueError:
            return _response({"ok": False, "error": "invalid_date"}, 400)
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        found = _find_rcup_matches(cur, tournament["id"], home_team, away_team, date_filter)
        return _response({"ok": True, "scope": "rcup", "query": {"home_team": home_team, "away_team": away_team, "date": date_filter or None}, "count": len(found), "matches": found, "unique": len(found) == 1})
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/russian-cup/matches")
@agent_required
def russian_cup_matches():
    status = (request.args.get("status") or "").strip().upper()
    date_filter = (request.args.get("date") or "").strip()
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), MAX_MATCH_LIST)
    except (TypeError, ValueError):
        return _response({"ok": False, "error": "invalid_limit"}, 400)
    if date_filter:
        try:
            datetime.strptime(date_filter, "%Y-%m-%d")
        except ValueError:
            return _response({"ok": False, "error": "invalid_date"}, 400)
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        clauses = ["tournament_id = %s", "league = 'rcup'"]
        params = [tournament["id"]]
        if status:
            clauses.append("status = %s")
            params.append(status)
        if date_filter:
            clauses.append("(kickoff_time AT TIME ZONE 'Europe/Moscow')::date = %s::date")
            params.append(date_filter)
        params.append(limit)
        cur.execute(
            f"""
            SELECT id, home_team, away_team, kickoff_time, deadline, status,
                   home_score, away_score, playoff_stage_manual, match_category,
                   league, tournament_id
            FROM matches
            WHERE {' AND '.join(clauses)}
            ORDER BY kickoff_time NULLS LAST, id
            LIMIT %s
            """,
            tuple(params),
        )
        rows = cur.fetchall()
        return _response({"ok": True, "scope": "rcup", "tournament": tournament, "count": len(rows), "matches": [_match_json(row) for row in rows]})
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches/preview")
@agent_required
def preview_russian_cup_matches():
    payload, error = _require_json_object()
    if error:
        return error
    raw_matches = payload.get("matches")
    if not isinstance(raw_matches, list) or not raw_matches:
        return _response({"ok": False, "dry_run": True, "scope": "rcup", "ready_count": 0, "error_count": 1, "matches": [], "errors": ["Поле matches должно быть непустым массивом"]}, 422)
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        prepared, errors = _prepare_rcup_batch(cur, tournament["id"], raw_matches)
        result = {"ok": not errors, "dry_run": True, "scope": "rcup", "ready_count": len(prepared), "error_count": len(errors), "matches": prepared, "errors": errors}
        if not errors and prepared:
            result.update(_issue_schedule_confirmation(
                cur,
                conn,
                action="create_russian_cup_matches",
                payload=_create_confirmation_payload(
                    league="rcup",
                    prepared=prepared,
                ),
            ))
        else:
            result["confirmation_required"] = False
        _audit("preview_russian_cup_matches", status="success" if not errors else "rejected", details={"ready_count": len(prepared), "error_count": len(errors)})
        return _response(result, 200 if not errors else 422)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches")
@agent_required
def create_russian_cup_matches():
    payload, error = _require_json_object()
    if error:
        return error
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        prepared, errors = _prepare_rcup_batch(cur, tournament["id"], payload.get("matches"))
        if errors:
            conn.rollback()
            _audit("create_russian_cup_matches", status="rejected", details={"errors": errors})
            return _response({"ok": False, "scope": "rcup", "created_count": 0, "errors": errors}, 422)

        confirmation_error = _consume_schedule_confirmation(
            cur,
            confirmation_id=payload.get("confirmation_id"),
            handle=payload.get("confirmation_handle"),
            token=payload.get("confirmation_token"),
            action="create_russian_cup_matches",
            payload=_create_confirmation_payload(
                league="rcup",
                prepared=prepared,
            ),
        )
        if confirmation_error:
            conn.rollback()
            return confirmation_error

        created = []
        for item in prepared:
            match_id = create_manual_match(
                cur,
                ManualMatchCreateData(
                    tournament_id=tournament["id"], league="rcup",
                    home_team=item["home_team"], away_team=item["away_team"],
                    match_date=item["date"], match_time=item["time"],
                    status="SCHEDULED", stage=item["stage"],
                    match_category="russian_cup", reject_early_auto_deadline=True,
                ),
            )
            created.append({"id": match_id, "home_team": item["home_team"], "away_team": item["away_team"], "date": item["date"], "time": item["time"], "stage": item["stage"]})
        conn.commit()
        _audit("create_russian_cup_matches", details={"created": created})
        return _response({"ok": True, "scope": "rcup", "created_count": len(created), "matches": created}, 201)
    except ManualMatchValidationError as exc:
        conn.rollback()
        _audit("create_russian_cup_matches", status="rejected", details={"error": str(exc)})
        return _response({"ok": False, "scope": "rcup", "error": str(exc)}, 422)
    except Exception:
        conn.rollback()
        logger.exception("Agent API create_russian_cup_matches failed")
        _audit("create_russian_cup_matches", status="error")
        return _response({"ok": False, "scope": "rcup", "error": "internal_error"}, 500)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches/<int:match_id>/result/preview")
@agent_required
def preview_russian_cup_match_result(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    try:
        home_score = int(payload.get("home_score"))
        away_score = int(payload.get("away_score"))
    except (TypeError, ValueError):
        return _response({"ok": False, "error": "invalid_score"}, 422)
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        preview, error = _preview_result_change(
            cur, tournament_id=tournament["id"], league="rcup",
            match_id=match_id, home_score=home_score, away_score=away_score,
        )
        if error:
            return error
        if preview["changed"]:
            preview.update(_issue_schedule_confirmation(
                cur, conn, action="set_russian_cup_match_result",
                payload=_result_confirmation_payload(
                    league="rcup", match_id=match_id,
                    home_score=home_score, away_score=away_score,
                ),
            ))
        return _response(preview)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches/<int:match_id>/result")
@agent_required
def set_russian_cup_match_result(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    try:
        home_score = int(payload.get("home_score"))
        away_score = int(payload.get("away_score"))
    except (TypeError, ValueError):
        return _response({"ok": False, "error": "invalid_score"}, 422)
    if not has_valid_finished_score("FINISHED", home_score, away_score):
        return _response({"ok": False, "error": "invalid_score"}, 422)

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error

        confirmation_error = _consume_schedule_confirmation(
            cur,
            confirmation_id=payload.get("confirmation_id"),
            handle=payload.get("confirmation_handle"),
            token=payload.get("confirmation_token"),
            action="set_russian_cup_match_result",
            payload=_result_confirmation_payload(
                league="rcup", match_id=match_id,
                home_score=home_score, away_score=away_score,
            ),
        )
        if confirmation_error:
            conn.rollback()
            return confirmation_error

        cur.execute(
            """
            SELECT id, home_team, away_team, status, home_score, away_score
            FROM matches
            WHERE id = %s AND tournament_id = %s AND league = 'rcup'
            FOR UPDATE
            """,
            (match_id, tournament["id"]),
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            return _response({"ok": False, "error": "match_not_found"}, 404)
        previous = {"status": row[3], "home_score": row[4], "away_score": row[5]}
        if row[4] is not None or row[5] is not None:
            if row[4] == home_score and row[5] == away_score and row[3] == "FINISHED":
                conn.rollback()
                return _response({"ok": True, "scope": "rcup", "changed": False, "match_id": match_id, "home_score": home_score, "away_score": away_score})
            conn.rollback()
            _audit("set_russian_cup_match_result", status="rejected", details={"match_id": match_id, "reason": "existing_result_requires_manual_review", "previous": previous, "requested": [home_score, away_score]})
            return _response({"ok": False, "scope": "rcup", "error": "existing_result_requires_manual_review", "current": previous}, 409)

        cur.execute(
            """
            UPDATE matches
            SET home_score = %s, away_score = %s, status = 'FINISHED', manual_result_override = 1
            WHERE id = %s AND tournament_id = %s AND league = 'rcup'
            """,
            (home_score, away_score, match_id, tournament["id"]),
        )
        recalc_match_points(match_id, tournament_id=tournament["id"], conn=conn, cur=cur)
        conn.commit()
        _audit("set_russian_cup_match_result", details={"match_id": match_id, "teams": [row[1], row[2]], "previous": previous, "new": {"status": "FINISHED", "home_score": home_score, "away_score": away_score}})
        return _response({"ok": True, "scope": "rcup", "changed": True, "match_id": match_id, "home_team": row[1], "away_team": row[2], "home_score": home_score, "away_score": away_score, "points_recalculated": True})
    except Exception:
        conn.rollback()
        logger.exception("Agent API set_russian_cup_match_result failed match_id=%s", match_id)
        _audit("set_russian_cup_match_result", status="error", details={"match_id": match_id})
        return _response({"ok": False, "scope": "rcup", "error": "internal_error"}, 500)
    finally:
        close_db(conn, cur)

@agent_api_bp.post("/matches/reconcile")
@agent_required
def reconcile_rpl_matches():
    payload, error = _require_json_object()
    if error:
        return error
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error
        result, error = _reconcile_candidate_batch(cur, tournament["id"], "rpl", payload.get("matches"), _normalize_batch_item)
        if error:
            return error
        _audit("reconcile_rpl_matches", details={k: result[k] for k in ("candidate_count","missing_count","existing_count","invalid_count")})
        return _response(result)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches/reconcile")
@agent_required
def reconcile_russian_cup_matches():
    payload, error = _require_json_object()
    if error:
        return error
    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        result, error = _reconcile_candidate_batch(cur, tournament["id"], "rcup", payload.get("matches"), _normalize_rcup_batch_item)
        if error:
            return error
        _audit("reconcile_russian_cup_matches", details={k: result[k] for k in ("candidate_count","missing_count","existing_count","invalid_count")})
        return _response(result)
    finally:
        close_db(conn, cur)

@agent_api_bp.post("/matches/<int:match_id>/schedule/preview")
@agent_required
def preview_rpl_match_schedule_update(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    date_value = str(payload.get("date") or "").strip()
    time_value = str(payload.get("time") or "").strip()

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error
        preview, error = _schedule_update_preview(
            cur,
            tournament_id=tournament["id"],
            league="rpl",
            match_id=match_id,
            date_value=date_value,
            time_value=time_value,
        )
        if error:
            return error
        if preview["changed"]:
            preview.update(_issue_schedule_confirmation(
                cur,
                conn,
                action="update_rpl_match_schedule",
                payload=_schedule_confirmation_payload(
                    league="rpl",
                    match_id=match_id,
                    date_value=date_value,
                    time_value=time_value,
                ),
            ))
        else:
            preview["confirmation_required"] = False
        _audit(
            "preview_rpl_match_schedule_update",
            details={"match_id": match_id, "changed": preview["changed"]},
        )
        return _response(preview)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/matches/<int:match_id>/schedule")
@agent_required
def update_rpl_match_schedule(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    date_value = str(payload.get("date") or "").strip()
    time_value = str(payload.get("time") or "").strip()

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rpl_or_error(cur)
        if error:
            return error
        confirmation_error = _consume_schedule_confirmation(
            cur,
            confirmation_id=payload.get("confirmation_id"),
            handle=payload.get("confirmation_handle"),
            token=payload.get("confirmation_token"),
            action="update_rpl_match_schedule",
            payload=_schedule_confirmation_payload(
                league="rpl",
                match_id=match_id,
                date_value=date_value,
                time_value=time_value,
            ),
        )
        if confirmation_error:
            conn.rollback()
            return confirmation_error
        return _apply_schedule_update(
            cur,
            conn,
            tournament_id=tournament["id"],
            league="rpl",
            match_id=match_id,
            date_value=date_value,
            time_value=time_value,
            audit_action="update_rpl_match_schedule",
        )
    except Exception:
        conn.rollback()
        logger.exception("Agent API update_rpl_match_schedule failed match_id=%s", match_id)
        _audit("update_rpl_match_schedule", status="error", details={"match_id": match_id})
        return _response({"ok": False, "error": "internal_error"}, 500)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches/<int:match_id>/schedule/preview")
@agent_required
def preview_russian_cup_match_schedule_update(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    date_value = str(payload.get("date") or "").strip()
    time_value = str(payload.get("time") or "").strip()

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        preview, error = _schedule_update_preview(
            cur,
            tournament_id=tournament["id"],
            league="rcup",
            match_id=match_id,
            date_value=date_value,
            time_value=time_value,
        )
        if error:
            return error
        if preview["changed"]:
            preview.update(_issue_schedule_confirmation(
                cur,
                conn,
                action="update_russian_cup_match_schedule",
                payload=_schedule_confirmation_payload(
                    league="rcup",
                    match_id=match_id,
                    date_value=date_value,
                    time_value=time_value,
                ),
            ))
        else:
            preview["confirmation_required"] = False
        _audit(
            "preview_russian_cup_match_schedule_update",
            details={"match_id": match_id, "changed": preview["changed"]},
        )
        return _response(preview)
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/russian-cup/matches/<int:match_id>/schedule")
@agent_required
def update_russian_cup_match_schedule(match_id):
    payload, error = _require_json_object()
    if error:
        return error
    date_value = str(payload.get("date") or "").strip()
    time_value = str(payload.get("time") or "").strip()

    conn = get_db()
    cur = conn.cursor()
    try:
        tournament, error = _rcup_or_error(cur)
        if error:
            return error
        confirmation_error = _consume_schedule_confirmation(
            cur,
            confirmation_id=payload.get("confirmation_id"),
            handle=payload.get("confirmation_handle"),
            token=payload.get("confirmation_token"),
            action="update_russian_cup_match_schedule",
            payload=_schedule_confirmation_payload(
                league="rcup",
                match_id=match_id,
                date_value=date_value,
                time_value=time_value,
            ),
        )
        if confirmation_error:
            conn.rollback()
            return confirmation_error
        return _apply_schedule_update(
            cur,
            conn,
            tournament_id=tournament["id"],
            league="rcup",
            match_id=match_id,
            date_value=date_value,
            time_value=time_value,
            audit_action="update_russian_cup_match_schedule",
        )
    except Exception:
        conn.rollback()
        logger.exception("Agent API update_russian_cup_match_schedule failed match_id=%s", match_id)
        _audit("update_russian_cup_match_schedule", status="error", details={"match_id": match_id})
        return _response({"ok": False, "error": "internal_error"}, 500)
    finally:
        close_db(conn, cur)

@agent_api_bp.get("/admin-attention")
@agent_required
def get_totish_admin_attention():
    conn = get_db()
    cur = conn.cursor()
    try:
        rpl, rpl_error = _rpl_or_error(cur)
        if rpl_error:
            return rpl_error
        rcup, rcup_error = _rcup_or_error(cur)
        if rcup_error:
            return rcup_error

        result = _collect_admin_attention(
            cur,
            {
                "rpl": rpl["id"],
                "rcup": rcup["id"],
            },
        )
        _audit(
            "get_totish_admin_attention",
            details={
                "total_issues": result["summary"]["total_issues"],
                "critical": result["summary"]["critical"],
                "warnings": result["summary"]["warnings"],
            },
        )
        return _response(result)
    finally:
        close_db(conn, cur)

@agent_api_bp.get("/users/activity")
@agent_required
def get_totish_users():
    limit, error = _read_limit(default=100, maximum=200)
    if error:
        return error

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, username, COALESCE(is_admin, 0), last_seen, COALESCE(is_deleted, 0)
            FROM users
            WHERE COALESCE(is_deleted, 0) = 0
            ORDER BY last_seen DESC NULLS LAST, LOWER(username), id
            LIMIT %s
            """,
            (limit,),
        )
        users = []
        for row in cur.fetchall():
            item = {
                "user_id": row[0],
                "username": row[1],
                "is_admin": bool(row[2]),
                "is_deleted": bool(row[4]),
            }
            item.update(_activity_time_json(row[3]))
            users.append(item)

        _audit("get_totish_users", details={"count": len(users)})
        return _response({
            "ok": True,
            "read_only": True,
            "activity_semantics": "last_seen is authenticated activity, updated at most once every 10 minutes",
            "count": len(users),
            "users": users,
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/users/<int:user_id>/activity")
@agent_required
def get_totish_user_activity(user_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, username, COALESCE(is_admin, 0), last_seen, COALESCE(is_deleted, 0)
            FROM users
            WHERE id = %s
            """,
            (user_id,),
        )
        row = cur.fetchone()
        if not row:
            return _response({"ok": False, "error": "user_not_found"}, 404)

        user = {
            "user_id": row[0],
            "username": row[1],
            "is_admin": bool(row[2]),
            "is_deleted": bool(row[4]),
        }
        user.update(_activity_time_json(row[3]))

        cur.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE m.league = 'rpl') AS rpl_predictions,
                COUNT(*) FILTER (WHERE m.league = 'rcup') AS rcup_predictions,
                COUNT(*) AS total_predictions
            FROM predictions p
            JOIN matches m ON m.id = p.match_id
            WHERE p.user_id = %s
            """,
            (user_id,),
        )
        counts = cur.fetchone() or (0, 0, 0)

        cur.execute(
            """
            SELECT m.id, m.home_team, m.away_team, m.kickoff_time, m.league,
                   m.playoff_stage_manual, m.status
            FROM predictions p
            JOIN matches m ON m.id = p.match_id
            WHERE p.user_id = %s
            ORDER BY m.kickoff_time DESC NULLS LAST, m.id DESC
            LIMIT 30
            """,
            (user_id,),
        )
        predictions = []
        for prow in cur.fetchall():
            kickoff = prow[3]
            predictions.append({
                "match_id": prow[0],
                "home_team": prow[1],
                "away_team": prow[2],
                "kickoff_time": kickoff.isoformat() if kickoff else None,
                "kickoff_time_msk": kickoff.astimezone(MSK).isoformat() if kickoff else None,
                "scope": prow[4],
                "stage": prow[5] or "",
                "status": prow[6],
                "has_prediction": True,
            })

        _audit("get_totish_user_activity", details={"user_id": user_id})
        return _response({
            "ok": True,
            "read_only": True,
            "user": user,
            "prediction_counts": {
                "rpl": counts[0],
                "rcup": counts[1],
                "total": counts[2],
            },
            "recent_prediction_matches": predictions,
            "prediction_scores_exposed": False,
            "prediction_created_at_available": False,
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.get("/matches/<int:match_id>/prediction-participation")
@agent_required
def get_match_prediction_participation(match_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        match = _match_identity(cur, match_id)
        if not match:
            return _response({"ok": False, "error": "match_not_found"}, 404)

        participants = _get_visible_participants(cur)
        cur.execute(
            """
            SELECT DISTINCT p.user_id
            FROM predictions p
            JOIN users u ON u.id = p.user_id
            WHERE p.match_id = %s
              AND COALESCE(u.is_deleted, 0) = 0
              AND COALESCE(u.is_admin, 0) = 0
            """,
            (match_id,),
        )
        predicted_ids = {row[0] for row in cur.fetchall()}

        predicted = [u for u in participants if u["user_id"] in predicted_ids]
        missing = [u for u in participants if u["user_id"] not in predicted_ids]

        _audit(
            "get_match_prediction_participation",
            details={"match_id": match_id, "predicted": len(predicted), "missing": len(missing)},
        )
        return _response({
            "ok": True,
            "read_only": True,
            "match": match,
            "participant_count": len(participants),
            "predicted_count": len(predicted),
            "missing_count": len(missing),
            "predicted_users": predicted,
            "missing_users": missing,
            "prediction_scores_exposed": False,
        })
    finally:
        close_db(conn, cur)


@agent_api_bp.post("/prediction-participation")
@agent_required
def get_tournament_prediction_participation():
    payload, error = _require_json_object()
    if error:
        return error

    raw_ids = payload.get("match_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return _response({"ok": False, "error": "match_ids_required"}, 422)
    if len(raw_ids) > 32:
        return _response({"ok": False, "error": "too_many_match_ids", "max": 32}, 422)

    match_ids = []
    for value in raw_ids:
        try:
            match_id = int(value)
        except (TypeError, ValueError):
            return _response({"ok": False, "error": "invalid_match_id"}, 422)
        if match_id <= 0 or match_id in match_ids:
            return _response({"ok": False, "error": "invalid_or_duplicate_match_id"}, 422)
        match_ids.append(match_id)

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, home_team, away_team, kickoff_time, league, playoff_stage_manual, status
            FROM matches
            WHERE id = ANY(%s)
            ORDER BY kickoff_time ASC NULLS LAST, id ASC
            """,
            (match_ids,),
        )
        rows = cur.fetchall()
        found_ids = {row[0] for row in rows}
        missing_match_ids = [mid for mid in match_ids if mid not in found_ids]
        if missing_match_ids:
            return _response({
                "ok": False,
                "error": "matches_not_found",
                "match_ids": missing_match_ids,
            }, 404)

        matches = []
        for row in rows:
            kickoff = row[3]
            matches.append({
                "match_id": row[0],
                "home_team": row[1],
                "away_team": row[2],
                "kickoff_time": kickoff.isoformat() if kickoff else None,
                "kickoff_time_msk": kickoff.astimezone(MSK).isoformat() if kickoff else None,
                "scope": row[4],
                "stage": row[5] or "",
                "status": row[6],
            })

        participants = _get_visible_participants(cur)
        cur.execute(
            """
            SELECT p.user_id, p.match_id
            FROM predictions p
            JOIN users u ON u.id = p.user_id
            WHERE p.match_id = ANY(%s)
              AND COALESCE(u.is_deleted, 0) = 0
              AND COALESCE(u.is_admin, 0) = 0
            GROUP BY p.user_id, p.match_id
            """,
            (match_ids,),
        )
        predicted_pairs = {(row[0], row[1]) for row in cur.fetchall()}

        users = []
        total_matches = len(match_ids)
        for user in participants:
            predicted_match_ids = [mid for mid in match_ids if (user["user_id"], mid) in predicted_pairs]
            missing_ids = [mid for mid in match_ids if (user["user_id"], mid) not in predicted_pairs]
            users.append({
                **user,
                "predicted_count": len(predicted_match_ids),
                "missing_count": len(missing_ids),
                "completion_percent": round((len(predicted_match_ids) / total_matches) * 100, 1),
                "predicted_match_ids": predicted_match_ids,
                "missing_match_ids": missing_ids,
            })

        users.sort(key=lambda item: (-item["completion_percent"], item["username"].lower(), item["user_id"]))
        _audit(
            "get_tournament_prediction_participation",
            details={"match_count": total_matches, "participant_count": len(participants)},
        )
        return _response({
            "ok": True,
            "read_only": True,
            "match_count": total_matches,
            "participant_count": len(participants),
            "matches": matches,
            "users": users,
            "prediction_scores_exposed": False,
        })
    finally:
        close_db(conn, cur)
