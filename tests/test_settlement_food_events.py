from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

import config
from game.engine import GameEngine


def prepare_shortage(engine, world_id, market):
    engine.db.execute(
        "UPDATE npcs SET profession = 'Guard', wealth = 0 WHERE world_id = ? AND location_id = ? AND alive = 1",
        (world_id, market["location_id"]),
    )
    engine.db.execute(
        "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
        (market["market_id"],),
    )
    engine.db.execute(
        "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
        "WHERE market_id = ? AND good = 'food'",
        (market["market_id"],),
    )
    engine.simulate_economy(world_id, 1)


def test_shortage_events_are_deduplicated_then_resolved_on_recovery(tmp_path):
    engine = GameEngine.open(tmp_path / "food-events.db", 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        prepare_shortage(engine, world, market)

        shortage = engine.db.all(
            "SELECT * FROM economic_events WHERE world_id = ? AND kind = 'food_shortage'",
            (world,),
        )
        assert len(shortage) == 1
        assert shortage[0]["resolved_day"] is None
        assert "could not obtain a meal" in shortage[0]["text"]

        # Another day of unmet need must not create duplicate open alerts.
        engine.simulate_economy(world, 1)
        assert engine.db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage'",
            (world,),
        )["count"] == 1

        # Replenish the local market and restore purchasing power.
        engine.db.execute(
            "UPDATE npcs SET wealth = 1000 WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, market["location_id"]),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 100 WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 100, stockpile = 100, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        engine.simulate_economy(world, 1)

        resolved = engine.db.one(
            "SELECT resolved_day FROM economic_events WHERE economic_event_id = ?",
            (shortage[0]["economic_event_id"],),
        )
        assert resolved["resolved_day"] is not None
        recovery = engine.db.all(
            "SELECT * FROM economic_events WHERE world_id = ? AND kind = 'food_recovery'",
            (world,),
        )
        assert len(recovery) == 1
        assert "obtained their meals again" in recovery[0]["text"]

        # The recovery rumor is shared with local residents, with bounded history.
        local_npcs = engine.db.one(
            "SELECT COUNT(*) AS count FROM npcs WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, market["location_id"]),
        )["count"]
        knowledge = engine.db.all(
            "SELECT npc_id, content, source, truth_status FROM npc_knowledge "
            "WHERE world_id = ? AND subject = 'settlement_food'",
            (world,),
        )
        assert len(knowledge) >= local_npcs * 2
        assert all(row["source"] == "market rumor" and row["truth_status"] == "fact" for row in knowledge)
        assert any("could not obtain a meal" in row["content"] for row in knowledge)
        assert any("obtained their meals again" in row["content"] for row in knowledge)

        engine.simulate_economy(world, 1)
        assert engine.db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_recovery'",
            (world,),
        )["count"] == 1
    finally:
        engine.db.close()


def test_settlement_food_news_and_local_word_render_in_streamlit(tmp_path, monkeypatch):
    path = tmp_path / "food-news-ui.db"
    engine = GameEngine.open(path, 42)
    world = engine.create_world()
    market = engine.market_for_location(world, "Azure Village")
    prepare_shortage(engine, world, market)

    monkeypatch.setattr(GameEngine, "open", lambda *args, **kwargs: engine)
    monkeypatch.setattr(config, "DEFAULT_DB", path)
    st.cache_resource.clear()
    try:
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=30).run()
        next(button for button in app.button if button.label == "Enter the world").click().run()
        assert not app.exception
        assert any("Settlement food news" in item.value for item in app.subheader)
        assert any("Local word:" in item.value for item in app.caption)
        assert any("could not obtain a meal" in item.value for item in app.markdown)
    finally:
        st.cache_resource.clear()
        engine.db.close()


