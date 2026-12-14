import tempfile

from game.database.db import Database
from game.engine import GameEngine


def test_settlements_without_farmers_receive_only_capped_food_deliveries():
    handle = tempfile.NamedTemporaryFile(suffix=".db")
    try:
        db = Database(handle.name)
        engine = GameEngine(db, 42)
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        location_id = market["location_id"]
        residents = db.one(
            "SELECT COUNT(*) AS count FROM npcs WHERE world_id = ? AND location_id = ? AND alive = 1",
            (world, location_id),
        )["count"]
        assert residents > 0

        db.execute(
            "UPDATE npcs SET profession = 'Guard' WHERE world_id = ? AND location_id = ? AND profession = 'Farmer'",
            (world, location_id),
        )
        db.execute(
            "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        calls = []
        original = engine.economy.adjust_market_supply

        def record_supply(world_id, market_id, good, supply_delta, demand_delta=0):
            if market_id == market["market_id"]:
                calls.append((good, supply_delta))
            return original(world_id, market_id, good, supply_delta, demand_delta)

        engine.economy.adjust_market_supply = record_supply
        engine.simulate_economy(world, 1)

        assert [delta for good, delta in calls if good == "food" and delta > 0] == [1]
        assert engine.economy.market_food_stock(market["market_id"]) == 0
    finally:
        handle.close()
