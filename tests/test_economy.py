import tempfile

from game.database.db import Database
from game.engine import GameEngine


def make_engine():
    handle = tempfile.NamedTemporaryFile(suffix=".db")
    db = Database(handle.name)
    engine = GameEngine(db, 42)
    world = engine.create_world()
    return handle, db, engine, world


def test_market_prices_and_traceable_transactions():
    handle, db, engine, world = make_engine()
    character = engine.create_character(world, "Wei")

    market = engine.market_for_location(world, "Azure Village")
    grain = engine.market_price(world, market["market_id"], "grain")
    assert grain["unit_price"] > 0

    before = engine.character(character)["wealth"]
    result = engine.buy_item(character, "grain", 1)
    assert result["quantity"] == 1
    assert engine.character(character)["wealth"] < before
    transaction = db.one("SELECT * FROM trade_transactions WHERE transaction_id = ?", (result["transaction_id"],))
    assert transaction["total_value"] == transaction["unit_price"] * transaction["quantity"]
    assert db.one("SELECT quantity FROM inventories WHERE character_id = ? AND item = 'Food'", (character,))["quantity"] >= 6
    handle.close()


def test_supply_demand_changes_price_deterministically():
    handle, _, engine, world = make_engine()
    market = engine.market_for_location(world, "Azure Village")
    before = engine.market_price(world, market["market_id"], "grain")["unit_price"]
    engine.adjust_market_supply(world, market["market_id"], "grain", -80, 120)
    after = engine.market_price(world, market["market_id"], "grain")["unit_price"]
    assert after > before
    handle.close()


def test_bank_loan_repayment_and_default_are_persistent():
    handle, db, engine, world = make_engine()
    character = engine.create_character(world, "Lin")
    bank = engine.create_bank(world, "Azure Merchant Bank", "Azure Village", capital=1000)
    loan = engine.issue_loan(character, bank["bank_id"], 10, interest_rate=0.1, term_days=30)
    assert engine.character(character)["wealth"] == 30
    engine.repay_loan(character, loan["loan_id"], 5)
    remaining = db.one("SELECT remaining_balance FROM loans WHERE loan_id = ?", (loan["loan_id"],))["remaining_balance"]
    assert remaining == 6
    handle.close()


def test_economic_tick_is_stable_and_old_trade_api_works():
    handle, db, engine, world = make_engine()
    character = engine.create_character(world, "Cai")
    assert "buy" in engine.perform(character, "buy rice")
    engine.simulate_economy(world, 30)
    assert db.one("SELECT COUNT(*) AS count FROM market_prices WHERE world_id = ?", (world,))["count"] > 0
    assert db.one("SELECT COUNT(*) AS count FROM trade_transactions WHERE world_id = ?", (world,))["count"] >= 1
    handle.close()

def test_market_food_stock_uses_canonical_food_and_legacy_grain_fallback():
    handle, db, engine, world = make_engine()
    try:
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        assert engine.economy.market_food_stock(market_id) == 100

        db.execute("UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'", (market_id,))
        assert engine.economy.market_food_stock(market_id) == 0

        db.execute("DELETE FROM market_inventory WHERE market_id = ? AND good = 'food'", (market_id,))
        assert engine.economy.market_food_stock(market_id) == 100
    finally:
        handle.close()


def test_selling_food_restocks_a_depleted_local_market():
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Mei")
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]

        db.execute("UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'", (market_id,))
        db.execute("UPDATE market_prices SET supply = 0, stockpile = 0 WHERE market_id = ? AND good = 'food'", (market_id,))
        db.execute("DELETE FROM inventories WHERE character_id = ? AND item = 'Food'", (character,))
        db.execute("INSERT INTO inventories (character_id, item, quantity) VALUES (?, 'Food', 2)", (character,))

        sale = engine.sell_item(character, "food", 2)

        assert sale["quantity"] == 2
        assert engine.economy.market_food_stock(market_id) == 2
        assert db.one(
            "SELECT quantity FROM inventories WHERE character_id = ? AND item = 'Food'",
            (character,),
        )["quantity"] == 0
    finally:
        handle.close()



def test_restocking_food_reduces_a_depleted_market_price():
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Mei")
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        engine.adjust_market_supply(world, market_id, "food", -100)
        depleted_price = engine.market_price(world, market_id, "food")["unit_price"]
        db.execute("UPDATE inventories SET quantity = 30 WHERE character_id = ? AND item = 'Food'", (character,))

        engine.sell_item(character, "food", 30)

        restored_price = engine.market_price(world, market_id, "food")["unit_price"]
        assert engine.economy.market_food_stock(market_id) == 30
        assert restored_price < depleted_price
    finally:
        handle.close()



