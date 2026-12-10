from datetime import datetime, time, timedelta

from app.config import START_DATE
from app.utils import MSK

VISIBLE_MATCH_STATUSES = (
    "SCHEDULED", "TIMED", "IN_PLAY", "LIVE", "PAUSED", "HALFTIME", "FINISHED",
)


def load_home_schedule(cur, tid, use_match_days, requested_day, today):
    """Return card rows, the tournament's game dates, and the selected Moscow date."""
    match_dates = selected_date = None
    if use_match_days:
        # Keep the season index lightweight. Only the displayed day's cards and
        # predictions are loaded, even when navigating back to the opening match.
        cur.execute("""
            SELECT DISTINCT (m.kickoff_time AT TIME ZONE 'Europe/Moscow')::date AS match_day
            FROM matches m
            WHERE m.tournament_id = %s AND m.status IN %s AND m.kickoff_time IS NOT NULL
            ORDER BY match_day
        """, (tid, VISIBLE_MATCH_STATUSES))
        match_dates = [row[0] for row in cur.fetchall()]
        if not match_dates:
            return [], [], None

        selected_date = next((day for day in match_dates if day.isoformat() == requested_day), None)
        if selected_date is None:
            selected_date = next((day for day in match_dates if day >= today), match_dates[-1])
        midnight = datetime.combine(selected_date, time.min, tzinfo=MSK)
        where = """
            m.tournament_id = %s AND m.status IN %s
            AND m.kickoff_time >= %s AND m.kickoff_time < %s
        """
        params = (tid, VISIBLE_MATCH_STATUSES, midnight, midnight + timedelta(days=1))
    else:
        # Other tournaments retain the month accordion and its existing history window.
        where = """
            (m.kickoff_time IS NULL OR COALESCE(m.status, '') <> 'FINISHED'
             OR m.kickoff_time >= GREATEST(%s, CURRENT_TIMESTAMP - INTERVAL '14 days'))
            AND (%s IS NULL OR m.tournament_id = %s OR m.tournament_id IS NULL)
        """
        params = (START_DATE.isoformat(), tid, tid)

    cur.execute(f"""
        SELECT m.id, m.home_team, m.away_team, m.kickoff_time, m.deadline,
               m.status, m.league, m.tournament_id, m.home_score, m.away_score,
               m.playoff_stage_manual, m.playoff_stage_auto, m.api_match_id,
               t.name, m.match_category
        FROM matches m
        LEFT JOIN tournaments t ON t.id = m.tournament_id
        WHERE {where}
        ORDER BY m.kickoff_time NULLS LAST, m.id
    """, params)
    return cur.fetchall(), match_dates, selected_date
