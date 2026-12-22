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


def test_settlement_economy_matches_daily_and_batched_across_year_boundary(tmp_path):
    results = []
    for mode in ("batch", "daily"):
        engine = GameEngine.open(tmp_path / f"year-boundary-{mode}.db", 73)
        try:
            world = engine.create_world()
            # Begin four simulation days before the year rolls over.
            engine.db.execute(
                "UPDATE worlds SET year = 1, month = 12, day = 29, hour = 6 WHERE world_id = ?",
                (world,),
            )
            engine.db.execute(
                "UPDATE npcs SET wealth = 80, hunger = 40, fatigue = 20 WHERE world_id = ? AND alive = 1",
                (world,),
            )
            # Ensure every settlement has the same canonical market setup in
            # both runs, so this exercises the authoritative tick + economy.
            for location in engine.db.all(
                "SELECT name FROM locations WHERE world_id = ? ORDER BY name", (world,)
            ):
                engine.economy.market_for_location(world, location["name"])

            if mode == "batch":
                engine.tick.advance(world, 4 * 24)
            else:
                for _ in range(4):
                    engine.tick.advance(world, 24)

            date = engine.db.one(
                "SELECT year, month, day, hour FROM worlds WHERE world_id = ?", (world,)
            )
            npcs = [tuple(row) for row in engine.db.all(
                "SELECT npc_id, wealth, hunger, fatigue, alive FROM npcs "
                "WHERE world_id = ? ORDER BY npc_id", (world,)
            )]
            inventory = [tuple(row) for row in engine.db.all(
                "SELECT m.name, i.good, i.quantity FROM market_inventory i "
                "JOIN markets m ON m.market_id = i.market_id "
                "WHERE m.world_id = ? ORDER BY m.name, i.good", (world,)
            )]
            prices = [tuple(row) for row in engine.db.all(
                "SELECT m.name, p.good, p.supply, p.demand, p.unit_price, p.stockpile, p.scarcity "
                "FROM market_prices p JOIN markets m ON m.market_id = p.market_id "
                "WHERE m.world_id = ? ORDER BY m.name, p.good", (world,)
            )]
            results.append((tuple(date), npcs, inventory, prices))
            assert tuple(date) == (2, 1, 3, 6)
        finally:
            engine.db.close()

    assert results[0] == results[1]
