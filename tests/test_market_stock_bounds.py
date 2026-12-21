from game.engine import GameEngine


def test_depleted_market_stock_stays_nonnegative_and_price_stays_bounded(tmp_path):
    engine = GameEngine.open(tmp_path / "market-bounds.db", 42)
    try:
        world = engine.create_world()
        locations = engine.db.all(
            "SELECT name FROM locations WHERE world_id = ? ORDER BY name LIMIT 2",
            (world,),
        )
        assert len(locations) == 2

        depleted = engine.economy.market_for_location(world, locations[0]["name"])
        separate = engine.economy.market_for_location(world, locations[1]["name"])
        initial_separate = engine.economy.market_food_stock(separate["market_id"])
        price = engine.economy.market_price(world, depleted["market_id"], "food")

        engine.economy.adjust_market_supply(
            world,
            depleted["market_id"],
            "food",
            -price["supply"] - 25,
            demand_delta=price["demand"],
        )

        depleted_price = engine.economy.market_price(world, depleted["market_id"], "food")
        assert engine.economy.market_food_stock(depleted["market_id"]) == 0
        assert depleted_price["supply"] == 0
        assert depleted_price["scarcity"] == 100
        assert price["base_value"] <= depleted_price["unit_price"] <= price["base_value"] * 2
        assert engine.economy.market_food_stock(separate["market_id"]) == initial_separate

        engine.economy.adjust_market_supply(world, depleted["market_id"], "food", 3)
        recovered_price = engine.economy.market_price(world, depleted["market_id"], "food")
        assert engine.economy.market_food_stock(depleted["market_id"]) == 3
        assert recovered_price["unit_price"] <= depleted_price["unit_price"]
    finally:
        engine.db.close()