def test_resident_demand_offsets_local_farm_harvest_on_world_tick():
    handle, db, engine, world = make_engine()
    try:
        village = engine.market_for_location(world, "Azure Village")
        market_id = village["market_id"]
        engine.adjust_market_supply(world, market_id, "food", -100)
        depleted_price = engine.market_price(world, market_id, "food")["unit_price"]

        engine.tick.advance(world, 30 * 24)

        # The local harvest is consumed by residents in the same settlement.
        # Unmet food demand remains visible when stock is exhausted.
        price = engine.market_price(world, market_id, "food")
        assert engine.economy.market_food_stock(market_id) == 0
        assert price["demand"] > 80
        assert price["scarcity"] > 0
        assert price["unit_price"] == depleted_price
    finally:
        handle.close()



def test_residents_consume_local_market_food_without_negative_stock():
    handle, db, engine, world = make_engine()
    try:
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]
        db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        db.execute(
            "INSERT INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession) "
            "VALUES ('resident-1', ?, 'Lin', 30, 'F', 'Human', ?, 'Merchant')",
            (world, location_id),
        )
        db.execute(
            "UPDATE market_inventory SET quantity = 2 WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )

        engine.simulate_economy(world, 3)

        price = engine.market_price(world, market_id, "food")
        assert engine.economy.market_food_stock(market_id) == 0
        assert price["supply"] == 0
        assert price["demand"] == 0  # All meals supplied, including the bounded import.
        assert price["scarcity"] == 0
        assert db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )["quantity"] >= 0
    finally:
        handle.close()

