def get_admin_match_counts(cur, tournament, league):
    """Return total and finished match counts for a single tournament."""
    if not tournament:
        return 0, 0
    cur.execute(
        """
        SELECT COUNT(*), COUNT(*) FILTER (WHERE status = 'FINISHED')
        FROM matches
        WHERE tournament_id = %s AND league = %s
        """,
        (tournament["id"], league),
    )
    total, finished = cur.fetchone() or (0, 0)
    return total or 0, finished or 0
