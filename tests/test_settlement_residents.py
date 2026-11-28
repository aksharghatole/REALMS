from game.engine import GameEngine
from game.ai.provider import FallbackAIProvider


def test_discovered_hamlet_population_is_persistent_and_local(tmp_path):
    path = tmp_path / "hamlet.db"
    engine = GameEngine.open(path, 42)
    world = engine.create_world()
    cid = engine.create_character(world, "Wei")
    origin = engine.character(cid)["location_id"]
    # Model an already discovered hamlet from an older save.
    engine.db.execute(
        "INSERT INTO locations (location_id, world_id, name, kind, description, parent_id, distance, terrain, danger) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("hamlet", world, "Test Hamlet", "hamlet", "A small farming settlement.", origin, 1, "hills", 1),
    )
    engine.create_route(world, "Azure Village", "Test Hamlet", 1)
    engine.db.close()
    reopened = GameEngine.open(path, 42)
    try:
        assert reopened.create_world() == world
        rows = reopened.db.all("SELECT * FROM npcs WHERE location_id = 'hamlet' ORDER BY npc_id")
        assert len(rows) == 3
        assert {r["profession"] for r in rows} == {"Farmer", "Merchant", "Doctor"}
        assert all(r["personality"] and r["goals"] for r in rows)
        ids = [r["npc_id"] for r in rows]
        assert reopened.db.one("SELECT COUNT(*) AS n FROM markets WHERE world_id = ? AND name = 'Test Hamlet'", (world,))["n"] == 1
        assert all("Test Hamlet" in reopened.db.one("SELECT content FROM npc_knowledge WHERE npc_id = ?", (npc,))["content"] for npc in ids)
        assert "arrive" in reopened.perform(cid, "travel to Test Hamlet")
        assert {r["npc_id"] for r in reopened.nearby_npcs(cid)} == set(ids)
        reopened.set_ai_provider(FallbackAIProvider())
        assert reopened.converse(cid, ids[0], "Hello")
        reopened.db.execute("UPDATE npcs SET alive = 0, health = 0 WHERE npc_id = ?", (ids[0],))
        reopened.create_world()
        assert reopened.db.one("SELECT COUNT(*) AS n FROM npcs WHERE location_id = 'hamlet'")["n"] == 3
        assert reopened.db.one("SELECT alive FROM npcs WHERE npc_id = ?", (ids[0],))["alive"] == 0
        assert len(reopened.nearby_npcs(cid)) == 2
    finally:
        reopened.db.close()


def test_exploration_populates_new_hamlet_immediately(tmp_path, monkeypatch):
    import game.world.exploration as exploration

    monkeypatch.setattr(exploration, "SITES", (("Test Crossing", "hamlet", "Small homes near water.", "riverbank", 1),))
    engine = GameEngine.open(tmp_path / "new.db", 42)
    try:
        world = engine.create_world()
        cid = engine.create_character(world, "Wei")
        assert "Test Crossing" in engine.perform(cid, "explore")
        assert engine.db.one("SELECT COUNT(*) AS n FROM npcs n JOIN locations l ON n.location_id = l.location_id WHERE l.name = 'Test Crossing'")["n"] == 3
        assert engine.db.one("SELECT COUNT(*) AS n FROM markets WHERE world_id = ? AND name = 'Test Crossing'", (world,))["n"] == 1
    finally:
        engine.db.close()