def test_residents_consume_legacy_grain_when_food_stock_row_is_missing():
    handle, db, engine, world = make_engine()
    try:
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]
        db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        db.execute(
            "INSERT INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession) "
            "VALUES ('legacy-resident-1', ?, 'Lin', 30, 'F', 'Human', ?, 'Merchant')",
            (world, location_id),
        )
        db.execute("DELETE FROM market_inventory WHERE market_id = ? AND good = 'food'", (market_id,))
        db.execute(
            "UPDATE market_inventory SET quantity = 2 WHERE market_id = ? AND good = 'grain'",
            (market_id,),
        )
        db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'grain'",
            (market_id,),
        )

        engine.simulate_economy(world, 3)

        price = engine.market_price(world, market_id, "grain")
        assert db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'grain'",
            (market_id,),
        )["quantity"] == 0
        assert price["supply"] == 0
        assert price["demand"] == 0  # All meals supplied, including the bounded import.
        assert db.one(
            "SELECT COUNT(*) AS count FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )["count"] == 0
    finally:
        handle.close()



def test_market_food_economy_matches_batched_and_daily_world_ticks(tmp_path):
    snapshots = []
    for mode in ("batched", "daily"):
        engine = GameEngine.open(tmp_path / f"{mode}.db", 42)
        try:
            world = engine.create_world()
            market = engine.market_for_location(world, "Azure Village")
            if mode == "batched":
                engine.tick.advance(world, 10 * 24)
            else:
                for _ in range(10):
                    engine.tick.advance(world, 24)

            stock = engine.db.one(
                "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
                (market["market_id"],),
            )["quantity"]
            price = engine.market_price(world, market["market_id"], "food")
            snapshots.append(
                (
                    stock,
                    price["supply"],
                    price["demand"],
                    price["stockpile"],
                    price["unit_price"],
                    price["scarcity"],
                )
            )
        finally:
            engine.db.close()

    assert snapshots[0] == snapshots[1]


def test_bank_cannot_issue_loan_to_character_in_another_world():
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Lin")
        # The public create_world method intentionally reopens the existing world.
        from game.world.generator import WorldGenerator
        other_world = WorldGenerator(db).create(43, "Other Heaven")
        assert other_world != world
        other_bank = engine.create_bank(other_world, "Other Bank", "Azure Village", capital=1000)
        before = engine.character(character)["wealth"]
        import pytest
        with pytest.raises(ValueError):
            engine.issue_loan(character, other_bank["bank_id"], 10)
        assert engine.character(character)["wealth"] == before
        assert db.one("SELECT reserves FROM banks WHERE bank_id = ?", (other_bank["bank_id"],))["reserves"] == other_bank["reserves"]
    finally:
        handle.close()


def test_loan_overpayment_only_requires_outstanding_balance():
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Lin")
        bank = engine.create_bank(world, "Azure Bank", "Azure Village")
        loan = engine.issue_loan(character, bank["bank_id"], 10)
        before = engine.character(character)["wealth"]
        engine.repay_loan(character, loan["loan_id"], 1000)
        assert engine.character(character)["wealth"] == before - 11
        assert db.one("SELECT status FROM loans WHERE loan_id = ?", (loan["loan_id"],))["status"] == "paid"
    finally:
        handle.close()


def test_interest_payment_does_not_reduce_other_outstanding_loans():
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Lin")
        bank = engine.create_bank(world, "Azure Bank", "Azure Village")
        first = engine.issue_loan(character, bank["bank_id"], 10)
        engine.issue_loan(character, bank["bank_id"], 20)
        engine.repay_loan(character, first["loan_id"], 10)
        engine.repay_loan(character, first["loan_id"], 1)
        assert db.one("SELECT loans_outstanding FROM banks WHERE bank_id = ?", (bank["bank_id"],))["loans_outstanding"] == 20
    finally:
        handle.close()


def test_invalid_loan_terms_leave_balances_unchanged():
    import pytest
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Lin")
        bank = engine.create_bank(world, "Azure Bank", "Azure Village")
        before = engine.character(character)["wealth"]
        for rate, term in [(-10, 30), (10, 0), (10, -1), (float('nan'), 30), (float('inf'), 30), (float('-inf'), 30), (True, 30), ('10', 30), (None, 30), (10, 1.5), (10, True), (1e308, 30), (10, 2**63)]:
            with pytest.raises(ValueError):
                engine.issue_loan(character, bank["bank_id"], 10, interest_rate=rate, term_days=term)
        assert engine.character(character)["wealth"] == before
        assert db.one("SELECT reserves FROM banks WHERE bank_id = ?", (bank["bank_id"],))["reserves"] == bank["reserves"]
    finally:
        handle.close()


def test_invalid_loan_amounts_do_not_mutate_balances():
    import pytest
    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Lin")
        bank = engine.create_bank(world, "Azure Bank", "Azure Village")
        before = engine.character(character)["wealth"]
        for amount in (1.5, float("nan"), float("inf"), True):
            with pytest.raises(ValueError):
                engine.issue_loan(character, bank["bank_id"], amount)
        assert engine.character(character)["wealth"] == before
        assert db.one("SELECT reserves FROM banks WHERE bank_id = ?", (bank["bank_id"],))["reserves"] == bank["reserves"]
        loan = engine.issue_loan(character, bank["bank_id"], 10)
        before = engine.character(character)["wealth"]
        for amount in (1.5, float("nan"), float("inf"), True):
            with pytest.raises(ValueError):
                engine.repay_loan(character, loan["loan_id"], amount)
        assert engine.character(character)["wealth"] == before
        assert db.one("SELECT remaining_balance FROM loans WHERE loan_id = ?", (loan["loan_id"],))["remaining_balance"] == loan["remaining_balance"]
    finally:
        handle.close()


def test_invalid_trade_quantities_leave_economy_unchanged():
    import pytest

    handle, db, engine, world = make_engine()
    try:
        character = engine.create_character(world, "Mei")
        engine.market_for_location(world, "Azure Village")

        def snapshot():
            return [
                [tuple(row) for row in db.all(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in (
                    "characters", "inventories", "markets", "market_prices",
                    "market_inventory", "currencies", "trade_transactions",
                )
            ]

        before = snapshot()
        for trade in (engine.buy_item, engine.sell_item):
            for quantity in (0, -1, True, False, 1.0, 1.5, float("nan"),
                             float("inf"), float("-inf"), "2", None, 2**63):
                with pytest.raises(ValueError, match="positive integer"):
                    trade(character, "food", quantity)
                assert snapshot() == before

        # Ordinary whole-unit purchases and sales still work.
        assert engine.buy_item(character, "food", 1)["quantity"] == 1
        assert engine.sell_item(character, "food", 1)["quantity"] == 1
        assert db.one("SELECT COUNT(*) AS count FROM trade_transactions")["count"] == 2
    finally:
        handle.close()



def test_settlement_food_supply_stays_local_and_no_farm_relief_is_bounded():
    handle, db, engine, world = make_engine()
    try:
        village = engine.market_for_location(world, "Azure Village")
        sect = engine.market_for_location(world, "Cloudstep Sect")
        village_id, sect_id = village["market_id"], sect["market_id"]

        # The sect has residents but no farmers; keep them unable to buy so
        # its one-unit emergency shipment remains visible in its own market.
        db.execute(
            "UPDATE npcs SET wealth = 0 WHERE world_id = ? AND location_id = ?",
            (world, sect["location_id"]),
        )
        for market_id in (village_id, sect_id):
            db.execute(
                "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
                (market_id,),
            )
            db.execute(
                "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
                "WHERE market_id = ? AND good = 'food'",
                (market_id,),
            )

        engine.economy.simulate(world, 1)

        # Azure Village's living farmer harvest is consumed locally. It must
        # not be copied into Cloudstep Sect's separate market.
        assert engine.economy.market_food_stock(village_id) == 0
        # A settlement without a working farmer receives only the documented
        # single emergency unit, rather than guaranteed abundance.
        assert engine.economy.market_food_stock(sect_id) == 1
        assert db.one(
            "SELECT quantity FROM market_inventory WHERE market_id = ? AND good = 'food'",
            (sect_id,),
        )["quantity"] == 1
        assert db.one(
            "SELECT COUNT(*) AS count FROM npcs "
            "WHERE world_id = ? AND location_id = ? AND profession = 'Farmer' "
            "AND alive = 1 AND health >= 30",
            (world, sect["location_id"]),
        )["count"] == 0
    finally:
        handle.close()


def test_food_shortage_is_deduplicated_and_records_recovery(tmp_path):
    engine = GameEngine.open(tmp_path / "food-events.db", 42)
    try:
        world = engine.create_world()
        market = engine.market_for_location(world, "Azure Village")
        market_id = market["market_id"]
        location_id = market["location_id"]
        db = engine.db
        db.execute("DELETE FROM npcs WHERE world_id = ?", (world,))
        db.execute(
            "INSERT INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession, wealth, hunger) "
            "VALUES ('food-event-resident', ?, 'Lin', 30, 'F', 'Human', ?, 'Merchant', 0, 0)",
            (world, location_id),
        )
        db.execute(
            "UPDATE market_inventory SET quantity = 0 WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )
        db.execute(
            "UPDATE market_prices SET supply = 0, stockpile = 0, demand = 0 "
            "WHERE market_id = ? AND good = 'food'",
            (market_id,),
        )

        engine.simulate_economy(world, 2)

        resident = db.one("SELECT hunger FROM npcs WHERE npc_id = 'food-event-resident'")
        shortages = db.all(
            "SELECT economic_event_id, resolved_day FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage'",
            (world,),
        )
        knowledge = db.all(
            "SELECT content FROM npc_knowledge WHERE npc_id = 'food-event-resident' "
            "AND subject = 'settlement_food'",
        )
        assert resident["hunger"] == 10
        assert len(shortages) == 1
        assert shortages[0]["resolved_day"] is None
        assert len(knowledge) == 1

        db.execute("UPDATE npcs SET wealth = 10 WHERE npc_id = 'food-event-resident'")
        engine.adjust_market_supply(world, market_id, "food", 1)
        engine.simulate_economy(world, 1)

        resident = db.one("SELECT hunger FROM npcs WHERE npc_id = 'food-event-resident'")
        shortages = db.all(
            "SELECT resolved_day FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_shortage'",
            (world,),
        )
        recoveries = db.all(
            "SELECT resolved_day FROM economic_events "
            "WHERE world_id = ? AND kind = 'food_recovery'",
            (world,),
        )
        knowledge = db.all(
            "SELECT content FROM npc_knowledge WHERE npc_id = 'food-event-resident' "
            "AND subject = 'settlement_food' ORDER BY rowid",
        )
        assert resident["hunger"] == 5
        assert len(shortages) == 1
        assert shortages[0]["resolved_day"] is not None
        assert len(recoveries) == 1
        assert recoveries[0]["resolved_day"] is not None
        assert len(knowledge) == 2
    finally:
        engine.db.close()



def test_only_living_healthy_farmers_produce_settlement_food(tmp_path):
    """Injured and dead farmers must not add harvest to their local market."""
    outcomes = {}

    for label, alive, health in (
        ("healthy", 1, 30),
        ("injured", 1, 29),
        ("dead", 0, 0),
    ):
        engine = GameEngine.open(tmp_path / f"{label}-farmer.db", 42)
        try:
            world = engine.create_world()
            market = engine.market_for_location(world, "Azure Village")
            market_id = market["market_id"]
            location_id = market["location_id"]

            # Isolate one farmer so the market delta measures production only.
            engine.db.execute(
                "DELETE FROM npcs WHERE world_id = ? AND location_id = ?",
                (world, location_id),
            )
            engine.db.execute(
                "INSERT INTO npcs "
                "(npc_id, world_id, name, age, sex, species, location_id, profession, "
                "wealth, health, alive) "
                "VALUES (?, ?, 'Test Farmer', 30, 'F', 'Human', ?, 'Farmer', 0, ?, ?)",
                (f"{label}-farmer", world, location_id, health, alive),
            )
            engine.db.execute(
                "UPDATE market_inventory SET quantity = 20 "
                "WHERE market_id = ? AND good = 'food'",
                (market_id,),
            )
            engine.db.execute(
                "UPDATE market_prices SET supply = 20, stockpile = 20, demand = 0 "
                "WHERE market_id = ? AND good = 'food'",
                (market_id,),
            )

            engine.economy.simulate(world, 1)
            outcomes[label] = engine.economy.market_food_stock(market_id)
        finally:
            engine.db.close()

    assert outcomes == {"healthy": 21, "injured": 20, "dead": 20}
