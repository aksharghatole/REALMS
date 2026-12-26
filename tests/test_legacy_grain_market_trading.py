from game.engine import GameEngine


def test_food_trading_uses_legacy_grain_inventory_without_splitting_stock(tmp_path):
    engine = GameEngine.open(tmp_path / "legacy-grain-market.db", 42)
    try:
        world = engine.create_world()
        character_id = engine.create_character(world, "Market Tester")
        location = engine.db.one(
            "SELECT location_id, name FROM locations WHERE world_id = ? ORDER BY name LIMIT 1",
            (world,),
        )
        engine.db.execute(
            "UPDATE characters SET location_id = ?, wealth = 100 WHERE character_id = ?",
            (location["location_id"], character_id),
        )
        market = engine.market_for_location(world, location["name"])
        market_id = market["market_id"]

        # Simulate a pre-canonical save: grain exists, but food does not.
        engine.db.execute(
            "DELETE FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 4 WHERE market_id = ? AND good = 'grain'",
            (market_id,),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 4, stockpile = 4 WHERE market_id = ? AND good = 'grain'",
            (market_id,),
        )

        bought = engine.economy.buy_item(character_id, "food", 1)
        assert bought["quantity"] == 1
        assert engine.economy.market_food_stock(market_id) == 3
        assert engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market_id,),
        ) is None

        sold = engine.economy.sell_item(character_id, "food", 1)
        assert sold["quantity"] == 1
        assert engine.economy.market_food_stock(market_id) == 4
        assert engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market_id,),
        ) is None
    finally:
        engine.db.close()
