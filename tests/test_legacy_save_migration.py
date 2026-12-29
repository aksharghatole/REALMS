import sqlite3

from game.database.db import Database


def _create_legacy_save(path):
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE locations (
            location_id TEXT PRIMARY KEY,
            world_id TEXT NOT NULL,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            description TEXT NOT NULL,
            parent_id TEXT
        );
        CREATE TABLE characters (
            character_id TEXT PRIMARY KEY,
            world_id TEXT NOT NULL,
            name TEXT NOT NULL,
            age INTEGER NOT NULL,
            sex TEXT NOT NULL,
            species TEXT NOT NULL,
            origin TEXT NOT NULL,
            profession TEXT NOT NULL,
            background TEXT NOT NULL,
            personality TEXT NOT NULL,
            location_id TEXT NOT NULL,
            alive INTEGER NOT NULL DEFAULT 1,
            health INTEGER NOT NULL DEFAULT 100
        );
        CREATE TABLE npcs (
            npc_id TEXT PRIMARY KEY,
            world_id TEXT NOT NULL,
            name TEXT NOT NULL,
            age INTEGER NOT NULL,
            sex TEXT NOT NULL,
            species TEXT NOT NULL,
            location_id TEXT NOT NULL,
            faction_id TEXT,
            profession TEXT NOT NULL,
            realm INTEGER NOT NULL DEFAULT 0,
            health INTEGER NOT NULL DEFAULT 100,
            alive INTEGER NOT NULL DEFAULT 1,
            persistent INTEGER NOT NULL DEFAULT 1
        );
        INSERT INTO locations VALUES
            ('loc-1', 'world-1', 'Azure Village', 'village', 'A quiet village', NULL);
        INSERT INTO characters (
            character_id, world_id, name, age, sex, species, origin,
            profession, background, personality, location_id, alive, health
        ) VALUES (
            'char-1', 'world-1', 'Old Save', 28, 'unknown', 'human', 'Azure',
            'farmer', 'Legacy character', 'patient', 'loc-1', 1, 73
        );
        INSERT INTO npcs (
            npc_id, world_id, name, age, sex, species, location_id,
            faction_id, profession, realm, health, alive, persistent
        ) VALUES (
            'npc-1', 'world-1', 'Legacy Farmer', 41, 'unknown', 'human',
            'loc-1', NULL, 'farmer', 0, 65, 1, 1
        );
        """
    )
    connection.commit()
    connection.close()


def test_opening_legacy_save_adds_columns_without_losing_records(tmp_path):
    path = tmp_path / "legacy.db"
    _create_legacy_save(path)

    database = Database(path)
    try:
        character = database.one(
            "SELECT name, health, hunger, thirst, fatigue, family_id FROM characters WHERE character_id = ?",
            ("char-1",),
        )
        npc = database.one(
            "SELECT name, health, hunger, fatigue, routine FROM npcs WHERE npc_id = ?",
            ("npc-1",),
        )
        location = database.one(
            "SELECT name, distance, terrain, danger FROM locations WHERE location_id = ?",
            ("loc-1",),
        )

        assert tuple(character) == (
            "Old Save", 73, 80, 80, 10, None
        )
        assert tuple(npc) == (
            "Legacy Farmer", 65, 80, 10, "work"
        )
        assert tuple(location) == (
            "Azure Village", 0, "road", 0
        )
    finally:
        database.close()


def test_opening_migrated_save_again_is_idempotent(tmp_path):
    path = tmp_path / "legacy.db"
    _create_legacy_save(path)

    first = Database(path)
    first.close()

    second = Database(path)
    try:
        columns = {
            row["name"]
            for row in second.connection.execute("PRAGMA table_info(characters)")
        }
        assert {"hunger", "thirst", "fatigue", "family_id"} <= columns
        assert second.one(
            "SELECT name FROM characters WHERE character_id = ?",
            ("char-1",),
        )["name"] == "Old Save"
    finally:
        second.close()
