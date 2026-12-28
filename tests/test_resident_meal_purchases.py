import pytest

from game.engine import GameEngine


def test_residents_buy_local_meals_and_unfunded_neighbors_go_hungry(tmp_path):
    engine = GameEngine.open(tmp_path / "resident-meals.db", 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]

        engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        engine.db.execute(
            "INSERT INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession, wealth, hunger) "
            "VALUES ('farmer', ?, 'Farmer', 35, 'F', 'Human', ?, 'Farmer', 0, 20)",
            (world, location_id),
        )
        engine.db.execute(
            "INSERT INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession, wealth, hunger) "
            "VALUES ('hungry-resident', ?, 'Hungry Resident', 30, 'F', 'Human', ?, 'Merchant', 10, 90)",
            (world, location_id),
        )
        engine.db.execute(
            "INSERT INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession, wealth, hunger) "
            "VALUES ('poor-resident', ?, 'Poor Resident', 30, 'M', 'Human', ?, 'Doctor', 0, 50)",
            (world, location_id),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        market_wealth = engine.db.one(
            "SELECT wealth FROM markets WHERE market_id = ?", (market_id,)
        )["wealth"]

        engine.simulate_economy(world, 1)

        hungry = engine.db.one(
            "SELECT wealth, hunger FROM npcs WHERE npc_id = 'hungry-resident'"
        )
        poor = engine.db.one(
            "SELECT wealth, hunger FROM npcs WHERE npc_id = 'poor-resident'"
        )
        assert tuple(hungry) == (7, 85)
        assert tuple(poor) == (0, 55)
        assert engine.economy.market_food_stock(market_id) == 0
        assert engine.db.one(
            "SELECT wealth FROM markets WHERE market_id = ?", (market_id,)
        )["wealth"] == market_wealth + 3
        assert engine.market_price(world, market_id, "food")["demand"] == 2
    finally:
        engine.db.close()



@pytest.mark.parametrize(
    ("starting_wealth", "expected_wealth", "expected_hunger"),
    [(0, 2, 55), (10, 9, 45)],
)
def test_world_tick_leaves_meal_hunger_to_the_market_simulation(
    tmp_path, starting_wealth, expected_wealth, expected_hunger
):
    engine = GameEngine.open(tmp_path / f"world-tick-meals-{starting_wealth}.db", 43)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        engine.db.execute(
            "INSERT INTO npcs "
            "(npc_id, world_id, name, age, sex, species, location_id, profession, "
            "alive, health, wealth, hunger, fatigue) "
            "VALUES ('resident', ?, 'Resident', 30, 'F', 'Human', ?, "
            "'Merchant', 1, 100, ?, 50, 20)",
            (world, market["location_id"], starting_wealth),
        )
        engine.db.execute(
            "UPDATE market_inventory SET quantity = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )
        engine.db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market["market_id"],),
        )

        engine.tick.advance(world, 24)

        resident = engine.db.one(
            "SELECT wealth, hunger FROM npcs WHERE npc_id = 'resident'"
        )
        assert tuple(resident) == (expected_wealth, expected_hunger)
        assert engine.economy.market_food_stock(market["market_id"]) == (
            0 if starting_wealth else 1
        )
    finally:
        engine.db.close()
