def save_prediction_before_deadline(cur, user_id, match_id, tournament_id, home_goals, away_goals):
    """Atomically insert/update one prediction only while the DB deadline is still open."""
    # Wait for schedule changes before taking the write statement's snapshot.
    # Shared locks allow other players to submit for the same match.
    cur.execute(
        "SELECT id FROM matches WHERE id = %s AND tournament_id = %s FOR SHARE",
        (match_id, tournament_id),
    )
    cur.execute(
        """
        INSERT INTO predictions
            (user_id, match_id, tournament_id, home_goals, away_goals)
        SELECT %s, %s, %s, %s, %s
        FROM matches m
        WHERE m.id = %s AND m.tournament_id = %s
          AND clock_timestamp() < m.deadline
        ON CONFLICT (user_id, match_id, tournament_id)
        DO UPDATE SET
            home_goals = EXCLUDED.home_goals,
            away_goals = EXCLUDED.away_goals
        WHERE (
            SELECT clock_timestamp() < m.deadline
            FROM matches m
            WHERE m.id = %s
        )
        RETURNING 1
        """,
        (
            user_id,
            match_id,
            tournament_id,
            home_goals,
            away_goals,
            match_id,
            tournament_id,
            match_id,
        ),
    )
    return cur.fetchone() is not None
