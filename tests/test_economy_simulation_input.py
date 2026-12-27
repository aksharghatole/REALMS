import pytest

from game.database.db import Database
from game.engine import GameEngine


@pytest.mark.parametrize("days", [-1, 1.5, True, "2", None])
def test_economy_simulation_rejects_invalid_day_counts_without_mutation(days):
    engine = GameEngine(Database(":memory:"), 42)
    try:
        world = engine.create_world()
        before = engine.db.all(
            "SELECT market_id, good, quantity FROM market_inventory ORDER BY market_id, good"
        )

        with pytest.raises(ValueError, match="non-negative integer"):
            engine.economy.simulate(world, days)

        after = engine.db.all(
            "SELECT market_id, good, quantity FROM market_inventory ORDER BY market_id, good"
        )
        assert [tuple(row) for row in after] == [tuple(row) for row in before]
    finally:
        engine.db.close()


def test_economy_simulation_accepts_zero_days_as_a_noop():
    engine = GameEngine(Database(":memory:"), 42)
    try:
        world = engine.create_world()
        before = engine.db.all(
            "SELECT market_id, good, quantity FROM market_inventory ORDER BY market_id, good"
        )

        result = engine.economy.simulate(world, 0)

        after = engine.db.all(
            "SELECT market_id, good, quantity FROM market_inventory ORDER BY market_id, good"
        )
        assert result["days"] == 0
        assert [tuple(row) for row in after] == [tuple(row) for row in before]
    finally:
        engine.db.close()
