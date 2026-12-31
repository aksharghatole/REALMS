from game.engine import GameEngine


def test_injured_resident_spends_savings_before_becoming_food_insecure(tmp_path):
    engine = GameEngine.open(tmp_path / "injured-resident-savings.db", 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]

        # Isolate one injured farmer: below the work threshold, but still alive
        # and therefore still dependent on the local food market.
        engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        engine.db.execute(
            "INSERT INTO npcs "
            "(npc_id, world_id, name, age, sex, species, location_id, profession, "
            "wealth, hunger, health, alive) "
            "VALUES ('injured-saver', ?, 'Injured Farmer', 40, 'F', 'Human', ?, "
            "'Farmer', 2, 40, 29, 1)",
            (world, location_id),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )

        # Two coins cover two days of upkeep. With no work income and no
        # affordable meals, the resident's savings reach zero before hunger rises.
        engine.tick.advance(world, 3 * 24)

        resident = engine.db.one(
            "SELECT wealth, hunger, health, alive FROM npcs WHERE npc_id = 'injured-saver'"
        )
        assert tuple(resident) == (0, 55, 29, 1)

        # The non-working settlement receives only one emergency unit per day;
        # the injured resident cannot buy it, so stock remains bounded and nonnegative.
        assert engine.economy.market_food_stock(market_id) == 3
        assert engine.db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage' AND resolved_day IS NULL",
            (world,),
        )["count"] == 1
        assert engine.db.one(
            "SELECT COUNT(*) AS count FROM trade_transactions WHERE world_id = ?",
            (world,),
        )["count"] == 0
    finally:
        engine.db.close()
