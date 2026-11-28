"""Populate discovered hamlets with stable residents and local knowledge."""
import random
import uuid

NAMES = ("An Rui", "Chen Yu", "Fang Mei", "Guo Lan", "He Jin", "Ji Ren", "Lin Hua", "Luo An", "Su Ming", "Xu Shan", "Yun Fei", "Zhou Ning")
ROLES = (
    ("Farmer", "Keep the harvest steady", "Crop failure"),
    ("Merchant", "Build a reliable local trade", "Losing savings"),
    ("Doctor", "Care for neighbors", "An illness without a remedy"),
)
PERSONALITIES = ("Reserved", "Curious", "Practical", "Friendly", "Cautious")


def populate_hamlets(db, world_id, date):
    seed = db.one("SELECT seed FROM worlds WHERE world_id = ?", (world_id,))["seed"]
    hamlets = db.all("SELECT location_id, name, description FROM locations WHERE world_id = ? AND kind = 'hamlet' AND parent_id IS NOT NULL ORDER BY name", (world_id,))
    for site in hamlets:
        rng = random.Random(f"{seed}:residents:{site['name']}")
        names = rng.sample(NAMES, len(ROLES))
        routine = "work" if 6 <= date.hour <= 17 else "home" if 18 <= date.hour <= 21 else "sleep"
        with db.connection:
            for index, (profession, goal, fear) in enumerate(ROLES):
                npc_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"realms:{world_id}:{site['location_id']}:resident:{index}"))
                age, wealth = rng.randint(20, 65), rng.randint(10, 60)
                personality = rng.choice(PERSONALITIES)
                cursor = db.connection.execute(
                    "INSERT OR IGNORE INTO npcs (npc_id, world_id, name, age, sex, species, location_id, profession, wealth, routine, ambition, personality, goals, fears) VALUES (?, ?, ?, ?, ?, 'Human', ?, ?, ?, ?, ?, ?, ?, ?)",
                    (npc_id, world_id, names[index], age, rng.choice(("F", "M")), site["location_id"], profession, wealth, routine, goal, personality, goal, fear),
                )
                if cursor.rowcount:
                    db.connection.execute("INSERT OR IGNORE INTO npc_emotions (npc_id) VALUES (?)", (npc_id,))
                    db.connection.execute(
                        "INSERT INTO npc_knowledge VALUES (?, ?, ?, ?, ?, ?, 80, ?, 'fact')",
                        (str(uuid.uuid4()), world_id, npc_id, "home", f"{site['name']}: {site['description']}", "experience", date.day_of_year),
                    )
    return [site["name"] for site in hamlets]
