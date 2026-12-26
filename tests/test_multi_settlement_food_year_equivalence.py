from game.engine import GameEngine


def _food_economy_snapshot(engine, world, market_ids):
    markets = []
    for market_id in market_ids:
        price = engine.market_price(world, market_id, "food")
        market = engine.db.one(
            "SELECT wealth FROM markets WHERE market_id = ?", (market_id,)
        )
        markets.append(
            (
                engine.economy.market_food_stock(market_id),
                price["supply"],
                price["demand"],
                price["stockpile"],
                price["unit_price"],
                price["scarcity"],
                market["wealth"],
            )
        )
    residents = [
        tuple(row)
        for row in engine.db.all(
            "SELECT name, profession, wealth, age, alive "
            "FROM npcs WHERE world_id = ? ORDER BY npc_id",
            (world,),
        )
    ]
    return markets, residents


def test_multiple_settlement_food_markets_match_across_a_year_boundary(tmp_path):
    snapshots = []
    for mode in ("batched", "daily"):
        engine = GameEngine.open(tmp_path / f"{mode}.db", 42)
        try:
            world = engine.create_world()
            village = engine.market_for_location(world, "Azure Village")
            sect = engine.market_for_location(world, "Cloudstep Sect")
            markets = (village, sect)
            market_ids = tuple(market["market_id"] for market in markets)

            # Keep the fixture small and deterministic: one working farmer
            # supplies the village; the farmerless sect uses only its bounded
            # emergency shipment. Neither settlement can borrow the other's stock.
            engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
            for npc_id, name, profession, market in (
                ("village-farmer", "Village Farmer", "Farmer", village),
                ("sect-merchant", "Sect Merchant", "Merchant", sect),
            ):
                engine.db.execute(
                    "INSERT INTO npcs "
                    "(npc_id, world_id, name, age, sex, species, location_id, "
                    "profession, wealth, hunger, fatigue, health, alive) "
                    "VALUES (?, ?, ?, 30, 'F', 'Human', ?, ?, 100000, 10, 0, 100, 1)",
                    (npc_id, world, name, market["location_id"], profession),
                )

            for market_id in market_ids:
                engine.db.execute(
                    "UPDATE market_inventory SET quantity = 0 "
                    "WHERE market_id = ? AND good = 'food'",
                    (market_id,),
                )
                engine.db.execute(
                    "UPDATE market_prices SET supply = 0, stockpile = 0, "
                    "demand = 0, scarcity = 0, unit_price = base_value "
                    "WHERE market_id = ? AND good = 'food'",
                    (market_id,),
                )

            if mode == "batched":
                engine.tick.advance(world, 360 * 24)
            else:
                for _ in range(360):
                    engine.tick.advance(world, 24)

            snapshots.append(_food_economy_snapshot(engine, world, market_ids))

            # Each market balances its own daily production/relief against one
            # resident meal, with no negative stock or cross-settlement transfer.
            for market_id in market_ids:
                assert engine.economy.market_food_stock(market_id) == 0
                price = engine.market_price(world, market_id, "food")
                assert price["supply"] == 0
                assert price["scarcity"] == 0
        finally:
            engine.db.close()

    assert snapshots[0] == snapshots[1]
