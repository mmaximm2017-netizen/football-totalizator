from app.db import RUSSIAN_CUP_TOURNAMENT_NAME
from app.services.admin_match_counts import get_admin_match_counts


RUSSIAN_CUP_STAGES = (
    ("Групповой этап", "Групповой этап"),
    ("Плей-офф", "Плей-офф"),
    ("1/4 финала", "1/4 финала"),
    ("1/2 финала", "1/2 финала"),
    ("Финал", "Финал"),
    ("Другое", "Другое вручную"),
)


def normalize_russian_cup_stage(value, custom_value=None):
    value = (value or "").strip()
    custom_value = (custom_value or "").strip()
    known = {stage for stage, _ in RUSSIAN_CUP_STAGES}
    if value == "Другое":
        return custom_value or value
    return value if value in known else (custom_value or value)


def build_russian_cup_match_form_data(form, normalize_status, fallback_status="SCHEDULED"):
    return {
        "home_team": (form.get("home_team") or "").strip(),
        "away_team": (form.get("away_team") or "").strip(),
        "match_date": (form.get("match_date") or "").strip(),
        "match_time": (form.get("match_time") or "").strip(),
        "deadline_date": form.get("deadline_date", "").strip(),
        "deadline_time": form.get("deadline_time", "").strip(),
        "stage": normalize_russian_cup_stage(
            form.get("stage"),
            form.get("stage_custom"),
        ),
        "status": normalize_status(form.get("status"), fallback_status),
    }


def get_russian_cup_tournament(cur):
    cur.execute(
        """
        SELECT id, name, is_active, start_date, end_date
        FROM tournaments
        WHERE name = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        (RUSSIAN_CUP_TOURNAMENT_NAME,),
    )
    row = cur.fetchone()
    if not row:
        return None
    return {
        "id": row[0],
        "name": row[1],
        "is_active": row[2],
        "start_date": row[3],
        "end_date": row[4],
    }


def prepare_russian_cup_admin_page_data(cur):
    """Load Russian Cup metadata and counters without loading matches."""
    tournament = get_russian_cup_tournament(cur)
    matches_count, finished_count = get_admin_match_counts(cur, tournament, "rcup")
    return {
        "russian_cup_tournament": tournament,
        "russian_cup_matches_count": matches_count,
        "russian_cup_finished_count": finished_count,
        "russian_cup_statuses": ("SCHEDULED", "TIMED", "LIVE", "FINISHED", "POSTPONED", "CANCELLED"),
        "russian_cup_stages": RUSSIAN_CUP_STAGES,
        "russian_cup_stage_values": [stage for stage, _ in RUSSIAN_CUP_STAGES],
    }
