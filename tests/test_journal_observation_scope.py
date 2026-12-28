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

def test_journal_ui_groups_observed_events_by_date_and_known_location(tmp_path, monkeypatch):
    import streamlit as st
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    import config

    database = tmp_path / "journal-ui.db"
    engine = GameEngine.open(database, 73)
    world = engine.create_world()
    character_id = engine.create_character(world, "Sora", profession="Scholar")
    location = engine.db.one(
        "SELECT location_id, name FROM locations WHERE world_id = ? ORDER BY name LIMIT 1",
        (world,),
    )
    engine.db.execute(
        "UPDATE characters SET location_id = ? WHERE character_id = ?",
        (location["location_id"], character_id),
    )
    engine.log(world, character_id, "personal", "A sealed letter arrived.")
    engine.log(world, None, "world", "A distant battle nobody witnessed.")

    monkeypatch.setattr(GameEngine, "open", lambda *args, **kwargs: engine)
    monkeypatch.setattr(config, "DEFAULT_DB", database)
    st.cache_resource.clear()
    try:
        app = AppTest.from_file(
            Path(__file__).resolve().parents[1] / "app.py",
            default_timeout=30,
        )
        app.session_state["character_id"] = character_id
        app.run()
        assert not app.exception
        assert any(
            "Observed · Year 1, Month 1, Day 1 · " + location["name"] == item.value
            for item in app.caption
        )
        assert any("A sealed letter arrived." in item.value for item in app.markdown)
        assert all(
            "A distant battle nobody witnessed." not in item.value
            for item in app.markdown
        )
    finally:
        st.cache_resource.clear()
        engine.db.close()
