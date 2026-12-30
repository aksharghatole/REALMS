from game.engine import GameEngine


def test_food_relief_and_meal_purchases_stay_local_and_bounded(tmp_path):
    engine = GameEngine.open(tmp_path / "settlement-affordability.db", 91)
    try:
        world = engine.create_world()
        locations = engine.db.all(
            "SELECT location_id, name FROM locations WHERE world_id = ? ORDER BY name LIMIT 2",
            (world,),
        )
        assert len(locations) == 2

        residents = engine.db.all(
            "SELECT npc_id FROM npcs WHERE world_id = ? ORDER BY npc_id LIMIT 2",
            (world,),
        )
        assert len(residents) == 2

        # Isolate two settlements: one resident can afford the emergency meal,
        # while the other has exhausted their savings.
        engine.db.execute("UPDATE npcs SET alive = 0 WHERE world_id = ?", (world,))
        markets = []
        for index, location in enumerate(locations):
            market = engine.economy.market_for_location(world, location["name"])
            markets.append(market)
            engine.db.execute(
                "UPDATE npcs SET location_id = ?, profession = 'Merchant', alive = 1, "
                "wealth = ?, hunger = ?, health = 100 WHERE npc_id = ?",
                (
                    location["location_id"],
                    100 if index == 0 else 0,
                    50 if index == 0 else 95,
                    residents[index]["npc_id"],
                ),
            )
            engine.db.execute(
                "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )
            engine.db.execute(
                "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 100 "
                "WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )

        before_wealth = [
            row["wealth"]
            for row in engine.db.all(
                "SELECT wealth FROM markets WHERE market_id IN (?, ?) ORDER BY name",
                (markets[0]["market_id"], markets[1]["market_id"]),
            )
        ]

        engine.economy.simulate(world, 1)

        after = []
        for market in markets:
            stock = engine.db.one(
                "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )["quantity"]
            price = engine.economy.market_price(world, market["market_id"], "food")
            wealth = engine.db.one(
                "SELECT wealth FROM markets WHERE market_id = ?", (market["market_id"],)
            )["wealth"]
            after.append((stock, price["unit_price"], price["base_value"], wealth))

        npc_states = [
            tuple(row)
            for row in engine.db.all(
                "SELECT wealth, hunger FROM npcs WHERE npc_id IN (?, ?) ORDER BY npc_id",
                (residents[0]["npc_id"], residents[1]["npc_id"]),
            )
        ]

        # Each settlement receives only its own bounded relief unit. The
        # solvent resident buys it; the resident without savings cannot.
        assert sorted(stock for stock, *_ in after) == [0, 1]
        assert all(stock >= 0 for stock, *_ in after)
        assert all(1 <= price <= base * 2 for _, price, base, _ in after)
        assert sum(wealth for *_, wealth in after) == sum(before_wealth) + after[0][1]
        assert sorted(hunger for _, hunger in npc_states) == [45, 100]
        assert sorted(wealth for wealth, _ in npc_states) == [0, 94]
    finally:
        engine.db.close()


def test_food_abundance_and_shortage_produce_distinct_resident_outcomes(tmp_path):
    snapshots = {}
    for scenario in ("abundance", "shortage"):
        engine = GameEngine.open(tmp_path / f"{scenario}.db", 91)
        try:
            world = engine.create_world()
            market = engine.market_for_location(world, "Azure Village")
            resident = engine.db.one(
                "SELECT npc_id FROM npcs WHERE world_id = ? ORDER BY npc_id LIMIT 1",
                (world,),
            )
            engine.db.execute(
                "UPDATE npcs SET alive = 0 WHERE world_id = ?", (world,)
            )
            engine.db.execute(
                "UPDATE npcs SET alive = 1, profession = 'Guard', wealth = ?, "
                "hunger = 50, health = 100 WHERE npc_id = ?",
                (1000 if scenario == "abundance" else 0, resident["npc_id"]),
            )

            stock = 20 if scenario == "abundance" else 0
            engine.db.execute(
                "UPDATE market_inventory SET quantity = ? "
                "WHERE market_id = ? AND good = 'food'",
                (stock, market["market_id"]),
            )
            engine.db.execute(
                "UPDATE market_prices SET supply = ?, stockpile = ?, demand = 0, "
                "scarcity = 0, unit_price = base_value "
                "WHERE market_id = ? AND good = 'food'",
                (stock, stock, market["market_id"]),
            )

            engine.economy.simulate(world, 2)
            resident_state = engine.db.one(
                "SELECT hunger, wealth FROM npcs WHERE npc_id = ?",
                (resident["npc_id"],),
            )
            price = engine.market_price(world, market["market_id"], "food")
            snapshots[scenario] = (
                engine.economy.market_food_stock(market["market_id"]),
                resident_state["hunger"],
                resident_state["wealth"],
                price["scarcity"],
                price["unit_price"],
            )
        finally:
            engine.db.close()

    abundant_stock, abundant_hunger, _, abundant_scarcity, abundant_price = snapshots["abundance"]
    scarce_stock, scarce_hunger, scarce_wealth, scarce_scarcity, scarce_price = snapshots["shortage"]

    assert abundant_stock > scarce_stock
    assert abundant_hunger < scarce_hunger
    assert scarce_wealth == 0
    assert scarce_scarcity > abundant_scarcity
    assert scarce_price > abundant_price
