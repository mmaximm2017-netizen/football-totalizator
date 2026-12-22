from __future__ import annotations

import json
import logging
from zoneinfo import ZoneInfo
from flask import jsonify, request
from app.services.russian_cup_team_catalog import match_russian_cup_team


audit_logger = logging.getLogger("totish.agent_audit")
MSK = ZoneInfo("Europe/Moscow")


def _response(payload, status=200):
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def _audit(action, *, status="success", details=None):
    safe_details = details if isinstance(details, dict) else {}
    audit_logger.info(
        "agent_action action=%s status=%s remote=%s details=%s",
        action,
        status,
        request.remote_addr,
        json.dumps(safe_details, ensure_ascii=False, sort_keys=True, default=str),
    )


def _match_json(row):
    kickoff = row[3]
    deadline = row[4]
    home_team, away_team = row[1:3]
    if row[10] == "rcup":
        home_team = match_russian_cup_team(home_team)[0] or home_team
        away_team = match_russian_cup_team(away_team)[0] or away_team
    return {
        "id": row[0],
        "home_team": home_team,
        "away_team": away_team,
        "kickoff_time": kickoff.isoformat() if kickoff else None,
        "kickoff_time_msk": kickoff.astimezone(MSK).isoformat() if kickoff else None,
        "deadline": deadline.isoformat() if deadline else None,
        "status": row[5],
        "home_score": row[6],
        "away_score": row[7],
        "stage": row[8] or "",
        "match_category": row[9] or "rpl",
        "league": row[10],
        "tournament_id": row[11],
    }
