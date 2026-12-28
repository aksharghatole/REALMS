from game.engine import GameEngine


def test_only_living_healthy_local_farmers_produce_market_food(tmp_path):
    engine = GameEngine.open(tmp_path / "farmer-production-eligibility.db", 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        farmer = engine.db.one(
            "SELECT npc_id FROM npcs WHERE world_id = ? AND location_id = ? "
            "AND profession = 'Farmer' ORDER BY npc_id LIMIT 1",
            (world, market["location_id"]),
        )
        assert farmer is not None

        # Remove other residents from this settlement so no meal or relief
        # shipment can obscure the farmer-production measurement.
        engine.db.execute(
            "UPDATE npcs SET alive = 0 WHERE world_id = ? AND location_id = ?",
            (world, market["location_id"]),
        )
        engine.db.execute(
            "UPDATE npcs SET alive = 1, health = 29, wealth = 0 WHERE npc_id = ?",
            (farmer["npc_id"],),
        )
        before = engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )["quantity"]

        engine.simulate_economy(world, 1)

        injured_stock = engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )["quantity"]
        assert injured_stock == before

        # Health 30 is the documented threshold for productive work.
        engine.db.execute(
            "UPDATE npcs SET health = 30 WHERE npc_id = ?",
            (farmer["npc_id"],),
        )
        engine.simulate_economy(world, 1)

        recovered_stock = engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )["quantity"]
        assert recovered_stock == before + 1

        # A dead farmer must not contribute on a later day.
        engine.db.execute(
            "UPDATE npcs SET alive = 0 WHERE npc_id = ?",
            (farmer["npc_id"],),
        )
        engine.simulate_economy(world, 1)
        dead_stock = engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )["quantity"]
        assert dead_stock == recovered_stock
    finally:
        engine.db.close()


def test_empty_market_keeps_stock_nonnegative_and_price_within_scarcity_cap(tmp_path):
    engine = GameEngine.open(tmp_path / "empty-market-bounds.db", 43)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        engine.db.execute(
            "UPDATE npcs SET alive = 0 WHERE world_id = ? AND location_id = ?",
            (world, market["location_id"]),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 100, "
            "base_value = 7 WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )

        engine.simulate_economy(world, 1)

        inventory = engine.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )["quantity"]
        price = engine.db.one(
            "SELECT supply, stockpile, scarcity, base_value, unit_price "
            "FROM market_prices WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        assert inventory == 0
        assert price["supply"] == 0
        assert price["stockpile"] == 0
        assert 0 <= price["scarcity"] <= 100
        assert price["base_value"] <= price["unit_price"] <= price["base_value"] * 2
    finally:
        engine.db.close()
