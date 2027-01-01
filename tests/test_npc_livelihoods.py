from game.engine import GameEngine


def snapshot(engine, world):
    return [tuple(row) for row in engine.db.all(
        "SELECT name, wealth, hunger, fatigue, routine, alive FROM npcs WHERE world_id = ? ORDER BY name", (world,)
    )]


def test_npc_livelihoods_match_daily_and_batched_time(tmp_path):
    results = []
    for mode in ("batch", "daily"):
        engine = GameEngine.open(tmp_path / f"{mode}.db", 42)
        try:
            world = engine.create_world()
            # This test isolates livelihood wages/rest; resident market meals are
            # covered by the economy integration tests.
            engine.tick.economic_step = None
            engine.db.execute("UPDATE npcs SET wealth = 5, hunger = 60, fatigue = 50 WHERE world_id = ?", (world,))
            engine.db.execute("UPDATE npcs SET health = 20 WHERE world_id = ? AND profession = 'Doctor'", (world,))
            engine.db.execute("UPDATE npcs SET alive = 0 WHERE world_id = ? AND profession = 'Guard'", (world,))
            if mode == "batch":
                engine.tick.advance(world, 10 * 24)
            else:
                for _ in range(10):
                    engine.tick.advance(world, 24)
            results.append(snapshot(engine, world))
            merchant = engine.db.one("SELECT wealth, hunger, fatigue FROM npcs WHERE world_id = ? AND profession = 'Merchant'", (world,))
            assert tuple(merchant) == (25, 100, 10)
            doctor = engine.db.one("SELECT wealth, hunger, fatigue FROM npcs WHERE world_id = ? AND profession = 'Doctor'", (world,))
            assert tuple(doctor) == (0, 60, 10)
            guard = engine.db.one("SELECT wealth, hunger, fatigue FROM npcs WHERE world_id = ? AND profession = 'Guard'", (world,))
            assert tuple(guard) == (5, 60, 50)
        finally:
            engine.db.close()
    assert results[0] == results[1]


def test_injured_farmer_stops_earning_but_recovered_farmer_resumes(tmp_path):
    engine = GameEngine.open(tmp_path / "farmer-health.db", 43)
    try:
        world = engine.create_world()
        engine.tick.economic_step = None
        farmer = engine.db.one(
            "SELECT npc_id FROM npcs WHERE world_id = ? AND profession = 'Farmer' ORDER BY npc_id LIMIT 1",
            (world,),
        )
        assert farmer is not None
        npc_id = farmer["npc_id"]
        engine.db.execute(
            "UPDATE npcs SET wealth = 10, hunger = 50, fatigue = 40, health = 29 WHERE npc_id = ?",
            (npc_id,),
        )

        engine.tick.advance(world, 24)

        injured_after = engine.db.one(
            "SELECT wealth, hunger, fatigue FROM npcs WHERE npc_id = ?", (npc_id,)
        )
        assert tuple(injured_after) == (9, 55, 36)

        # The same resident crosses the documented health threshold; no second
        # seeded farmer is required for this boundary regression.
        engine.db.execute(
            "UPDATE npcs SET wealth = 10, hunger = 50, fatigue = 40, health = 30 WHERE npc_id = ?",
            (npc_id,),
        )
        engine.tick.advance(world, 24)
        recovered_after = engine.db.one(
            "SELECT wealth, hunger, fatigue FROM npcs WHERE npc_id = ?", (npc_id,)
        )
        assert tuple(recovered_after) == (10, 55, 36)


def test_injured_resident_exhausts_savings_and_cannot_buy_market_meals(tmp_path):
    engine = GameEngine.open(tmp_path / "injured-savings-depletion.db", 44)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        engine.db.execute(
            "INSERT INTO npcs "
            "(npc_id, world_id, name, age, sex, species, location_id, profession, "
            "wealth, hunger, health, alive) "
            "VALUES ('injured-saver', ?, 'Injured Resident', 30, 'F', 'Human', ?, "
            "'Farmer', 1, 20, 29, 1)",
            (world, market["location_id"]),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 5 "
            "WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 5, stockpile = 5, demand = 0, "
            "base_value = 3, unit_price = 3 "
            "WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )

        # The injured resident has no wages, spends the final coin on upkeep,
        # and then cannot afford meals despite food remaining in the market.
        engine.tick.advance(world, 2 * 24)

        resident = engine.db.one(
            "SELECT wealth, hunger, health FROM npcs WHERE npc_id = 'injured-saver'"
        )
        assert tuple(resident) == (0, 30, 29)
        assert engine.economy.market_food_stock(market["market_id"]) == 5
        assert engine.db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage' AND resolved_day IS NULL",
            (world,),
        )["count"] == 1
    finally:
        engine.db.close()
