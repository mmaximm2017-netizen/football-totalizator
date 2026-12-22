from __future__ import annotations

from datetime import datetime
from app.routes.agent_common import (
    MSK,
    _match_json,
)


def _admin_attention_match_payload(row):
    kickoff = row[4]
    deadline = row[5]
    return {
        "id": row[0],
        "scope": row[1],
        "home_team": row[2],
        "away_team": row[3],
        "kickoff_time": kickoff.isoformat() if kickoff else None,
        "kickoff_time_msk": kickoff.astimezone(MSK).isoformat() if kickoff else None,
        "deadline": deadline.isoformat() if deadline else None,
        "status": row[6],
        "home_score": row[7],
        "away_score": row[8],
    }


def _collect_admin_attention(cur, active_scopes):
    issues = []

    for scope, tournament_id in active_scopes.items():
        cur.execute(
            """
            SELECT id, %s AS scope, home_team, away_team, kickoff_time, deadline,
                   status, home_score, away_score
            FROM matches
            WHERE tournament_id = %s
              AND league = %s
              AND (
                    kickoff_time IS NULL
                 OR deadline IS NULL
                 OR (kickoff_time IS NOT NULL AND deadline IS NOT NULL AND deadline >= kickoff_time)
                 OR (
                      status = 'FINISHED'
                      AND (
                           home_score IS NULL OR away_score IS NULL
                           OR home_score < 0 OR away_score < 0
                      )
                 )
                 OR (
                      status IN ('SCHEDULED', 'TIMED', 'POSTPONED', 'CANCELLED')
                      AND (home_score IS NOT NULL OR away_score IS NOT NULL)
                 )
                 OR (
                      status IN ('SCHEDULED', 'TIMED')
                      AND kickoff_time IS NOT NULL
                      AND kickoff_time < NOW() - INTERVAL '3 hours'
                 )
              )
            ORDER BY kickoff_time ASC NULLS FIRST, id ASC
            """,
            (scope, tournament_id, scope),
        )
        for row in cur.fetchall():
            match = _admin_attention_match_payload(row)
            codes = []
            if match["kickoff_time"] is None:
                codes.append(("critical", "missing_kickoff_time", "У матча отсутствует время начала"))
            if match["deadline"] is None:
                codes.append(("critical", "missing_deadline", "У матча отсутствует дедлайн прогнозов"))
            if row[4] is not None and row[5] is not None and row[5] >= row[4]:
                codes.append(("critical", "deadline_not_before_kickoff", "Дедлайн не раньше начала матча"))
            if match["status"] == "FINISHED" and (
                match["home_score"] is None
                or match["away_score"] is None
                or match["home_score"] < 0
                or match["away_score"] < 0
            ):
                codes.append(("critical", "finished_without_valid_score", "FINISHED-матч без корректного счёта"))
            if match["status"] in {"SCHEDULED", "TIMED", "POSTPONED", "CANCELLED"} and (
                match["home_score"] is not None or match["away_score"] is not None
            ):
                codes.append(("warning", "score_on_nonfinished_match", "У незавершённого матча уже указан счёт"))
            if match["status"] in {"SCHEDULED", "TIMED"} and row[4] is not None:
                now_utc = datetime.now(tz=row[4].tzinfo)
                if row[4] < now_utc.replace(microsecond=0) and (now_utc - row[4]).total_seconds() > 3 * 3600:
                    codes.append(("warning", "overdue_unfinished_match", "Матч начался более 3 часов назад, но не завершён в ТОТИШе"))

            for severity, code, message in codes:
                issues.append({
                    "severity": severity,
                    "code": code,
                    "message": message,
                    "match": match,
                })

        cur.execute(
            """
            SELECT home_team, away_team, kickoff_time, COUNT(*) AS duplicate_count,
                   ARRAY_AGG(id ORDER BY id) AS match_ids
            FROM matches
            WHERE tournament_id = %s
              AND league = %s
            GROUP BY home_team, away_team, kickoff_time
            HAVING COUNT(*) > 1
            ORDER BY kickoff_time ASC NULLS FIRST
            """,
            (tournament_id, scope),
        )
        for row in cur.fetchall():
            kickoff = row[2]
            issues.append({
                "severity": "critical",
                "code": "exact_duplicate_matches",
                "message": "Найдены точные дубликаты матча",
                "scope": scope,
                "home_team": row[0],
                "away_team": row[1],
                "kickoff_time": kickoff.isoformat() if kickoff else None,
                "kickoff_time_msk": kickoff.astimezone(MSK).isoformat() if kickoff else None,
                "duplicate_count": row[3],
                "match_ids": list(row[4] or []),
            })

    severity_order = {"critical": 0, "warning": 1}
    issues.sort(key=lambda item: (
        severity_order.get(item.get("severity"), 9),
        item.get("scope") or item.get("match", {}).get("scope") or "",
        item.get("code") or "",
    ))
    critical_count = sum(1 for item in issues if item["severity"] == "critical")
    warning_count = sum(1 for item in issues if item["severity"] == "warning")
    return {
        "ok": critical_count == 0,
        "read_only": True,
        "needs_attention": bool(issues),
        "summary": {
            "total_issues": len(issues),
            "critical": critical_count,
            "warnings": warning_count,
        },
        "scopes": active_scopes,
        "issues": issues,
    }


def _activity_time_json(value):
    if value is None:
        return {"last_seen": None, "last_seen_msk": None}
    return {
        "last_seen": value.isoformat(),
        "last_seen_msk": value.astimezone(MSK).isoformat(),
    }


def _get_visible_participants(cur):
    cur.execute(
        """
        SELECT id, username
        FROM users
        WHERE COALESCE(is_deleted, 0) = 0
          AND COALESCE(is_admin, 0) = 0
        ORDER BY LOWER(username), id
        """
    )
    return [{"user_id": row[0], "username": row[1]} for row in cur.fetchall()]


def _match_identity(cur, match_id):
    cur.execute(
        """
        SELECT id, home_team, away_team, kickoff_time, deadline, status,
               home_score, away_score, playoff_stage_manual, match_category,
               league, tournament_id
        FROM matches
        WHERE id = %s
        """,
        (match_id,),
    )
    row = cur.fetchone()
    return _match_json(row) if row else None
