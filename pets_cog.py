from datetime import datetime, timezone
import json
import os
import random
import shutil
import threading
import time
import uuid
import discord
from discord import app_commands
from discord.ext import commands
from database import get_player, update_player

DATA_DIR = "/app/data"
PETS_FILE = os.path.join(DATA_DIR, "pets.json")
TEMP_PETS_FILE = os.path.join(DATA_DIR, "pets.json.tmp")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")

PART_1_RELEASE_UTC = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
PART_1_PET_NAMES = {
    "Cinderkit",
    "Glacifin",
    "Mossling",
    "Voltlynx",
    "Duskweaver",
    "Aegisdrake",
}

MAX_EQUIPPED_MOVES = 4
MOVE_UNLOCK_INTERVAL = 5

_PETS_LOCK = threading.Lock()
os.makedirs(DATA_DIR, exist_ok=True)


def part1_unlocked() -> bool:
    return datetime.now(timezone.utc) >= PART_1_RELEASE_UTC


def backup_pets_data(label="manual"):
    with _PETS_LOCK:
        if not os.path.exists(PETS_FILE):
            return None
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = os.path.join(BACKUP_DIR, f"pets_{label}_{stamp}.json")
        shutil.copy2(PETS_FILE, dest)
        return dest


def load_pets_data():
    with _PETS_LOCK:
        if not os.path.exists(PETS_FILE):
            return {}
        try:
            with open(PETS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError) as exc:
            os.makedirs(BACKUP_DIR, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            corrupt_copy = os.path.join(BACKUP_DIR, f"pets_corrupt_{stamp}.json")
            try:
                shutil.copy2(PETS_FILE, corrupt_copy)
            except OSError:
                pass
            raise RuntimeError(
                f"Failed to load {PETS_FILE}; backup saved to {corrupt_copy}"
            ) from exc


def save_pets_data(data):
    with _PETS_LOCK:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(TEMP_PETS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        os.replace(TEMP_PETS_FILE, PETS_FILE)


HATCH_TIMES = {
    "Common Egg": 15 * 60,
    "Golden Egg": 2 * 60 * 60,
    "Celestial Egg": 6 * 60 * 60,
}

LEGACY_EXPEDITION_TYPES = {
    "Short Patrol": {"duration": 30 * 60, "base_coins": 500, "material_chance": 0.3},
    "Deep Forest Hunt": {"duration": 2 * 60 * 60, "base_coins": 3000, "material_chance": 0.6},
    "Celestial Void Raid": {"duration": 6 * 60 * 60, "base_coins": 12000, "material_chance": 0.9},
}

PART_1_EXPEDITION_TYPES = {
    "Quick Scout": {
        "duration": 10 * 60,
        "pet_xp": 25,
        "coin_pool": [
            {"amount": 150, "weight": 50},
            {"amount": 250, "weight": 35},
            {"amount": 450, "weight": 15},
        ],
        "loot_pool": [
            {"item": None, "qty": 0, "weight": 45},
            {"item": "starlight_dust", "qty": 1, "weight": 35},
            {"item": "beast_fang", "qty": 1, "weight": 15},
            {"item": "astral_shard", "qty": 1, "weight": 5},
        ],
    },
    "Timberline Trek": {
        "duration": 20 * 60,
        "pet_xp": 55,
        "coin_pool": [
            {"amount": 350, "weight": 45},
            {"amount": 600, "weight": 35},
            {"amount": 1000, "weight": 20},
        ],
        "loot_pool": [
            {"item": None, "qty": 0, "weight": 30},
            {"item": "starlight_dust", "qty": 2, "weight": 35},
            {"item": "beast_fang", "qty": 2, "weight": 25},
            {"item": "astral_shard", "qty": 1, "weight": 10},
        ],
    },
    "Starfall Delve": {
        "duration": 30 * 60,
        "pet_xp": 95,
        "coin_pool": [
            {"amount": 700, "weight": 40},
            {"amount": 1200, "weight": 40},
            {"amount": 2000, "weight": 20},
        ],
        "loot_pool": [
            {"item": None, "qty": 0, "weight": 20},
            {"item": "starlight_dust", "qty": 3, "weight": 30},
            {"item": "beast_fang", "qty": 3, "weight": 30},
            {"item": "astral_shard", "qty": 2, "weight": 20},
        ],
    },
}


def get_active_expedition_types(unlocked: bool | None = None) -> dict:
    if unlocked is None:
        unlocked = part1_unlocked()
    return PART_1_EXPEDITION_TYPES if unlocked else LEGACY_EXPEDITION_TYPES


DEFAULT_MOVE_POOL = [
    "Quick Strike",
    "Guard Pulse",
    "Focus Surge",
    "Starlight Burst",
    "Apex Roar",
]

PET_DATABASE = {
    "Starlight Slime": {"rarity": "Common", "type": "Common Egg", "buff_desc": "+2% Coin bonus on commands", "buff_type": "coin", "value": 0.02, "moves": ["Gelatin Bounce", "Sparkle Splash", "Sticky Guard", "Starlight Pop", "Nova Blob"]},
    "Pebble Crab": {"rarity": "Common", "type": "Common Egg", "buff_desc": "+1 Defense in quests", "buff_type": "defense", "value": 1, "moves": ["Shell Snap", "Gravel Toss", "Carapace Brace", "Tide Pinch", "Crag Slam"]},
    "Shadow Mouse": {"rarity": "Common", "type": "Common Egg", "buff_desc": "-1% cooldown reduction", "buff_type": "cooldown", "value": 0.01, "moves": ["Nimble Nib", "Dusk Dash", "Sneak Feint", "Gloom Scurry", "Phantom Whisker"]},

    "Sunwing Finch": {"rarity": "Uncommon", "type": "Golden Egg", "buff_desc": "+5% Expedition speed", "buff_type": "expedition", "value": 0.05, "moves": ["Dawn Peck", "Wing Gust", "Solar Chirp", "Sky Dive", "Sunburst Talon"]},
    "Crystal Hedgehog": {"rarity": "Uncommon", "type": "Golden Egg", "buff_desc": "+5% chance to find bonus crafting materials", "buff_type": "materials", "value": 0.05, "moves": ["Quill Shot", "Prism Roll", "Facet Shield", "Gem Spike", "Crystalline Barrage"]},
    "Ember Fox": {"rarity": "Rare", "type": "Golden Egg", "buff_desc": "+10% Attack power during RPG battles", "buff_type": "attack", "value": 10, "moves": ["Ember Fang", "Cinder Pounce", "Heatwave Tail", "Blaze Claw", "Inferno Rush"]},
    "Glowtail Panther": {"rarity": "Rare", "type": "Golden Egg", "buff_desc": "+8% Coin bonus", "buff_type": "coin", "value": 0.08, "moves": ["Neon Stalk", "Lumen Slash", "Night Prowl", "Prism Leap", "Starlight Pounce"]},

    "Astral Phoenix": {"rarity": "Epic", "type": "Celestial Egg", "buff_desc": "5% chance to avoid failure on hard quests", "buff_type": "revive", "value": 0.05, "moves": ["Solar Flare", "Ash Renewal", "Celestial Wing", "Pyre Dive", "Rebirth Nova"]},
    "Void Turtle": {"rarity": "Epic", "type": "Celestial Egg", "buff_desc": "+15% defense and massive material yield on expeditions", "buff_type": "defense_material", "value": 0.15, "moves": ["Void Shell", "Abyssal Pulse", "Rift Anchor", "Gravity Stomp", "Eventide Bastion"]},
    "Nebula Dragon": {"rarity": "Legendary", "type": "Celestial Egg", "buff_desc": "+25% total coin multiplier & +15 attack power", "buff_type": "coin_attack", "value": (0.25, 15), "moves": ["Cosmic Breath", "Stardust Rend", "Orbit Strike", "Galaxy Roar", "Supernova Bite"]},
    "Starlight Celestial Spirit": {"rarity": "Legendary", "type": "Celestial Egg", "buff_desc": "-10% cooldown reduction (+Coin gain & double rare drops)", "buff_type": "cooldown_ultimate", "value": 0.10, "moves": ["Astral Hymn", "Chrono Thread", "Celestial Veil", "Starfall Lance", "Eternal Dawn"]},

    "Cinderkit": {"rarity": "Common", "type": "Common Egg", "buff_desc": "Boosts quest rewards and ember strike power", "buff_type": "quest_ember", "value": 0.05, "moves": ["Ember Scratch", "Cinder Spark", "Warm Purr", "Flare Pounce", "Blaze Whisker"]},
    "Glacifin": {"rarity": "Common", "type": "Common Egg", "buff_desc": "Boosts expedition haul consistency and frost guard", "buff_type": "expedition_frost", "value": 0.05, "moves": ["Frost Fin", "Chill Spray", "Ice Ward", "Glacier Tail", "Rime Surge"]},
    "Mossling": {"rarity": "Uncommon", "type": "Golden Egg", "buff_desc": "Boosts gathering/quest yield and natural recovery", "buff_type": "quest_moss", "value": 0.07, "moves": ["Vine Whip", "Spore Puff", "Bark Shield", "Root Snare", "Overgrowth Slam"]},
    "Voltlynx": {"rarity": "Rare", "type": "Golden Egg", "buff_desc": "Boosts expedition speed and spark strike speed", "buff_type": "expedition_volt", "value": 0.08, "moves": ["Static Claw", "Arc Dash", "Charged Coat", "Thunder Leap", "Storm Fang"]},
    "Duskweaver": {"rarity": "Epic", "type": "Celestial Egg", "buff_desc": "Boosts quest loot chances and twilight hexes", "buff_type": "quest_dusk", "value": 0.10, "moves": ["Shadow Thread", "Gloom Veil", "Umbral Ward", "Eclipse Bind", "Astral Loom"]},
    "Aegisdrake": {"rarity": "Legendary", "type": "Celestial Egg", "buff_desc": "Boosts expedition rewards, quest guard, and draconic might", "buff_type": "expedition_aegis", "value": 0.15, "moves": ["Scale Bash", "Aegis Roar", "Wyrm Guard", "Starflame Breath", "Sovereign Dive"]},
}


def _weighted_choice(entries: list[dict], key: str):
    weights = [max(0, e.get("weight", 0)) for e in entries]
    if not entries or sum(weights) <= 0:
        return entries[0][key] if entries else None
    return random.choices(entries, weights=weights, k=1)[0][key]


def _xp_needed_for_level(level: int) -> int:
    return 50 + (max(1, level) - 1) * 35


def _get_pet_move_pool(pet_name: str) -> list[str]:
    return list(PET_DATABASE.get(pet_name, {}).get("moves") or DEFAULT_MOVE_POOL)


def _compute_unlocked_moves(pet_name: str, level: int, moves_feature_unlocked: bool) -> list[str]:
    if not moves_feature_unlocked:
        return []
    pool = _get_pet_move_pool(pet_name)
    unlock_count = min(len(pool), max(1, max(1, level) // MOVE_UNLOCK_INTERVAL)) if level >= MOVE_UNLOCK_INTERVAL else 0
    return pool[:unlock_count]


def _get_battle_moves(pet: dict) -> list[str]:
    equipped = list(pet.get("equipped_moves") or [])[:MAX_EQUIPPED_MOVES]
    if equipped:
        return equipped
    unlocked = list(pet.get("unlocked_moves") or [])[:MAX_EQUIPPED_MOVES]
    if unlocked:
        return unlocked
    return ["Quick Strike"]


def _create_pet_record(pet_name: str, moves_feature_unlocked: bool | None = None) -> dict:
    pet_info = PET_DATABASE[pet_name]
    if moves_feature_unlocked is None:
        moves_feature_unlocked = part1_unlocked()
    unlocked_moves = _compute_unlocked_moves(pet_name, 1, moves_feature_unlocked)
    return {
        "pet_id": f"pet_{uuid.uuid4().hex[:8]}",
        "name": pet_name,
        "rarity": pet_info["rarity"],
        "buff": pet_info["buff_desc"],
        "level": 1,
        "xp": 0,
        "unlocked_moves": unlocked_moves,
        "equipped_moves": unlocked_moves[:MAX_EQUIPPED_MOVES],
    }


def _normalize_pet_entry(pet: dict, moves_feature_unlocked: bool | None = None) -> dict:
    if not isinstance(pet, dict):
        return _create_pet_record("Starlight Slime", moves_feature_unlocked=moves_feature_unlocked)
    if moves_feature_unlocked is None:
        moves_feature_unlocked = part1_unlocked()

    name = pet.get("name", "Starlight Slime")
    info = PET_DATABASE.get(name, {})
    level = max(1, int(pet.get("level", 1) or 1))
    xp = max(0, int(pet.get("xp", 0) or 0))
    pet["pet_id"] = pet.get("pet_id") or f"pet_{uuid.uuid4().hex[:8]}"
    pet["name"] = name
    pet["rarity"] = pet.get("rarity") or info.get("rarity", "Common")
    pet["buff"] = pet.get("buff") or info.get("buff_desc", "No passive buff")
    pet["level"] = level
    pet["xp"] = xp

    if not moves_feature_unlocked:
        pet["unlocked_moves"] = []
        pet["equipped_moves"] = []
        return pet

    expected_moves = _compute_unlocked_moves(name, level, True)
    existing_unlocked = pet.get("unlocked_moves")
    if isinstance(existing_unlocked, list) and existing_unlocked:
        merged_unlocked = list(dict.fromkeys(existing_unlocked + expected_moves))
    else:
        merged_unlocked = expected_moves
    pet["unlocked_moves"] = merged_unlocked

    equipped = pet.get("equipped_moves")
    if isinstance(equipped, list) and equipped:
        pet["equipped_moves"] = [m for m in equipped if m in merged_unlocked][:MAX_EQUIPPED_MOVES]
    else:
        pet["equipped_moves"] = merged_unlocked[:MAX_EQUIPPED_MOVES]
    return pet


def _apply_pet_xp(pet: dict, gained_xp: int) -> dict:
    moves_feature_unlocked = part1_unlocked()
    pet = _normalize_pet_entry(pet, moves_feature_unlocked=moves_feature_unlocked)
    pet["xp"] += max(0, int(gained_xp))
    leveled_up = False
    newly_unlocked = []

    while pet["xp"] >= _xp_needed_for_level(pet["level"]):
        pet["xp"] -= _xp_needed_for_level(pet["level"])
        pet["level"] += 1
        leveled_up = True

        if moves_feature_unlocked:
            before_moves = set(pet["unlocked_moves"])
            updated_moves = _compute_unlocked_moves(pet["name"], pet["level"], True)
            for move in updated_moves:
                if move not in pet["unlocked_moves"]:
                    pet["unlocked_moves"].append(move)
                    newly_unlocked.append(move)
                if move not in before_moves and len(pet["equipped_moves"]) < MAX_EQUIPPED_MOVES:
                    pet["equipped_moves"].append(move)

    return {
        "leveled_up": leveled_up,
        "new_level": pet["level"],
        "newly_unlocked": newly_unlocked,
    }


def _normalize_user_data(data: dict, user_id: str) -> dict:
    moves_feature_unlocked = part1_unlocked()
    user_data = data.setdefault(user_id, {
        "inventory": [],
        "active_pet": None,
        "incubating": None,
        "expedition": None,
    })
    user_data.setdefault("inventory", [])
    user_data.setdefault("active_pet", None)
    user_data.setdefault("incubating", None)
    user_data.setdefault("expedition", None)

    normalized_inv = [
        _normalize_pet_entry(p, moves_feature_unlocked=moves_feature_unlocked)
        for p in user_data["inventory"]
    ]
    user_data["inventory"] = normalized_inv

    active_pet = user_data.get("active_pet")
    if isinstance(active_pet, dict):
        active_pet = _normalize_pet_entry(active_pet, moves_feature_unlocked=moves_feature_unlocked)
        matched = next((p for p in normalized_inv if p["pet_id"] == active_pet["pet_id"]), None)
        if matched is None:
            matched = next((p for p in normalized_inv if p["name"] == active_pet["name"]), None)
        user_data["active_pet"] = matched if matched is not None else active_pet

    return user_data


def _save_updated_pet_for_user(user_id: str, updated_pet: dict):
    data = load_pets_data()
    user_data = _normalize_user_data(data, user_id)
    pid = updated_pet.get("pet_id")
    replaced = False
    for idx, p in enumerate(user_data.get("inventory", [])):
        if p.get("pet_id") == pid:
            user_data["inventory"][idx] = updated_pet
            replaced = True
            break
    if not replaced and user_data.get("inventory"):
        user_data["inventory"][0] = updated_pet
    active_pet = user_data.get("active_pet")
    if isinstance(active_pet, dict) and active_pet.get("pet_id") == pid:
        user_data["active_pet"] = updated_pet
    save_pets_data(data)


def _get_expedition_speed_multiplier(pet_name: str | None, unlocked: bool) -> float:
    if not pet_name:
        return 1.0
    if pet_name == "Sunwing Finch":
        return 0.95
    if unlocked and pet_name == "Voltlynx":
        return 0.92
    return 1.0


def _get_expedition_coin_multiplier(pet_name: str | None, unlocked: bool) -> float:
    if not pet_name:
        return 1.0
    multiplier = 1.0
    if pet_name == "Glowtail Panther":
        multiplier *= 1.08
    elif pet_name == "Starlight Slime":
        multiplier *= 1.02
    elif pet_name == "Nebula Dragon":
        multiplier *= 1.25
    elif unlocked and pet_name == "Glacifin":
        multiplier *= 1.05
    elif unlocked and pet_name == "Aegisdrake":
        multiplier *= 1.15
    return multiplier


def _pick_from_pool(candidates: list[str], unlocked: bool) -> str:
    if not unlocked:
        filtered = [name for name in candidates if name not in PART_1_PET_NAMES]
        if filtered:
            candidates = filtered
    return random.choice(candidates)


def _roll_hatched_pet(egg_type: str, unlocked: bool) -> str:
    roll = random.random()
    if egg_type == "Common Egg":
        if roll < 0.70:
            pool = ["Starlight Slime", "Pebble Crab", "Shadow Mouse", "Cinderkit", "Glacifin"]
        elif roll < 0.92:
            pool = ["Sunwing Finch", "Crystal Hedgehog"]
        else:
            pool = ["Ember Fox", "Glowtail Panther"]
    elif egg_type == "Golden Egg":
        if roll < 0.55:
            pool = ["Sunwing Finch", "Crystal Hedgehog", "Mossling"]
        elif roll < 0.88:
            pool = ["Ember Fox", "Glowtail Panther", "Voltlynx"]
        else:
            pool = ["Astral Phoenix", "Void Turtle"]
    elif egg_type == "Celestial Egg":
        if roll < 0.70:
            pool = ["Astral Phoenix", "Void Turtle", "Duskweaver"]
        else:
            pool = ["Nebula Dragon", "Starlight Celestial Spirit", "Aegisdrake"]
    else:
        pool = ["Starlight Slime", "Pebble Crab", "Shadow Mouse", "Cinderkit", "Glacifin"]
    return _pick_from_pool(pool, unlocked)


def _build_moves_embed(pet: dict) -> discord.Embed:
    pool = _get_pet_move_pool(pet["name"])
    unlocked = list(pet.get("unlocked_moves") or [])
    equipped = list(pet.get("equipped_moves") or [])

    embed = discord.Embed(
        title=f"✨ {pet['name']} — Moves (Lv.{pet['level']})",
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name=f"Equipped Moves ({len(equipped)}/{MAX_EQUIPPED_MOVES})",
        value=", ".join(equipped) if equipped else "None equipped (uses `Quick Strike` in battle)",
        inline=False,
    )
    embed.add_field(
        name=f"Unlocked Moves ({len(unlocked)})",
        value=", ".join(unlocked) if unlocked else f"Unlocks every {MOVE_UNLOCK_INTERVAL} levels",
        inline=False,
    )

    locked_lines = []
    for idx, move in enumerate(pool, start=1):
        req_level = idx * MOVE_UNLOCK_INTERVAL
        if move not in unlocked:
            locked_lines.append(f"• `{move}` — *Unlocks at Lv.{req_level}*")
    if locked_lines:
        embed.add_field(name="🔒 Upcoming Moves", value="\n".join(locked_lines), inline=False)
    return embed


class MoveEquipView(discord.ui.View):
    def __init__(self, user_id: str, pet_id: str, unlocked_moves: list[str], equipped_moves: list[str]):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pet_id = pet_id

        options = [
            discord.SelectOption(
                label=move[:100],
                value=move[:100],
                description="Currently equipped" if move in equipped_moves else "Select to equip",
                default=move in equipped_moves,
            )
            for move in unlocked_moves[:25]
        ]

        self.select = discord.ui.Select(
            placeholder=f"Choose up to {MAX_EQUIPPED_MOVES} unlocked moves...",
            min_values=0,
            max_values=min(MAX_EQUIPPED_MOVES, len(options)),
            options=options,
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_select(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.user_id:
            return await interaction.response.send_message("❌ This move selector isn't for you.", ephemeral=True)

        if not part1_unlocked():
            return await interaction.response.send_message(
                "🔒 Move management unlocks with **Pets Update Part 1** on **Friday, December 4, 2026 at 10:00 AM UTC**.",
                ephemeral=True,
            )

        data = load_pets_data()
        user_data = _normalize_user_data(data, self.user_id)
        target_pet = next((p for p in user_data.get("inventory", []) if p.get("pet_id") == self.pet_id), None)
        if not target_pet:
            return await interaction.response.send_message("❌ Could not find that pet in your collection.", ephemeral=True)

        chosen = [m for m in self.select.values if m in target_pet.get("unlocked_moves", [])][:MAX_EQUIPPED_MOVES]
        target_pet["equipped_moves"] = chosen
        active_pet = user_data.get("active_pet")
        if isinstance(active_pet, dict) and active_pet.get("pet_id") == target_pet.get("pet_id"):
            user_data["active_pet"] = target_pet

        save_pets_data(data)
        moves_display = ", ".join(chosen) if chosen else "None"
        await interaction.response.edit_message(
            embed=_build_moves_embed(target_pet),
            view=MoveEquipView(self.user_id, self.pet_id, target_pet.get("unlocked_moves", []), chosen),
        )
        await interaction.followup.send(
            f"✅ Updated **{target_pet['name']}**'s equipped moves ({len(chosen)}/{MAX_EQUIPPED_MOVES}): **{moves_display}**.",
            ephemeral=True,
        )


class PetMovesView(discord.ui.View):
    def __init__(self, user_id: str, pet: dict):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pet_id = pet["pet_id"]
        if not pet.get("unlocked_moves"):
            for item in self.children:
                if isinstance(item, discord.ui.Button) and item.custom_id == "swap_moves":
                    item.disabled = True

    @discord.ui.button(label="🔄 Swap / Equip Moves", style=discord.ButtonStyle.primary, custom_id="swap_moves")
    async def swap_moves(self, interaction: discord.Interaction, button: discord.ui.Button):
        if str(interaction.user.id) != self.user_id:
            return await interaction.response.send_message("❌ These controls belong to someone else.", ephemeral=True)

        data = load_pets_data()
        user_data = _normalize_user_data(data, self.user_id)
        pet = next((p for p in user_data.get("inventory", []) if p.get("pet_id") == self.pet_id), None)
        if not pet:
            return await interaction.response.send_message("❌ Pet not found.", ephemeral=True)

        unlocked = pet.get("unlocked_moves", [])
        if not unlocked:
            return await interaction.response.send_message(
                f"❌ **{pet['name']}** hasn't unlocked any moves yet (moves unlock every {MOVE_UNLOCK_INTERVAL} levels).",
                ephemeral=True,
            )

        equip_view = MoveEquipView(self.user_id, pet["pet_id"], unlocked, pet.get("equipped_moves", []))
        await interaction.response.send_message(
            f"Select up to **{MAX_EQUIPPED_MOVES}** moves to equip on **{pet['name']}**:",
            view=equip_view,
            ephemeral=True,
        )
class PetPvPBattleView(discord.ui.View):
    def __init__(
        self,
        challenger_user: discord.abc.User,
        challenger_pet: dict,
        opponent_user: discord.abc.User | None = None,
        opponent_pet: dict | None = None,
        timeout: float = 180.0,
    ):
        super().__init__(timeout=timeout)
        self.challenger_user = challenger_user
        self.challenger_id = str(challenger_user.id)
        self.challenger_pet = challenger_pet
        self.opponent_user = opponent_user

        self.p1_max_hp = 85 + (max(1, int(challenger_pet.get("level", 1))) * 14)
        self.p1_hp = self.p1_max_hp
        self.p1_guarding = False
        self.p1_moves = _get_battle_moves(challenger_pet)

        if opponent_user is not None and opponent_pet is not None:
            self.is_dummy = False
            self.opponent_id: str | None = str(opponent_user.id)
            self.opponent_pet = opponent_pet
            self.p2_max_hp = 85 + (max(1, int(opponent_pet.get("level", 1))) * 14)
            self.p2_moves = _get_battle_moves(opponent_pet)
        else:
            self.is_dummy = True
            self.opponent_id = None
            dummy_level = max(1, int(challenger_pet.get("level", 1)))
            self.opponent_pet = {
                "name": "Training Dummy",
                "level": dummy_level,
                "equipped_moves": ["Dummy Slam", "Target Bash"],
            }
            self.p2_max_hp = 70 + (dummy_level * 12)
            self.p2_moves = ["Dummy Slam", "Target Bash"]

        self.p2_hp = self.p2_max_hp
        self.p2_guarding = False
        self.turn_user_id = self.challenger_id
        self.finished = False
        self.log: list[str] = [
            f"⚔️ **{self.challenger_pet['name']}** (Lv.{self.challenger_pet['level']}) vs "
            f"**{self.opponent_pet['name']}** (Lv.{self.opponent_pet['level']}) has begun!"
        ]
        self._rebuild_buttons()

    def _rebuild_buttons(self):
        self.clear_items()
        active_moves = self.p1_moves if self.is_dummy or self.turn_user_id == self.challenger_id else self.p2_moves

        for idx, move_name in enumerate(active_moves[:4]):
            btn = discord.ui.Button(
                label=f"⚔️ {move_name}"[:80],
                style=discord.ButtonStyle.primary,
                row=0 if idx < 2 else 1,
            )
            btn.callback = self._make_move_callback(move_name)
            self.add_item(btn)

        guard_btn = discord.ui.Button(label="🛡️ Guard", style=discord.ButtonStyle.secondary, row=2)
        guard_btn.callback = self._guard_callback
        self.add_item(guard_btn)

        forfeit_btn = discord.ui.Button(label="🏳️ Forfeit", style=discord.ButtonStyle.danger, row=2)
        forfeit_btn.callback = self._forfeit_callback
        self.add_item(forfeit_btn)

    def _make_move_callback(self, move_name: str):
        async def callback(interaction: discord.Interaction):
            await self._handle_attack(interaction, move_name)
        return callback

    def _disable_all(self):
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    async def _validate_turn(self, interaction: discord.Interaction) -> bool:
        if self.finished:
            await interaction.response.send_message("This battle is already over.", ephemeral=True)
            return False

        uid = str(interaction.user.id)
        if self.is_dummy:
            if uid != self.challenger_id:
                await interaction.response.send_message("❌ Only the challenger can control this match.", ephemeral=True)
                return False
            return True

        if uid not in {self.challenger_id, self.opponent_id}:
            await interaction.response.send_message("❌ Only the two trainers in this battle can press buttons.", ephemeral=True)
            return False

        if uid != self.turn_user_id:
            await interaction.response.send_message("⏳ Wait for your turn!", ephemeral=True)
            return False

        return True

    def _calc_damage(self, attacker_level: int, defender_guarding: bool, scale: float = 1.0) -> tuple[int, bool]:
        lvl = max(1, int(attacker_level))
        raw = (random.randint(12, 20) + (lvl * 3)) * scale
        crit = random.random() < 0.15
        if crit:
            raw *= 1.35
        if defender_guarding:
            raw *= 0.5
        return max(3, int(raw)), crit

    async def _guard_callback(self, interaction: discord.Interaction):
        if not await self._validate_turn(interaction):
            return

        uid = str(interaction.user.id)
        if uid == self.challenger_id:
            self.p1_guarding = True
            self.log.append(f"🛡️ **{self.challenger_pet['name']}** braces for the next attack!")
            self.turn_user_id = self.opponent_id or "DUMMY"
        else:
            self.p2_guarding = True
            self.log.append(f"🛡️ **{self.opponent_pet['name']}** braces for the next attack!")
            self.turn_user_id = self.challenger_id

        await self._after_action(interaction)

    async def _forfeit_callback(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        if uid not in {self.challenger_id, self.opponent_id}:
            return await interaction.response.send_message("❌ You aren't battling in this match.", ephemeral=True)

        self.finished = True
        self._disable_all()
        if uid == self.challenger_id:
            self.log.append(f"🏳️ **{self.challenger_pet['name']}** forfeited! **{self.opponent_pet['name']}** wins.")
            await interaction.response.edit_message(embed=self._build_embed(), view=self)
        else:
            self.log.append(f"🏳️ **{self.opponent_pet['name']}** forfeited! **{self.challenger_pet['name']}** wins.")
            await self._award_winner(interaction, winner_is_p1=True)
        self.stop()

    async def _handle_attack(self, interaction: discord.Interaction, move_name: str):
        if not await self._validate_turn(interaction):
            return

        uid = str(interaction.user.id)
        if uid == self.challenger_id:
            dmg, crit = self._calc_damage(self.challenger_pet.get("level", 1), self.p2_guarding)
            self.p2_guarding = False
            self.p2_hp = max(0, self.p2_hp - dmg)
            crit_tag = " *(CRITICAL!)*" if crit else ""
            self.log.append(f"💥 **{self.challenger_pet['name']}** used **{move_name}** for **{dmg}** damage!{crit_tag}")
            if self.p2_hp <= 0:
                await self._award_winner(interaction, winner_is_p1=True)
                self.stop()
                return
            self.turn_user_id = self.opponent_id or "DUMMY"
        else:
            dmg, crit = self._calc_damage(self.opponent_pet.get("level", 1), self.p1_guarding)
            self.p1_guarding = False
            self.p1_hp = max(0, self.p1_hp - dmg)
            crit_tag = " *(CRITICAL!)*" if crit else ""
            self.log.append(f"💥 **{self.opponent_pet['name']}** used **{move_name}** for **{dmg}** damage!{crit_tag}")
            if self.p1_hp <= 0:
                await self._award_winner(interaction, winner_is_p1=False)
                self.stop()
                return
            self.turn_user_id = self.challenger_id

        await self._after_action(interaction)

    async def _after_action(self, interaction: discord.Interaction):
        if self.is_dummy and not self.finished and self.turn_user_id == "DUMMY":
            dummy_move = random.choice(self.p2_moves)
            dmg, crit = self._calc_damage(self.opponent_pet.get("level", 1), self.p1_guarding, scale=0.72)
            self.p1_guarding = False
            self.p1_hp = max(0, self.p1_hp - dmg)
            crit_tag = " *(CRITICAL!)*" if crit else ""
            self.log.append(f"🤖 **{self.opponent_pet['name']}** used **{dummy_move}** for **{dmg}** damage!{crit_tag}")
            self.turn_user_id = self.challenger_id
            if self.p1_hp <= 0:
                await self._award_winner(interaction, winner_is_p1=False)
                self.stop()
                return

        self._rebuild_buttons()
        await interaction.response.edit_message(embed=self._build_embed(), view=self)

    async def _award_winner(self, interaction: discord.Interaction, winner_is_p1: bool):
        self.finished = True
        self._disable_all()

        xp_gain = 20 if self.is_dummy else 35
        coin_gain = 50 if self.is_dummy else 120

        if winner_is_p1:
            winner_user = self.challenger_user
            winner_pet = self.challenger_pet
            level_info = _apply_pet_xp(winner_pet, xp_gain)
            _save_updated_pet_for_user(self.challenger_id, winner_pet)
        else:
            winner_user = self.opponent_user
            winner_pet = self.opponent_pet
            level_info = {"leveled_up": False, "new_level": winner_pet.get("level", 1), "newly_unlocked": []}
            if not self.is_dummy and self.opponent_id:
                _apply_pet_xp(winner_pet, xp_gain)
                _save_updated_pet_for_user(self.opponent_id, winner_pet)

        if winner_user is not None and not getattr(winner_user, "bot", False):
            player = get_player(str(winner_user.id))
            player["wallet"] = player.get("wallet", 0) + coin_gain
            update_player(str(winner_user.id), player)

        lvl_text = ""
        if level_info.get("leveled_up"):
            lvl_text = f" 🎉 **Level Up!** Now **Lv.{level_info['new_level']}**!"
            if level_info.get("newly_unlocked"):
                lvl_text += f" ✨ Unlocked: **{', '.join(level_info['newly_unlocked'])}**"

        self.log.append(f"🏆 **{winner_pet['name']}** wins! (+{xp_gain} Pet XP, +🪙 {coin_gain} Coins){lvl_text}")
        await interaction.response.edit_message(embed=self._build_embed(), view=self)

    def _build_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="⚔️ Starlight Pet PvP Arena",
            description="\n".join(self.log[-7:]),
            color=discord.Color.gold() if not self.finished else discord.Color.green(),
        )
        p1_guard = " 🛡️" if self.p1_guarding else ""
        p2_guard = " 🛡️" if self.p2_guarding else ""
        embed.add_field(
            name=f"{self.challenger_pet['name']} (Lv.{self.challenger_pet['level']})",
            value=f"❤️ HP: `{self.p1_hp}/{self.p1_max_hp}`{p1_guard}\n*Moves:* {', '.join(self.p1_moves)}",
            inline=True,
        )
        embed.add_field(
            name=f"{self.opponent_pet['name']} (Lv.{self.opponent_pet['level']})",
            value=f"❤️ HP: `{self.p2_hp}/{self.p2_max_hp}`{p2_guard}\n*Moves:* {', '.join(self.p2_moves)}",
            inline=True,
        )
        if not self.finished:
            turn_label = self.challenger_user.mention if self.turn_user_id == self.challenger_id else (
                self.opponent_user.mention if self.opponent_user else "Training Dummy"
            )
            embed.set_footer(text=f"Active Turn: {turn_label}")
        return embed


class PetPvPChallengeView(discord.ui.View):
    def __init__(self, challenger: discord.abc.User, challenger_pet: dict, opponent: discord.Member, opponent_pet: dict):
        super().__init__(timeout=60)
        self.challenger = challenger
        self.challenger_pet = challenger_pet
        self.opponent = opponent
        self.opponent_pet = opponent_pet
        self.resolved = False

    def _disable_all(self):
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    @discord.ui.button(label="⚔️ Accept Battle", style=discord.ButtonStyle.success)
    async def accept_battle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            return await interaction.response.send_message("❌ Only the challenged trainer can accept or decline.", ephemeral=True)
        self.resolved = True
        self._disable_all()
        battle_view = PetPvPBattleView(
            challenger_user=self.challenger,
            challenger_pet=self.challenger_pet,
            opponent_user=self.opponent,
            opponent_pet=self.opponent_pet,
        )
        await interaction.response.edit_message(embed=battle_view._build_embed(), view=battle_view)
        self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline_battle(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            return await interaction.response.send_message("❌ Only the challenged trainer can accept or decline.", ephemeral=True)
        self.resolved = True
        self._disable_all()
        await interaction.response.edit_message(
            content=f"❌ {self.opponent.mention} declined **{self.challenger.display_name}**'s Pet PvP challenge.",
            embed=None,
            view=self,
        )
        self.stop()


class PetsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="hatch", description="Place an egg from your inventory into your incubator to start hatching!")
    @app_commands.choices(egg_type=[
        app_commands.Choice(name="Common Egg (15m)", value="Common Egg"),
        app_commands.Choice(name="Golden Egg (2h)", value="Golden Egg"),
        app_commands.Choice(name="Celestial Egg (6h)", value="Celestial Egg")
    ])
    async def hatch(self, interaction: discord.Interaction, egg_type: str):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)

        if user_data.get("incubating"):
            return await interaction.response.send_message(
                "❌ Your incubator is already busy! Use `/incubator` to check status or `/claim` when it's finished.",
                ephemeral=True
            )

        player = get_player(user_id)
        inv = player.setdefault("inventory", {})
        egg_key = egg_type.lower()
        owned_eggs = inv.get(egg_key, 0)

        if owned_eggs < 1:
            return await interaction.response.send_message(
                f"❌ You don't have a **{egg_type}** in your inventory! Check `/shop` or claim one from a bundle.",
                ephemeral=True
            )

        inv[egg_key] = owned_eggs - 1
        if inv[egg_key] <= 0:
            inv.pop(egg_key, None)
        update_player(user_id, player)

        user_data["incubating"] = {
            "egg_type": egg_type,
            "finish_time": time.time() + HATCH_TIMES[egg_type],
        }
        save_pets_data(data)

        embed = discord.Embed(
            title="🥚 Incubator Started!",
            description=f"You placed a **{egg_type}** into the incubator.\nCheck back in using `/incubator` to monitor its progress!",
            color=discord.Color.orange()
        )
        embed.set_footer(text=f"Hatch Time: {egg_type}")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="incubator", description="Check the status of your currently incubating egg.")
    async def incubator(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        incubating = data.get(user_id, {}).get("incubating")

        embed = discord.Embed(title="⚙️ Starlight Incubator", color=discord.Color.blurple())
        if not incubating:
            embed.description = "Your incubator is currently empty. Use `/hatch` to start incubating an egg!"
        else:
            egg_type = incubating["egg_type"]
            remaining = int(incubating["finish_time"] - time.time())
            if remaining <= 0:
                embed.description = f"🎉 Your **{egg_type}** has finished hatching! Run **`/claim`** to see what you got!"
                embed.color = discord.Color.green()
            else:
                mins, secs = divmod(remaining, 60)
                hours, mins = divmod(mins, 60)
                time_str = f"{hours}h {mins}m {secs}s" if hours > 0 else f"{mins}m {secs}s"
                embed.description = f"Incubating: **{egg_type}**\n⏱️ **Time Remaining:** {time_str}"
                embed.color = discord.Color.gold()

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="claim", description="Claim your hatched pet from the incubator.")
    async def claim(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)
        incubating = user_data.get("incubating")

        if not incubating:
            return await interaction.response.send_message("❌ You don't have anything currently incubating in your incubator!", ephemeral=True)

        remaining = int(incubating["finish_time"] - time.time())
        if remaining > 0:
            mins, secs = divmod(remaining, 60)
            hours, mins = divmod(mins, 60)
            time_str = f"{hours}h {mins}m {secs}s" if hours > 0 else f"{mins}m {secs}s"
            return await interaction.response.send_message(f"⏳ Your egg is still hatching! Come back in **{time_str}** or check `/incubator`.", ephemeral=True)

        egg_type = incubating["egg_type"]
        unlocked = part1_unlocked()
        hatched_pet_name = _roll_hatched_pet(egg_type, unlocked)
        new_pet = _create_pet_record(hatched_pet_name, moves_feature_unlocked=unlocked)

        user_data["incubating"] = None
        user_data["inventory"].append(new_pet)
        save_pets_data(data)

        moves_line = (
            f"\n**Moves:** {', '.join(new_pet['equipped_moves'])}"
            if unlocked and new_pet.get("equipped_moves")
            else ""
        )

        embed = discord.Embed(
            title="✨ Egg Claimed Successfully!",
            description=f"Your **{egg_type}** hatched into...",
            color=discord.Color.gold()
        )
        embed.add_field(
            name=f"🐾 {new_pet['name']} ({new_pet['rarity']}) • Lv.{new_pet['level']}",
            value=f"**Buff:** {new_pet['buff']}{moves_line}",
            inline=False
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="pets", description="View your pet collection, active companion, or check/swap moves.")
    @app_commands.describe(
        pet_name="Optional pet name when checking/swapping moves (defaults to active pet)",
        manage_moves="Open move list & swap controls for Part 1",
    )
    async def pets(
        self,
        interaction: discord.Interaction,
        pet_name: str | None = None,
        manage_moves: bool = False,
    ):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)

        inventory = user_data.get("inventory", [])
        active_pet = user_data.get("active_pet")
        moves_unlocked = part1_unlocked()

        if manage_moves:
            if not moves_unlocked:
                return await interaction.response.send_message(
                    "🔒 **Pet Moves** unlock with **Pets Update Part 1** on **Friday, December 4, 2026 at 10:00 AM UTC**!",
                    ephemeral=True,
                )

            if pet_name:
                target_pet = next((p for p in inventory if p["name"].lower() == pet_name.lower()), None)
                if not target_pet:
                    return await interaction.response.send_message(f"❌ You don't own a pet named **{pet_name}** in your inventory.", ephemeral=True)
            else:
                target_pet = active_pet
                if not target_pet:
                    return await interaction.response.send_message("❌ Equip a pet with `/equip` or pass `pet_name` to check or swap its moves.", ephemeral=True)

            await interaction.response.send_message(
                embed=_build_moves_embed(target_pet),
                view=PetMovesView(user_id, target_pet),
                ephemeral=True,
            )
            return

        embed = discord.Embed(title=f"🐾 {interaction.user.display_name}'s Pet Collection", color=discord.Color.blurple())
        if active_pet:
            needed = _xp_needed_for_level(active_pet["level"])
            moves_line = f"\n*Moves:* {', '.join(active_pet.get('equipped_moves', [])) or 'None'}" if moves_unlocked else ""
            embed.add_field(
                name="🟢 Active Companion",
                value=(
                    f"**{active_pet['name']}** ({active_pet['rarity']}) • "
                    f"**Lv.{active_pet['level']}** ({active_pet['xp']}/{needed} XP)\n"
                    f"*Buff:* {active_pet['buff']}{moves_line}"
                ),
                inline=False
            )
        else:
            embed.add_field(name="🟢 Active Companion", value="None equipped. Use `/equip` to choose one!", inline=False)

        if not inventory:
            embed.description = "Your inventory is empty! Incubate and hatch some eggs to start your collection."
        else:
            pet_lines = [
                f"• **{p['name']}** ({p['rarity']}) • **Lv.{p['level']}** [{p['xp']}/{_xp_needed_for_level(p['level'])} XP] — *{p['buff']}*"
                for p in inventory
            ]
            embed.add_field(name=f"📦 All Pets ({len(inventory)})", value="\n".join(pet_lines), inline=False)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="equip", description="Equip a companion from your inventory to gain its passive buff.")
    async def equip(self, interaction: discord.Interaction, pet_name: str):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)

        matching_pet = next((p for p in user_data.get("inventory", []) if p["name"].lower() == pet_name.lower()), None)
        if not matching_pet:
            return await interaction.response.send_message(f"❌ You don't own a pet named **{pet_name}** in your inventory.", ephemeral=True)

        user_data["active_pet"] = matching_pet
        save_pets_data(data)

        await interaction.response.send_message(
            f"✅ Successfully equipped **{matching_pet['name']}** (Lv.{matching_pet['level']})! Its passive buff is now active."
        )

    @app_commands.command(name="expedition", description="Send your active pet out on a timed adventure for coins and loot!")
    async def expedition(self, interaction: discord.Interaction, expedition_type: str):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)
        unlocked = part1_unlocked()
        exp_table = get_active_expedition_types(unlocked)

        if expedition_type not in exp_table:
            valid_list = ", ".join(f"`{k}`" for k in exp_table.keys())
            return await interaction.response.send_message(
                f"❌ Unknown expedition type `{expedition_return await interaction.response.send_message(
                f"❌ Unknown expedition type `{expedition_type}`. Available right now: {valid_list}",
                ephemeral=True
            )

        active_pet = user_data.get("active_pet")
        if not active_pet:
            return await interaction.response.send_message(
                "❌ You must have an active pet equipped (`/equip`) before sending them on an expedition!",
                ephemeral=True
            )

        if user_data.get("expedition"):
            return await interaction.response.send_message(
                "❌ Your pet is already out on an expedition! Check status with `/expedition-status` or claim when ready.",
                ephemeral=True
            )

        base_duration = exp_table[expedition_type]["duration"]
        speed_mult = _get_expedition_speed_multiplier(active_pet.get("name"), unlocked)
        if speed_mult != 1.0:
            base_duration = max(60, int(base_duration * speed_mult))

        user_data["expedition"] = {
            "type": expedition_type,
            "finish_time": time.time() + base_duration,
            "pet_id": active_pet.get("pet_id"),
            "pet_name": active_pet["name"]
        }
        save_pets_data(data)

        mins = max(1, base_duration // 60)
        embed = discord.Embed(
            title="🗺️ Pet Expedition Started!",
            description=f"**{active_pet['name']}** set off on a **{expedition_type}** (~{mins}m)!",
            color=discord.Color.green()
        )
        embed.add_field(name="Companion Buff Active", value=active_pet["buff"], inline=False)
        embed.set_footer(text="Check back when the timer completes to claim your rewards!")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="expedition-status", description="Check the progress of your pet's current expedition.")
    async def expedition_status(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        expedition = data.get(user_id, {}).get("expedition")

        embed = discord.Embed(title="🧭 Expedition Status", color=discord.Color.blurple())
        if not expedition:
            embed.description = "Your pet is resting at home. Use `/expedition` to send them on an adventure!"
        else:
            exp_type = expedition["type"]
            pet_name = expedition["pet_name"]
            remaining = int(expedition["finish_time"] - time.time())
            if remaining <= 0:
                embed.description = f"🎉 **{pet_name}** has returned from their **{exp_type}**!\nRun **`/claim-expedition`** to collect your loot!"
                embed.color = discord.Color.green()
            else:
                mins, secs = divmod(remaining, 60)
                hours, mins = divmod(mins, 60)
                time_str = f"{hours}h {mins}m {secs}s" if hours > 0 else f"{mins}m {secs}s"
                embed.description = f"🐾 **Pet:** {pet_name}\n🗺️ **Mission:** {exp_type}\n⏱️ **Time Remaining:** {time_str}"
                embed.color = discord.Color.gold()

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="claim-expedition", description="Claim rewards from your completed pet expedition.")
    async def claim_expedition(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)
        expedition = user_data.get("expedition")

        if not expedition:
            return await interaction.response.send_message("❌ Your pet isn't currently on an expedition!", ephemeral=True)

        remaining = int(expedition["finish_time"] - time.time())
        if remaining > 0:
            mins, secs = divmod(remaining, 60)
            hours, mins = divmod(mins, 60)
            time_str = f"{hours}h {mins}m {secs}s" if hours > 0 else f"{mins}m {secs}s"
            return await interaction.response.send_message(f"⏳ Your pet is still on their expedition! Return in **{time_str}**.", ephemeral=True)

        unlocked = part1_unlocked()
        exp_table = get_active_expedition_types(unlocked)
        exp_type = expedition["type"]
        pet_id = expedition.get("pet_id")
        pet_name = expedition["pet_name"]
        active_pet = user_data.get("active_pet")

        if not unlocked:
            fallback = LEGACY_EXPEDITION_TYPES.get(exp_type, LEGACY_EXPEDITION_TYPES["Short Patrol"])
            coins_earned = int(fallback["base_coins"])
            loot_item = None
            loot_qty = 0
            xp_gained = 0
            level_result = {"leveled_up": False, "new_level": 1, "newly_unlocked": []}
        else:
            info = exp_table.get(exp_type, PART_1_EXPEDITION_TYPES["Quick Scout"])
            coins_earned = int(_weighted_choice(info.get("coin_pool", []), "amount") or 0)
            loot_item = _weighted_choice(info.get("loot_pool", []), "item")
            loot_qty = 0
            if loot_item:
                for entry in info.get("loot_pool", []):
                    if entry.get("item") == loot_item:
                        loot_qty = int(entry.get("qty", 1))
                        break

            target_pet = None
            if pet_id:
                target_pet = next((p for p in user_data.get("inventory", []) if p.get("pet_id") == pet_id), None)
            if target_pet is None:
                target_pet = next((p for p in user_data.get("inventory", []) if p.get("name") == pet_name), None)

            xp_gained = int(info.get("pet_xp", 25))
            level_result = {"leveled_up": False, "new_level": 1, "newly_unlocked": []}
            if target_pet is not None:
                level_result = _apply_pet_xp(target_pet, xp_gained)
                if active_pet and active_pet.get("pet_id") == target_pet.get("pet_id"):
                    user_data["active_pet"] = target_pet

        if active_pet:
            coins_earned = int(coins_earned * _get_expedition_coin_multiplier(active_pet.get("name"), unlocked))

        player = get_player(user_id)
        player["wallet"] = player.get("wallet", 0) + coins_earned
        if loot_item and loot_qty > 0:
            materials = player.setdefault("materials", {})
            materials[loot_item] = materials.get(loot_item, 0) + loot_qty
        update_player(user_id, player)

        user_data["expedition"] = None
        save_pets_data(data)

        embed = discord.Embed(
            title="🎁 Expedition Successful!",
            description=f"**{pet_name}** returned safely from the **{exp_type}** with loot!",
            color=discord.Color.gold()
        )
        embed.add_field(name="💰 Coins Earned", value=f"🪙 {coins_earned:,} Coins (added to wallet)", inline=True)
        if unlocked and xp_gained > 0:
            embed.add_field(name="⭐ Pet XP", value=f"+{xp_gained} XP (Lv.{level_result['new_level']})", inline=True)
        if loot_item and loot_qty > 0:
            embed.add_field(name="🎒 Material Loot", value=f"{loot_qty}x `{loot_item}`", inline=False)
        if unlocked and level_result["leveled_up"]:
            move_note = f"\n✨ **New Move(s):** {', '.join(level_result['newly_unlocked'])}" if level_result["newly_unlocked"] else ""
            embed.add_field(
                name="🎉 Level Up!",
                value=f"**{pet_name}** reached **Level {level_result['new_level']}**!{move_note}",
                inline=False
            )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="pet-pvp", description="Battle a Training Dummy or challenge another player's active pet.")
    @app_commands.describe(opponent="Optional player to challenge (leave blank to battle a Training Dummy)")
    async def pet_pvp(self, interaction: discord.Interaction, opponent: discord.Member | None = None):
        if not part1_unlocked():
            return await interaction.response.send_message(
                "🔒 **Pet PvP & Sparring** is gated until **Pets Update Part 1** on **Friday, December 4, 2026 at 10:00 AM UTC**!",
                ephemeral=True
            )

        user_id = str(interaction.user.id)
        data = load_pets_data()
        user_data = _normalize_user_data(data, user_id)
        active_pet = user_data.get("active_pet")

        if not active_pet:
            return await interaction.response.send_message(
                "❌ Equip a pet with `/equip` before starting a pet match!",
                ephemeral=True
            )

        if opponent is None:
            battle_view = PetPvPBattleView(challenger_user=interaction.user, challenger_pet=active_pet)
            return await interaction.response.send_message(embed=battle_view._build_embed(), view=battle_view)

        if opponent.id == interaction.user.id:
            return await interaction.response.send_message("❌ You can't challenge yourself—leave `opponent` empty to battle a Training Dummy!", ephemeral=True)

        if opponent.bot:
            return await interaction.response.send_message("❌ Leave `opponent` empty to battle a Training Dummy!", ephemeral=True)

        opp_data = _normalize_user_data(data, str(opponent.id))
        opp_pet = opp_data.get("active_pet")
        if not opp_pet:
            return await interaction.response.send_message(
                f"❌ **{opponent.display_name}** doesn't have an active pet equipped right now!",
                ephemeral=True
            )

        save_pets_data(data)
        invite_embed = discord.Embed(
            title="⚔️ Pet PvP Challenge!",
            description=(
                f"{opponent.mention}, **{interaction.user.display_name}** wants to battle!\n\n"
                f"**{active_pet['name']}** (Lv.{active_pet['level']}) vs **{opp_pet['name']}** (Lv.{opp_pet['level']})"
            ),
            color=discord.Color.orange(),
        )
        challenge_view = PetPvPChallengeView(interaction.user, active_pet, opponent, opp_pet)
        await interaction.response.send_message(content=opponent.mention, embed=invite_embed, view=challenge_view)


async def setup(bot):
    await bot.add_cog(PetsCog(bot))
