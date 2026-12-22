from __future__ import annotations

from datetime import datetime
from app.services.manual_match_creation_service import build_manual_deadline_utc
from app.services.rpl_screenshot_import_service import validate_confirmed_fields
from app.services.russian_cup_team_catalog import match_russian_cup_team
from app.routes.agent_common import (
    _match_json,
    _response,
)


MAX_BATCH_MATCHES = 32


def _normalize_rcup_batch_item(raw, index):
    if not isinstance(raw, dict):
        return None, [f"Матч {index}: ожидается JSON-объект"]

    home_raw = str(raw.get("home_team") or "").strip()
    away_raw = str(raw.get("away_team") or "").strip()
    date_value = str(raw.get("date") or raw.get("match_date") or "").strip()
    time_value = str(raw.get("time") or raw.get("match_time") or "").strip()

    errors = []
    home_team, home_status = match_russian_cup_team(home_raw)
    away_team, away_status = match_russian_cup_team(away_raw)

    if home_status != "ready" or not home_team:
        errors.append(f"Матч {index}: домашняя команда не входит в каталог Кубка России")
    if away_status != "ready" or not away_team:
        errors.append(f"Матч {index}: гостевая команда не входит в каталог Кубка России")
    if home_team and away_team and home_team == away_team:
        errors.append(f"Матч {index}: команды должны отличаться")

    try:
        datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError:
        errors.append(f"Матч {index}: некорректная дата")

    try:
        datetime.strptime(time_value, "%H:%M")
    except ValueError:
        errors.append(f"Матч {index}: некорректное время")

    stage = str(raw.get("stage") or "").strip()
    round_value = raw.get("round")
    if round_value not in (None, ""):
        try:
            round_number = int(round_value)
            if round_number <= 0:
                raise ValueError
            if not stage:
                stage = f"Групповой этап — Тур {round_number}"
            elif "тур" not in stage.lower():
                stage = f"{stage} — Тур {round_number}"
        except (TypeError, ValueError):
            errors.append(f"Матч {index}: некорректный номер тура")

    if errors:
        return None, errors

    return {
        "home_team": home_team,
        "away_team": away_team,
        "date": date_value,
        "time": time_value,
        "stage": stage,
        "match_category": "russian_cup",
    }, []


def _prepare_rcup_batch(cur, tournament_id, raw_matches):
    if not isinstance(raw_matches, list) or not raw_matches:
        return [], ["Поле matches должно быть непустым массивом"]
    if len(raw_matches) > MAX_BATCH_MATCHES:
        return [], [f"За один запрос разрешено не более {MAX_BATCH_MATCHES} матчей"]

    prepared = []
    errors = []
    seen = set()
    for index, raw in enumerate(raw_matches, start=1):
        item, item_errors = _normalize_rcup_batch_item(raw, index)
        if item_errors:
            errors.extend(item_errors)
            continue
        try:
            kickoff_utc, _ = build_manual_deadline_utc(
                item["date"], item["time"], reject_early_auto=True,
            )
        except ValueError as exc:
            errors.append(f"Матч {index}: {exc}")
            continue
        duplicate_key = (item["home_team"], item["away_team"], kickoff_utc)
        if duplicate_key in seen:
            errors.append(f"Матч {index}: дубликат внутри запроса")
            continue
        seen.add(duplicate_key)
        existing = _find_rcup_matches(cur, tournament_id, item["home_team"], item["away_team"], kickoff=kickoff_utc)
        if existing:
            errors.append(f"Матч {index}: уже существует (id={existing[0]['id']})")
            continue
        item["kickoff_time_utc"] = kickoff_utc.isoformat()
        prepared.append(item)
    return prepared, errors


def _find_rcup_matches(cur, tournament_id, home_team, away_team, date_filter="", *, kickoff=None):
    clauses = ["tournament_id = %s", "league = 'rcup'"]
    params = [tournament_id]
    if kickoff is not None:
        clauses.append("kickoff_time = %s")
        params.append(kickoff)
    if date_filter:
        clauses.append("(kickoff_time AT TIME ZONE 'Europe/Moscow')::date = %s::date")
        params.append(date_filter)
    cur.execute(
        f"""
        SELECT id, home_team, away_team, kickoff_time, deadline, status,
               home_score, away_score, playoff_stage_manual, match_category,
               league, tournament_id
        FROM matches
        WHERE {' AND '.join(clauses)}
        ORDER BY kickoff_time DESC NULLS LAST, id DESC
        """,
        tuple(params),
    )
    # Manually entered fixtures may predate the catalog and store a city or a former name.
    matches = []
    for row in cur.fetchall():
        match = _match_json(row)
        if (match["home_team"], match["away_team"]) == (home_team, away_team):
            matches.append(match)
            if len(matches) == 10:
                break
    return matches


