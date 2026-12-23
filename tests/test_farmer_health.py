from game.database.db import Database
from game.engine import GameEngine


def test_injured_and_dead_farmers_do_not_produce_food():
    engine = GameEngine(Database(":memory:"), 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]

        # Remove generated residents so the fixture controls every worker.
        engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )

        farmers = (
            ("injured-1", "Injured One", 1, 29),
            ("injured-2", "Injured Two", 1, 10),
            ("dead-1", "Dead Farmer", 0, 100),
        )
        for npc_id, name, alive, health in farmers:
            engine.db.execute(
                "INSERT INTO npcs "
                "(npc_id, world_id, name, age, sex, species, location_id, profession, "
                "alive, health, wealth) "
                "VALUES (?, ?, ?, 30, 'F', 'Human', ?, 'Farmer', ?, ?, 0)",
                (npc_id, world, name, location_id, alive, health),
            )

        engine.simulate_economy(world, 1)

        # No worker meets the living-and-healthy farmer rule. The settlement
        # receives only the existing one-unit emergency shipment, not three
        # units of fictitious farm production.
        assert engine.economy.market_food_stock(market_id) == 1
        food_price = engine.market_price(world, market_id, "food")
        assert food_price["supply"] == 1
        assert food_price["stockpile"] == 1
    finally:
        engine.db.close()
