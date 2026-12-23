from game.engine import GameEngine


def test_journal_keeps_observations_private_and_persistent(tmp_path):
    database = tmp_path / "journal-observations.db"
    engine = GameEngine.open(database, 71)
    world = engine.create_world()
    first = engine.create_character(world, "Lin", profession="Scholar")
    second = engine.create_character(world, "Mei", profession="Farmer")

    engine.log(world, first, "personal", "Lin studied the old observatory.", 2)
    engine.log(world, second, "personal", "Mei harvested the southern field.", 2)
    engine.tick.advance(world, 24)
    engine.log(world, first, "travel", "Lin reached Eastern Market.", 2)

    journal = engine.journal(first)
    assert [event["text"] for event in journal["events"]] == [
        "Lin reached Eastern Market.",
        "Lin studied the old observatory.",
        "Lin begins an ordinary life in Azure Village.",
    ]
    assert len(journal["event_groups"]) == 2
    assert journal["event_groups"][0]["date"] > journal["event_groups"][1]["date"]
    assert all(
        event["text"] != "Mei harvested the southern field."
        for event in journal["events"]
    )

    engine.db.close()
    reopened = GameEngine.open(database, 71)
    try:
        persisted = reopened.journal(first)
        assert [event["text"] for event in persisted["events"]] == [
            "Lin reached Eastern Market.",
            "Lin studied the old observatory.",
        "Lin begins an ordinary life in Azure Village.",
        ]
        assert len(persisted["event_groups"]) == 2
    finally:
        reopened.db.close()
