"""Fixture writer for the disposable CI database, never production."""
import json
import os
from pathlib import Path
import sys
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def seed_schedule(cur):
    msk = ZoneInfo("Europe/Moscow")
    today = datetime.now(msk).date()
    rpl_offsets = [-90, -60, -45, -30, -22, -9, 0, 1, 7, 60]
    cup_offsets = [-31, 1, 45]

    def tournament(name):
        cur.execute(
            "INSERT INTO tournaments(name,is_active,start_date) VALUES(%s,1,%s) RETURNING id",
            (name, (today - timedelta(days=100)).isoformat()),
        )
        return cur.fetchone()[0]

    def match(tid, league, offset, home, away, hour=18, minute=0, status=None):
        day = today + timedelta(days=offset)
        kickoff = datetime.combine(day, time(hour, minute), tzinfo=msk)
        status = status or ("FINISHED" if offset < 0 else "SCHEDULED")
        cur.execute("""
            INSERT INTO matches(tournament_id,league,home_team,away_team,kickoff_time,deadline,
                                status,home_score,away_score,round_number)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
        """, (tid, league, home, away, kickoff, kickoff - timedelta(hours=5), status,
              1 if status == "FINISHED" else None, 0 if status == "FINISHED" else None,
              rpl_offsets.index(offset) + 1 if league == "rpl" else None))
        return cur.fetchone()[0]

    tid = tournament("Чемпионат России 🇷🇺")
    cup_tid = tournament("Кубок России")
    # The first kickoff falls on the previous UTC date; both games share a Moscow day.
    first_ids = [
        match(tid, "rpl", -90, "Крылья Советов", "Локомотив", 0, 15),
        match(tid, "rpl", -90, "Ростов", "ЦСКА", 21),
    ]
    for offset in rpl_offsets[1:]:
        if offset != 1:
            match(tid, "rpl", offset, "Рубин", "Ростов")
    mid = match(tid, "rpl", 1, "Зенит", "ЦСКА")
    for offset in cup_offsets:
        match(cup_tid, "rcup", offset, "Волна", "Балтика")
    match(cup_tid, "rcup", 100, "Волга", "Рубин", status="CANCELLED")
    # A full matchday makes the cards scroll behind the day picker in both tournaments.
    for tournament_id, league in ((tid, "rpl"), (cup_tid, "rcup")):
        match(tournament_id, league, 1, "Акрон", "Рубин", 19)
        match(tournament_id, league, 1, "Крылья Советов", "Ростов", 20)
        match(tournament_id, league, 1, "Локомотив", "Краснодар", 21)

    def dates(offsets):
        return [(today + timedelta(days=offset)).isoformat() for offset in offsets]

    return {
        "username": "browser_" + uuid.uuid4().hex[:12],
        "tid": tid, "cup_tid": cup_tid, "mid": mid, "first_ids": first_ids,
        "today": today.isoformat(), "tomorrow": dates([1])[0],
        "rpl_dates": dates(rpl_offsets), "cup_dates": dates(cup_offsets),
    }


def main():
    dsn = os.getenv("AUTO_RESULTS_TEST_DATABASE_URL")
    if not dsn:
        raise RuntimeError("explicit_disposable_test_database_required")
    conn = psycopg2.connect(dsn)
    path = Path("test-results/site-journey/fixture.json")
    try:
        with conn.cursor() as cur:
            if sys.argv[1] == "seed":
                fixture = seed_schedule(cur)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(fixture))
            else:
                fixture = json.loads(path.read_text())
                cur.execute("UPDATE matches SET status='FINISHED',home_score=2,away_score=1,kickoff_time=NOW()-interval '1 day',deadline=NOW()-interval '26 hours' WHERE id=%s", (fixture["mid"],))
                from app.services.scoring_recalculation_service import recalc_match_points
                recalc_match_points(fixture["mid"], fixture["tid"], conn=conn, cur=cur, emit_result_event=False)
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