def test_food_rumor_history_stays_bounded_across_repeated_shortages_and_recoveries(tmp_path):
    engine = GameEngine.open(tmp_path / "bounded-food-rumors.db", 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        location_id = market["location_id"]
        db = engine.db
        db.execute(
            "UPDATE npcs SET profession = 'Guard', wealth = 0 WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, location_id),
        )

        for _ in range(3):
            db.execute(
                "UPDATE npcs SET wealth = 0 WHERE world_id = ? AND location_id = ? AND alive = 1",
                (world, location_id),
            )
            db.execute(
                "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )
            db.execute(
                "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
                "WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )
            engine.tick.advance(world, 24)

            db.execute(
                "UPDATE npcs SET wealth = 1000 WHERE world_id = ? AND location_id = ? AND alive = 1",
                (world, location_id),
            )
            db.execute(
                "UPDATE market_inventory SET quantity = 100 WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )
            db.execute(
                "UPDATE market_prices SET supply = 100, stockpile = 100, demand = 0 "
                "WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )
            engine.tick.advance(world, 24)

        residents = db.all(
            "SELECT npc_id FROM npcs WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, location_id),
        )
        for resident in residents:
            assert db.one(
                "SELECT COUNT(*) AS count FROM npc_knowledge "
                "WHERE npc_id = ? AND subject = 'settlement_food'",
                (resident["npc_id"],),
            )["count"] <= 3

        assert db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage' AND resolved_day IS NULL",
            (world,),
        )["count"] == 0
        assert db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage'",
            (world,),
        )["count"] == 3
        assert db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_recovery'",
            (world,),
        )["count"] == 3
    finally:
        engine.db.close()



def test_player_food_sale_replenishes_a_depleted_settlement_and_resolves_shortage(tmp_path):
    engine = GameEngine.open(tmp_path / "player-food-recovery.db", 42)
    try:
        world = engine.create_world()
        db = engine.db
        # World creation seeds NPC residents, not a player character.
        # Create the trader through the normal character lifecycle before
        # exercising the player's market transaction.
        character_id = engine.create_character(world, "Food Trader", origin="Azure Village")
        player = db.one(
            "SELECT character_id, location_id, wealth FROM characters "
            "WHERE character_id = ? AND world_id = ? AND alive = 1",
            (character_id, world),
        )
        location = db.one(
            "SELECT name FROM locations WHERE location_id = ?",
            (player["location_id"],),
        )
        market = engine.market_for_location(world, location["name"])
        market_id = market["market_id"]
        event_prefix = f"{location['name']}: "

        # Make this a controlled shortage with no productive farmers or
        # purchasing power, then let the authoritative economy record it.
        db.execute(
            "UPDATE npcs SET profession = 'Guard', wealth = 0 "
            "WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, player["location_id"]),
        )
        db.execute(
            "UPDATE market_inventory SET quantity = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 10 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        engine.simulate_economy(world, 1)
        assert db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage' AND resolved_day IS NULL "
            "AND substr(text, 1, ?) = ?",
            (world, len(event_prefix), event_prefix),
        )["count"] == 1

        db.execute(
            "INSERT INTO inventories (character_id, item, quantity) "
            "VALUES (?, 'Food', 10) "
            "ON CONFLICT(character_id, item) DO UPDATE SET quantity = 10",
            (player["character_id"],),
        )
        db.execute(
            "UPDATE npcs SET wealth = 1000 "
            "WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, player["location_id"]),
        )
        # Remove the bounded relief shipment so the player's sale is the
        # only source of food entering the depleted market in this assertion.
        db.execute(
            "UPDATE market_inventory SET quantity = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 10 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )

        sale = engine.economy.sell_item(player["character_id"], "food", 10)

        assert sale["quantity"] == 10
        assert sale["total_value"] == 60
        assert engine.economy.market_food_stock(market_id) == 10
        assert engine.market_price(world, market_id, "food")["unit_price"] == 3
        assert db.one(
            "SELECT quantity FROM inventories WHERE character_id = ? AND item = 'Food'",
            (player["character_id"],),
        )["quantity"] == 0
        assert db.one(
            "SELECT wealth FROM characters WHERE character_id = ?",
            (player["character_id"],),
        )["wealth"] == player["wealth"] + 60

        # The next world-economy step consumes the newly available food and
        # records recovery against the previously open shortage.
        engine.simulate_economy(world, 1)
        assert db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage' AND resolved_day IS NULL "
            "AND substr(text, 1, ?) = ?",
            (world, len(event_prefix), event_prefix),
        )["count"] == 0
        assert db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_recovery' AND substr(text, 1, ?) = ?",
            (world, len(event_prefix), event_prefix),
        )["count"] == 1
    finally:
        engine.db.close()
