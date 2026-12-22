"""Russian Cup Actions against temporary tables on CI's disposable PostgreSQL."""
import os

import psycopg2
import pytest

from app import create_app
from app.routes import agent_api, agent_confirmations
from app.services.russian_cup_team_catalog import RUSSIAN_CUP_TEAM_ALIASES, match_russian_cup_team


BASE = "/api/agent/v1/russian-cup"
PAIRS = [
    ("СКА-Хабаровск", "Акрон"),
    ("Волна", "Балтика"),
    ("Волга", "Рубин"),
    ("Нижний Новгород", "Факел"),
    ("Спартак", "Динамо"),
]


def test_catalog_is_complete_and_aliases_round_trip():
    original = {
        "Спартак", "Динамо", "Динамо Мх", "ЦСКА", "Зенит", "Локомотив",
        "Краснодар", "Ахмат", "Ростов", "Рубин", "Крылья Советов", "Оренбург",
        "Балтика", "Акрон", "Родина", "Факел",
    }
    assert original <= RUSSIAN_CUP_TEAM_ALIASES.keys()
    assert len(RUSSIAN_CUP_TEAM_ALIASES) == 101
    for team, aliases in RUSSIAN_CUP_TEAM_ALIASES.items():
        for alias in (team, *aliases):
            assert match_russian_cup_team(alias) == (team, "ready")
    for ambiguous in ("Металлург", "Победа"):
        assert match_russian_cup_team(ambiguous) == (None, "needs_review")


@pytest.fixture
def cup(monkeypatch):
    dsn = os.getenv("AUTO_RESULTS_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Disposable CI database required")
    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE tournaments (LIKE public.tournaments INCLUDING DEFAULTS)")
            cur.execute("CREATE TEMP TABLE matches (LIKE public.matches INCLUDING DEFAULTS)")
            cur.execute("""
                CREATE TEMP TABLE agent_write_confirmations (
                    id serial PRIMARY KEY, token_hash text, action text, payload_hash text,
                    not_before timestamptz, expires_at timestamptz, used_at timestamptz
                )
            """)
            cur.execute("INSERT INTO tournaments(id,name,is_active) VALUES(6,'Кубок России',1)")
        conn.commit()
        monkeypatch.setattr(agent_api, "get_db", lambda: conn)
        monkeypatch.setattr(agent_api, "close_db", lambda connection, cursor: cursor.close())
        monkeypatch.setattr(agent_confirmations, "CONFIRMATION_MIN_AGE_SECONDS", 0)
        monkeypatch.setenv("TOTISH_AGENT_TOKEN", "test-cup")
        client = create_app().test_client()
        client.environ_base["HTTP_AUTHORIZATION"] = "Bearer test-cup"
        yield client, conn
    finally:
        conn.close()


def test_regions_preview_reconcile_confirm_create_and_find(cup):
    client, conn = cup
    teams = client.get(BASE + "/teams").get_json()["teams"]
    assert teams == list(RUSSIAN_CUP_TEAM_ALIASES)
    matches = [
        dict(home_team=home, away_team=away, date="2099-12-31", time="19:00")
        for home, away in PAIRS
    ]

    def post(path, items, **other):
        return client.post(BASE + "/matches" + path, json={"matches": items, **other})

    invalid = dict(matches[0], home_team="Неизвестный клуб")
    assert post("/preview", [invalid]).status_code == 422
    assert post("/reconcile", [invalid]).get_json()["invalid_count"] == 1
    alt = dict(matches[0], home_team="ФК СКА–Хабаровск")
    assert post("/preview", [matches[0], alt]).status_code == 422
    assert post("/reconcile", [matches[0], alt]).get_json()["invalid_count"] == 1

    assert post("/reconcile", matches).get_json()["missing_count"] == len(matches)
    preview = post("/preview", matches).get_json()
    assert preview["ready_count"] == len(matches)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM matches")
        assert cur.fetchone() == (0,)
    assert post("", matches).status_code == 409
    aliases = [alt, dict(matches[1], home_team="Волна (Нижегородская область)"),
               dict(matches[2], home_team="Волга Ульяновск"),
               dict(matches[3], home_team="Пари НН"), matches[4]]
    created = post("", aliases, confirmation_handle=preview["confirmation_handle"])
    assert created.status_code == 201
    assert [(m["home_team"], m["away_team"]) for m in created.get_json()["matches"]] == PAIRS

    # Simulate a fixture previously entered through the free-text admin form.
    with conn.cursor() as cur:
        cur.execute("UPDATE matches SET home_team='Пари НН' WHERE home_team='Нижний Новгород'")
    reconciled = post("/reconcile", matches).get_json()
    assert reconciled["existing_count"] == len(matches)
    assert reconciled["missing_count"] == reconciled["invalid_count"] == 0
    assert post("/preview", matches).status_code == 422
    assert post("", matches).status_code == 422
    found = client.get(BASE + "/matches/find", query_string=aliases[3]).get_json()
    assert found["unique"] and found["matches"][0]["home_team"] == "Нижний Новгород"
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM matches")
        assert cur.fetchone() == (len(matches),)
