from game.engine import GameEngine


def _run_food_economy(tmp_path, mode):
    engine = GameEngine.open(tmp_path / f"multi-settlement-{mode}.db", 611)
    try:
        world = engine.create_world()
        locations = engine.db.all(
            "SELECT location_id, name FROM locations WHERE world_id = ? ORDER BY name",
            (world,),
        )
        assert len(locations) >= 2

        # Give every discovered settlement its own canonical market before the
        # long run, including hamlets that do not yet have a market.
        for location in locations:
            engine.economy.market_for_location(world, location["name"])

        engine.db.execute(
            "UPDATE npcs SET wealth = 0, hunger = 50, fatigue = 20 "
            "WHERE world_id = ? AND alive = 1",
            (world,),
        )

        if mode == "batch":
            engine.tick.advance(world, 30 * 24)
        else:
            for _ in range(30):
                engine.tick.advance(world, 24)

        date = tuple(engine.db.one(
            "SELECT year, month, day, hour FROM worlds WHERE world_id = ?",
            (world,),
        ))
        residents = [
            tuple(row)
            for row in engine.db.all(
                "SELECT n.name, l.name, n.profession, n.wealth, n.hunger, n.fatigue, n.alive "
                "FROM npcs n LEFT JOIN locations l ON l.location_id = n.location_id "
                "WHERE n.world_id = ? ORDER BY n.name, l.name",
                (world,),
            )
        ]
        inventory = [
            tuple(row)
            for row in engine.db.all(
                "SELECT m.name, i.good, i.quantity FROM market_inventory i "
                "JOIN markets m ON m.market_id = i.market_id "
                "WHERE m.world_id = ? ORDER BY m.name, i.good",
                (world,),
            )
        ]
        prices = [
            tuple(row)
            for row in engine.db.all(
                "SELECT m.name, p.good, p.supply, p.demand, p.stockpile, "
                "p.scarcity, p.base_value, p.unit_price "
                "FROM market_prices p JOIN markets m ON m.market_id = p.market_id "
                "WHERE m.world_id = ? ORDER BY m.name, p.good",
                (world,),
            )
        ]

        assert len({row[0] for row in inventory}) >= 2
        assert all(quantity >= 0 for _, _, quantity in inventory)
        assert all(
            supply >= 0
            and demand >= 0
            and stockpile >= 0
            and 0 <= scarcity <= 100
            and base_value <= unit_price <= base_value * 2
            for _, _, supply, demand, stockpile, scarcity, base_value, unit_price in prices
        )
        assert all(wealth >= 0 and 0 <= hunger <= 100 for _, _, _, wealth, hunger, _, _ in residents)

        return date, residents, inventory, prices
    finally:
        engine.db.close()


def test_long_batched_food_simulation_matches_daily_across_discovered_settlements(tmp_path):
    batched = _run_food_economy(tmp_path, "batch")
    daily = _run_food_economy(tmp_path, "daily")

    assert batched == daily
