import re
from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.admin_match_counts import get_admin_match_counts


MSK = ZoneInfo("Europe/Moscow")
RPL_TOURNAMENT_NAME = "Чемпионат России 🇷🇺"

RPL_MATCH_CATEGORIES = (
    ("rpl", "Чемпионат России"),
    ("supercup", "Суперкубок России"),
    ("national_team", "Сборная России"),
)

RPL_MATCH_CATEGORY_LABELS = dict(RPL_MATCH_CATEGORIES)
RUSSIAN_MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


def normalize_rpl_match_category(value):
    value = (value or "").strip().lower()
    return value if value in RPL_MATCH_CATEGORY_LABELS else "rpl"


def infer_rpl_match_category(home_team, away_team, stage, value=None):
    normalized = normalize_rpl_match_category(value)
    if value:
        return normalized

    teams = {str(home_team or "").strip().lower(), str(away_team or "").strip().lower()}
    if "россия" in teams or "russia" in teams:
        return "national_team"

    stage_text = str(stage or "").strip().lower()
    if "суперкуб" in stage_text or "supercup" in stage_text or "super cup" in stage_text:
        return "supercup"

    return "rpl"


def _tour_number(stage):
    match = re.search(r"(?:тур|round)\s*(\d+)", str(stage or ""), re.IGNORECASE)
    return int(match.group(1)) if match else None


def _match_local_date(match):
    kickoff = match.get("kickoff_time")
    return kickoff.astimezone(MSK).date() if kickoff else None


def _match_sort_key(match, reverse=False):
    kickoff = match.get("kickoff_time")
    return (kickoff is None, kickoff or datetime.max.replace(tzinfo=MSK), match.get("id", 0))


def _group_matches_within_section(matches, reverse_dates=False):
    tours = {}
    dates = {}
    for match in matches:
        tour = match.get("round_number") or _tour_number(match.get("stage"))
        if tour is not None:
            tours.setdefault(tour, []).append(match)
            continue
        local_date = _match_local_date(match)
        dates.setdefault(local_date, []).append(match)

    sections = []
    for tour, tour_matches in sorted(tours.items()):
        sections.append({
            "kind": "tour",
            "label": f"Тур {tour}",
            "matches": tour_matches,
            "date_groups": [],
        })

    months = {}
    for local_date, date_matches in dates.items():
        if local_date:
            months.setdefault((local_date.year, local_date.month), []).append((local_date, date_matches))
        else:
            months.setdefault((9999, 12), []).append((local_date, date_matches))
    for (year, month), month_dates in sorted(months.items(), reverse=reverse_dates):
        date_groups = []
        for local_date, date_matches in sorted(
            month_dates,
            key=lambda item: item[0] or datetime.max.date(),
            reverse=reverse_dates,
        ):
            label = (
                f"{local_date.day} {RUSSIAN_MONTHS[local_date.month - 1]}"
                if local_date else "Дата не указана"
            )
            date_groups.append({"label": label, "matches": date_matches})
        month_label = f"{RUSSIAN_MONTHS[month - 1].capitalize()} {year}" if year != 9999 else "Без даты"
        sections.append({"kind": "month", "label": month_label, "matches": [], "date_groups": date_groups})
    return sections


def build_rpl_match_groups(matches, today=None):
    today = today or datetime.now(MSK).date()
    buckets = {"today": [], "upcoming": [], "finished": []}
    for match in matches:
        local_date = _match_local_date(match)
        if local_date == today:
            buckets["today"].append(match)
        elif str(match.get("status") or "").upper() == "FINISHED":
            buckets["finished"].append(match)
        else:
            buckets["upcoming"].append(match)

    buckets["today"].sort(key=_match_sort_key)
    buckets["upcoming"].sort(key=_match_sort_key)
    buckets["finished"].sort(key=_match_sort_key, reverse=True)

    definitions = (
        ("today", "Сегодня"),
        ("upcoming", "Предстоящие"),
        ("finished", "Завершённые"),
    )
    groups = []
    for key, label in definitions:
        matches_in_group = buckets[key]
        if not matches_in_group:
            continue
        groups.append({
            "key": key,
            "label": label,
            "count": len(matches_in_group),
            "open": key == "today" or (key == "upcoming" and not buckets["today"]),
            "sections": _group_matches_within_section(matches_in_group, reverse_dates=key == "finished"),
        })
    return groups


def get_rpl_tournament(cur):
    cur.execute(
        """
        SELECT id, name, is_active, start_date
        FROM tournaments
        WHERE name = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        (RPL_TOURNAMENT_NAME,),
    )
    row = cur.fetchone()
    if not row:
        return None
    return {
        "id": row[0],
        "name": row[1],
        "is_active": row[2],
        "start_date": row[3],
    }


def prepare_rpl_admin_page_data(cur):
    """Load RPL page metadata without loading the full match list."""
    tournament = get_rpl_tournament(cur)
    matches_count, finished_count = get_admin_match_counts(cur, tournament, "rpl")
    return {
        "rpl_tournament": tournament,
        "rpl_matches_count": matches_count,
        "rpl_finished_count": finished_count,
        "rpl_statuses": ("SCHEDULED", "TIMED", "LIVE", "FINISHED"),
        "rpl_match_categories": RPL_MATCH_CATEGORIES,
    }
