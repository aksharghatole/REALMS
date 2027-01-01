from game.engine import GameEngine


def test_legacy_grain_only_market_survives_reopen_and_feeds_residents(tmp_path):
    database_path = tmp_path / "legacy-grain-market.db"
    engine = GameEngine.open(database_path, 42)
    world = engine.create_world()
    market = engine.market_for_location(world, "Azure Village")
    market_id = market["market_id"]
    location_id = market["location_id"]

    # Older saves represented food as grain. Recreate that persisted shape
    # without migrating it to a second, empty canonical-food inventory row.
    engine.db.execute(
        "DELETE FROM market_inventory WHERE market_id = ? AND good = 'food'",
        (market_id,),
    )
    engine.db.execute(
        "DELETE FROM market_prices WHERE market_id = ? AND good = 'food'",
        (market_id,),
    )
    engine.db.execute(
        "INSERT INTO market_inventory (market_id, good, quantity) VALUES (?, 'grain', 4) "
        "ON CONFLICT(market_id, good) DO UPDATE SET quantity = excluded.quantity",
        (market_id,),
    )
    engine.db.execute(
        "UPDATE market_prices SET base_value = 3, supply = 4, demand = 0, "
        "stockpile = 4, unit_price = 3 WHERE market_id = ? AND good = 'grain'",
        (market_id,),
    )
    engine.db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
    engine.db.execute(
        "INSERT INTO npcs "
        "(npc_id, world_id, name, age, sex, species, location_id, profession, "
        "wealth, hunger, health, alive) "
        "VALUES ('legacy-grain-resident', ?, 'Recovering Farmer', 40, 'F', "
        "'Human', ?, 'Farmer', 100, 50, 29, 1)",
        (world, location_id),
    )

    # The authoritative daily simulation consumes the legacy grain row.
    engine.tick.advance(world, 24)
    resident = engine.db.one(
        "SELECT wealth, hunger FROM npcs WHERE npc_id = 'legacy-grain-resident'"
    )
    assert resident["wealth"] < 100
    assert resident["hunger"] == 45
    assert engine.economy.market_food_stock(market_id) == 3
    assert engine.db.one(
        "SELECT 1 FROM market_inventory WHERE market_id = ? AND good = 'food'",
        (market_id,),
    ) is None
    engine.db.close()

    # Reopening an existing save must preserve the same legacy representation
    # and continue consuming it rather than silently creating empty food stock.
    reopened = GameEngine.open(database_path, 42)
    try:
        reopened.tick.advance(world, 24)
        resident = reopened.db.one(
            "SELECT wealth, hunger FROM npcs WHERE npc_id = 'legacy-grain-resident'"
        )
        assert resident["wealth"] < 100
        assert resident["hunger"] == 40
        assert reopened.economy.market_food_stock(market_id) == 2
        assert reopened.db.one(
            "SELECT 1 FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market_id,),
        ) is None
        assert reopened.db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'grain'",
            (market_id,),
        )["quantity"] == 2
    finally:
        reopened.db.close()