def _reconcile_candidate_batch(cur, tournament_id, league, raw_matches, normalizer):
    if not isinstance(raw_matches, list) or not raw_matches:
        return None, _response({"ok": False, "error": "matches_required"}, 422)
    if len(raw_matches) > MAX_BATCH_MATCHES:
        return None, _response({"ok": False, "error": "too_many_matches", "max": MAX_BATCH_MATCHES}, 422)

    missing, existing, invalid, seen = [], [], [], set()
    for index, raw in enumerate(raw_matches, start=1):
        item, item_errors = normalizer(raw, index)
        if item_errors:
            invalid.append({"index": index, "errors": item_errors, "input": raw})
            continue
        try:
            kickoff_utc, _ = build_manual_deadline_utc(item["date"], item["time"], reject_early_auto=True)
        except ValueError as exc:
            invalid.append({"index": index, "errors": [str(exc)], "input": raw})
            continue

        key = (item["home_team"], item["away_team"], kickoff_utc)
        if key in seen:
            invalid.append({"index": index, "errors": ["дубликат внутри переданного списка"], "input": raw})
            continue
        seen.add(key)

        candidate = dict(item)
        candidate["kickoff_time_utc"] = kickoff_utc.isoformat()
        if league == "rcup":
            found = _find_rcup_matches(cur, tournament_id, item["home_team"], item["away_team"], kickoff=kickoff_utc)
            row = tuple(found[0][field] for field in ("id", "status", "home_score", "away_score")) if found else None
        else:
            cur.execute(
                """
                SELECT id, status, home_score, away_score
                FROM matches
                WHERE tournament_id = %s AND league = %s
                  AND home_team = %s AND away_team = %s AND kickoff_time = %s
                LIMIT 1
                """,
                (tournament_id, league, item["home_team"], item["away_team"], kickoff_utc),
            )
            row = cur.fetchone()
        if row:
            existing.append({"id": row[0], "status": row[1], "home_score": row[2], "away_score": row[3], **candidate})
        else:
            missing.append(candidate)

    return {
        "ok": not invalid, "dry_run": True, "scope": league,
        "candidate_count": len(raw_matches),
        "missing_count": len(missing), "existing_count": len(existing), "invalid_count": len(invalid),
        "missing": missing, "existing": existing, "invalid": invalid,
    }, None


def _normalize_batch_item(raw, index):
    if not isinstance(raw, dict):
        return None, [f"Матч {index}: ожидается JSON-объект"]

    date_value = str(raw.get("date") or raw.get("match_date") or "").strip()
    time_value = str(raw.get("time") or raw.get("match_time") or "").strip()
    checked = validate_confirmed_fields({
        "home_team": raw.get("home_team"),
        "away_team": raw.get("away_team"),
        "date": date_value,
        "time": time_value,
    })
    errors = [f"Матч {index}: {reason}" for reason in checked.get("reasons", [])]

    round_value = raw.get("round")
    stage = str(raw.get("stage") or "").strip()
    if not stage and round_value not in (None, ""):
        try:
            round_number = int(round_value)
            if round_number <= 0:
                raise ValueError
            stage = f"Тур {round_number}"
        except (TypeError, ValueError):
            errors.append(f"Матч {index}: некорректный номер тура")

    if errors:
        return None, errors

    return {
        "home_team": checked["home_team"],
        "away_team": checked["away_team"],
        "date": date_value,
        "time": time_value,
        "stage": stage,
        "match_category": "rpl",
    }, []


def _prepare_batch(cur, tournament_id, raw_matches):
    if not isinstance(raw_matches, list) or not raw_matches:
        return [], ["Поле matches должно быть непустым массивом"]
    if len(raw_matches) > MAX_BATCH_MATCHES:
        return [], [f"За один запрос разрешено не более {MAX_BATCH_MATCHES} матчей"]

    prepared = []
    errors = []
    seen = set()

    for index, raw in enumerate(raw_matches, start=1):
        item, item_errors = _normalize_batch_item(raw, index)
        if item_errors:
            errors.extend(item_errors)
            continue

        kickoff_utc, _ = build_manual_deadline_utc(
            item["date"], item["time"], reject_early_auto=True,
        )
        duplicate_key = (item["home_team"], item["away_team"], kickoff_utc)
        if duplicate_key in seen:
            errors.append(f"Матч {index}: дубликат внутри запроса")
            continue
        seen.add(duplicate_key)

        cur.execute(
            """
            SELECT id
            FROM matches
            WHERE tournament_id = %s
              AND league = 'rpl'
              AND home_team = %s
              AND away_team = %s
              AND kickoff_time = %s
            """,
            (tournament_id, item["home_team"], item["away_team"], kickoff_utc),
        )
        existing = cur.fetchone()
        if existing:
            errors.append(f"Матч {index}: уже существует (id={existing[0]})")
            continue

        item["kickoff_time_utc"] = kickoff_utc.isoformat()
        prepared.append(item)

    return prepared, errors

def _find_matches(cur, tournament_id, home_team, away_team, date_filter=""):
    clauses = [
        "tournament_id = %s",
        "league = 'rpl'",
        "home_team = %s",
        "away_team = %s",
    ]
    params = [tournament_id, home_team, away_team]
    if date_filter:
        clauses.append("(kickoff_time AT TIME ZONE 'Europe/Moscow')::date = %s::date")
        params.append(date_filter)

    cur.execute(
        f"""
        SELECT id, home_team, away_team, kickoff_time, deadline, status,
               home_score, away_score, playoff_stage_manual, match_category,
               league, tournament_id
        FROM matches
        WHERE {' AND '.join(clauses)}
        ORDER BY kickoff_time DESC NULLS LAST, id DESC
        LIMIT 10
        """,
        tuple(params),
    )
    return [_match_json(row) for row in cur.fetchall()]
