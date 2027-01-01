from game.engine import GameEngine


def _run_food_scenario(path, initial_stock):
    engine = GameEngine.open(path, 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]

        # Use the same two residents in both seeded worlds and remove farmers,
        # so the only difference is the market's initial food availability.
        engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        for npc_id, name in (("resident-a", "Lin"), ("resident-b", "Mei")):
            engine.db.execute(
                "INSERT INTO npcs "
                "(npc_id, world_id, name, age, sex, species, location_id, profession) "
                "VALUES (?, ?, ?, 30, 'F', 'Human', ?, 'Merchant')",
                (npc_id, world, name, location_id),
            )
            engine.db.execute(
                "UPDATE npcs SET wealth = 100, hunger = 50, health = 100 WHERE npc_id = ?",
                (npc_id,),
            )

        engine.db.execute(
            "UPDATE market_inventory SET quantity = ? WHERE market_id = ? AND good = 'food'",
            (initial_stock, market_id),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = ?, stockpile = ?, demand = 80 "
            "WHERE market_id = ? AND good = 'food'",
            (initial_stock, initial_stock, market_id),
        )

        engine.economy.simulate(world, 2)

        residents = engine.db.all(
            "SELECT npc_id, hunger FROM npcs WHERE world_id = ? ORDER BY npc_id",
            (world,),
        )
        market_stock = engine.economy.market_food_stock(market_id)
        shortage_count = engine.db.one(
            "SELECT COUNT(*) AS count FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage'",
            (world,),
        )["count"]
        return {row["npc_id"]: row["hunger"] for row in residents}, market_stock, shortage_count
    finally:
        engine.db.close()


def test_seeded_food_stability_and_shortage_scenarios_diverge(tmp_path):
    stable_hunger, stable_stock, stable_events = _run_food_scenario(
        tmp_path / "stable.db", initial_stock=10
    )
    shortage_hunger, shortage_stock, shortage_events = _run_food_scenario(
        tmp_path / "shortage.db", initial_stock=0
    )

    # Stocked residents stay better nourished; bounded emergency relief cannot
    # fully offset the shortage, and the shortage is recorded exactly once.
    assert stable_stock > shortage_stock
    assert stable_hunger == {"resident-a": 40, "resident-b": 40}
    assert shortage_hunger == {"resident-a": 50, "resident-b": 50}
    assert all(shortage_hunger[name] > stable_hunger[name] for name in stable_hunger)
    assert stable_events == 0
    assert shortage_events == 1
