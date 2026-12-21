from game.engine import GameEngine


def snapshot(engine, world):
    return [tuple(row) for row in engine.db.all(
        "SELECT name, wealth, hunger, fatigue, routine, alive FROM npcs WHERE world_id = ? ORDER BY name", (world,)
    )]


def test_npc_livelihoods_match_daily_and_batched_time(tmp_path):
    results = []
    for mode in ("batch", "daily"):
        engine = GameEngine.open(tmp_path / f"{mode}.db", 42)
        try:
            world = engine.create_world()
            # This test isolates livelihood wages/rest; resident market meals are
            # covered by the economy integration tests.
            engine.tick.economic_step = None
            engine.db.execute("UPDATE npcs SET wealth = 5, hunger = 60, fatigue = 50 WHERE world_id = ?", (world,))
            engine.db.execute("UPDATE npcs SET health = 20 WHERE world_id = ? AND profession = 'Doctor'", (world,))
            engine.db.execute("UPDATE npcs SET alive = 0 WHERE world_id = ? AND profession = 'Guard'", (world,))
            if mode == "batch":
                engine.tick.advance(world, 10 * 24)
            else:
                for _ in range(10):
                    engine.tick.advance(world, 24)
            results.append(snapshot(engine, world))
            merchant = engine.db.one("SELECT wealth, hunger, fatigue FROM npcs WHERE world_id = ? AND profession = 'Merchant'", (world,))
            assert tuple(merchant) == (25, 100, 10)
            doctor = engine.db.one("SELECT wealth, hunger, fatigue FROM npcs WHERE world_id = ? AND profession = 'Doctor'", (world,))
            assert tuple(doctor) == (0, 60, 10)
            guard = engine.db.one("SELECT wealth, hunger, fatigue FROM npcs WHERE world_id = ? AND profession = 'Guard'", (world,))
            assert tuple(guard) == (5, 60, 50)
        finally:
            engine.db.close()
    assert results[0] == results[1]


def test_injured_farmer_stops_earning_but_recovered_farmer_resumes(tmp_path):
    engine = GameEngine.open(tmp_path / "farmer-health.db", 43)
    try:
        world = engine.create_world()
        engine.tick.economic_step = None
        farmers = engine.db.all(
            "SELECT npc_id FROM npcs WHERE world_id = ? AND profession = 'Farmer' ORDER BY npc_id LIMIT 2",
            (world,),
        )
        assert len(farmers) == 2
        injured, recovered = farmers
        engine.db.execute(
            "UPDATE npcs SET wealth = 10, hunger = 50, fatigue = 40, health = 29 WHERE npc_id = ?",
            (injured["npc_id"],),
        )
        engine.db.execute(
            "UPDATE npcs SET wealth = 10, hunger = 50, fatigue = 40, health = 30 WHERE npc_id = ?",
            (recovered["npc_id"],),
        )

        engine.tick.advance(world, 24)

        injured_after = engine.db.one(
            "SELECT wealth, hunger, fatigue FROM npcs WHERE npc_id = ?", (injured["npc_id"],)
        )
        recovered_after = engine.db.one(
            "SELECT wealth, hunger, fatigue FROM npcs WHERE npc_id = ?", (recovered["npc_id"],)
        )
        assert tuple(injured_after) == (9, 45, 36)
        assert tuple(recovered_after) == (10, 55, 36)
    finally:
        engine.db.close()
