from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

import config
from game.engine import GameEngine


def test_daily_life_controls_consume_supplies(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_DB", tmp_path / "daily.db")
    st.cache_resource.clear()
    try:
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=30).run()
        next(b for b in app.button if b.label == "Enter the world").click().run()
        assert not app.exception
        assert app.table
        app.button(key="daily-eat").click().run()
        assert not app.exception
        assert app.button(key="daily-eat").label == "Eat food (4)"
        assert app.button(key="daily-eat").disabled
        app.button(key="daily-drink").click().run()
        assert not app.exception
        assert app.button(key="daily-drink").label == "Drink water (4)"
        assert app.button(key="daily-drink").disabled
        app.button(key="daily-rest").click().run()
        assert not app.exception
        assert any("16:00" in x.value for x in app.subheader)
    finally:
        st.cache_resource.clear()

def test_local_food_shortage_is_visible_with_a_restock_hint(tmp_path, monkeypatch):
    engine = GameEngine.open(tmp_path / "shortage.db", 42)
    world = engine.create_world()
    market = engine.market_for_location(world, "Azure Village")
    engine.db.execute(
        "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
        (market["market_id"],),
    )
    monkeypatch.setattr(GameEngine, "open", lambda *args, **kwargs: engine)
    monkeypatch.setattr(config, "DEFAULT_DB", tmp_path / "shortage.db")
    st.cache_resource.clear()
    try:
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=30).run()
        next(b for b in app.button if b.label == "Enter the world").click().run()
        assert not app.exception
        assert any(
            "No food is available in Azure Village" in item.value
            and "selling it here can restock" in item.value
            for item in app.warning
        )
    finally:
        st.cache_resource.clear()
        engine.db.close()


def test_settlement_food_news_uses_exact_location_prefix(tmp_path, monkeypatch):
    engine = GameEngine.open(tmp_path / "settlement-news.db", 42)
    world = engine.create_world()
    character_id = engine.create_character(
        world, "Wei", 18, "Human", "Azure Village", "Farmer", "Farmer"
    )
    location = engine.db.one(
        "SELECT location_id FROM locations WHERE world_id = ? AND name = ?",
        (world, "Azure Village"),
    )
    engine.db.execute(
        "UPDATE locations SET name = 'A_B' WHERE location_id = ?",
        (location["location_id"],),
    )
    engine.db.execute(
        "INSERT INTO economic_events "
        "(economic_event_id, world_id, kind, text, severity, created_day) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("event-exact", world, "food_shortage", "A_B: The local harvest is short.", 1, 0),
    )
    engine.db.execute(
        "INSERT INTO economic_events "
        "(economic_event_id, world_id, kind, text, severity, created_day) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("event-wildcard", world, "food_shortage", "AXB: A different settlement is short.", 1, 0),
    )
    monkeypatch.setattr(GameEngine, "open", lambda *args, **kwargs: engine)
    monkeypatch.setattr(config, "DEFAULT_DB", tmp_path / "settlement-news.db")
    st.cache_resource.clear()
    try:
        app = AppTest.from_file(
            Path(__file__).resolve().parents[1] / "app.py", default_timeout=30
        )
        app.session_state["character_id"] = character_id
        app.run()
        assert not app.exception
        visible = [item.value for item in app.markdown]
        assert any("A_B: The local harvest is short." in value for value in visible)
        assert not any("AXB: A different settlement is short." in value for value in visible)
    finally:
        st.cache_resource.clear()
        engine.db.close()
