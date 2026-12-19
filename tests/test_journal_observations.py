from game.engine import GameEngine


def test_observed_journal_groups_dates_and_isolates_characters_after_reload(tmp_path):
    path = tmp_path / "journal.db"
    engine = GameEngine.open(path, 42)
    try:
        world = engine.create_world()
        first = engine.create_character(world, "Mei")
        second = engine.create_character(world, "Lin")
        engine.db.execute("UPDATE worlds SET year = 1, month = 12, day = 30 WHERE world_id = ?", (world,))
        engine.log(world, first, "personal", "The village market is quiet.")
        engine.db.execute("UPDATE worlds SET year = 2, month = 1, day = 1 WHERE world_id = ?", (world,))
        engine.log(world, first, "personal", "A new season begins.")
        engine.log(world, first, "personal", "I return to the market.")
        engine.log(world, second, "personal", "Private event.")
        engine.log(world, None, "world", "Unobserved world event.")
    finally:
        engine.db.close()

    reopened = GameEngine.open(path, 42)
    try:
        groups = reopened.journal(first)["event_groups"]
        assert groups[0] == {
            "date": (2, 1, 1),
            "events": ["I return to the market.", "A new season begins."],
        }
        assert groups[1] == {
            "date": (1, 12, 30),
            "events": ["The village market is quiet."],
        }
        observed = [event for group in groups for event in group["events"]]
        assert "Private event." not in observed
        assert "Unobserved world event." not in observed
        assert "Private event." in reopened.journal(second)["event_groups"][0]["events"]
    finally:
        reopened.db.close()
