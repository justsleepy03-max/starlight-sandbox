import os
import json
import random
import time
import discord
from discord.ext import commands
from database import get_player, update_player
from items import ARMORS, SWORDS

DATA_DIR = "/app/data"
PETS_FILE = os.path.join(DATA_DIR, "pets.json")
DAILY_COOLDOWN_SECONDS = 24 * 60 * 60
DAILY_COIN_REWARD = 500

HEALING_ITEMS = {
    "minor hp bottle": {"heal": 35, "max_hp_boost": 0},
    "greater hp bottle": {"heal": 120, "max_hp_boost": 0},
    "starlight elixir": {"heal": 250, "max_hp_boost": 25},
    "celestial vitality draught": {"heal": 500, "max_hp_boost": 75},
    "transcendent life flask": {"heal": 1000, "max_hp_boost": 150},
}

HEALING_PRIORITY = [
    "minor hp bottle",
    "greater hp bottle",
    "starlight elixir",
    "celestial vitality draught",
    "transcendent life flask",
]

BETA_BUNDLE_ITEMS = {
    "minor hp bottle": 5,
    "greater hp bottle": 3,
    "starlight elixir": 2,
    "celestial vitality draught": 1,
    "common lootbox": 3,
    "uncommon lootbox": 2,
    "rare lootbox": 2,
    "epic lootbox": 1,
    "golden egg": 1,
    "wood": 25,
    "fish": 20,
    "iron ore": 15,
    "soft bark": 10,
    "ancient stone": 10,
    "river pearl": 10,
    "sweet nectar": 10,
    "crystal shard": 10,
}


def load_pets_data():
    if not os.path.exists(PETS_FILE):
        return {}
    try:
        with open(PETS_FILE, "r") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return {}

def get_cooldown_multiplier(user_id):
    """Checks user's active pet and returns cooldown multiplier (e.g. 0.90 for -10%)."""
    data = load_pets_data()
    user_data = data.get(str(user_id), {})
    active_pet = user_data.get("active_pet")

    if not active_pet:
        return 1.0

    pet_name = active_pet.get("name")
    if pet_name == "Starlight Celestial Spirit":
        return 0.90  # -10% cooldown
    elif pet_name == "Shadow Mouse":
        return 0.99  # -1% cooldown

    return 1.0


QUEST_POOL = [
    {"id": "hunt_monsters", "title": "Monster Slayer", "desc": "Hunt 5 times in the wild", "target": 5, "type": "hunt", "reward_coins": 500, "reward_xp": 500, "min_area": 1},
    {"id": "gather_wood", "title": "Lumberjack Duty", "desc": "Collect 15 Wood", "target": 15, "type": "chop", "reward_coins": 500, "reward_xp": 400, "min_area": 1},
    {"id": "catch_fish", "title": "Master Angler", "desc": "Catch 10 Fish", "target": 10, "type": "fish", "reward_coins": 500, "reward_xp": 400, "min_area": 1},
    {"id": "mine_ore", "title": "Master Miner", "desc": "Mine 10 Iron Ore", "target": 10, "type": "mine", "reward_coins": 500, "reward_xp": 600, "min_area": 5},
    {"id": "forge_gear", "title": "Master Blacksmith", "desc": "Craft or upgrade your gear", "target": 1, "type": "craft", "reward_coins": 500, "reward_xp": 1000, "min_area": 2},
]

AREA_BIOMES = {
    1: {"name": "Whispering Woods", "drop": "soft bark"},
    2: {"name": "Crumbling Ruins", "drop": "ancient stone"},
    3: {"name": "Sunken Riverbank", "drop": "river pearl"},
    4: {"name": "Glimmering Meadows", "drop": "sweet nectar"},
    5: {"name": "Crystal Caverns", "drop": "crystal shard"},
    6: {"name": "Shadowed Thicket", "drop": "shadow petal"},
    7: {"name": "Volcanic Caldera", "drop": "magma core"},
    8: {"name": "Whispering Windplains", "drop": "gale feather"},
    9: {"name": "Frozen Tundra", "drop": "everfrost ice"},
    10: {"name": "Dragon’s Spire", "drop": "dragon scale"},
    11: {"name": "Temporal Rift", "drop": "chrono dust"},
    12: {"name": "Celestial Sanctuary", "drop": "starlight essence"},
    13: {"name": "Abyssal Depths", "drop": "void matter"},
    14: {"name": "Mythic Overgrowth", "drop": "world-tree sap"},
    15: {"name": "The Transcendence Core", "drop": "singularity core"},
}

AREA_UNLOCKS = {
    1: "Default: v!hunt, v!adventure, v!gather wood, v!gather fish, v!shop, v!inventory, v!quest view",
    2: "v!enchant, v!area, v!training",
    3: "v!axe, v!net, v!pickup",
    4: "v!ladder, v!guild, v!farm",
    5: "v!gather mine, v!multidice, v!cook, v!casino",
    6: "v!bowsaw, v!boat, v!pickaxe",
    7: "v!refine, v!big arena, v!alchemy",
    8: "v!tractor, v!wheel",
    9: "v!chainsaw, v!bigboat",
    10: "v!drill, v!minintboss",
    11: "v!time travel, v!forge, v!greenhouse",
    12: "v!dynamite, v!pets, v!petadventure, v!ultraining, v!badge",
    13: "v!transmute, v!hardmode hunt",
    14: "v!hardmode adventure, v!big dice",
    15: "v!time jump, v!transcend",
}

AREA_LEVEL_REQUIREMENTS = {
    1: 1, 2: 3, 3: 6, 4: 9, 5: 12, 6: 15, 7: 18, 8: 21, 9: 24, 10: 27, 11: 30, 12: 33, 13: 36, 14: 39, 15: 42
}


# --- INTERACTIVE VIEWS & MODALS ---
class GearSelect(discord.ui.Select):
    def __init__(self, cog, user_id: str, slot: str, current_tier: int):
        self.cog = cog
        self.user_id = user_id
        self.slot = slot  # "weapon" or "armor"

        catalog = SWORDS if slot == "weapon" else ARMORS
        options = []
        for tier, data in catalog.items():
            name = str(data.get("name", f"Tier {tier}")).title()
            stat_label = (
                f"AT {data.get('at', tier)}"
                if slot == "weapon"
                else f"DEF {data.get('def', 0)}"
            )
            is_equipped = tier == current_tier
            options.append(
                discord.SelectOption(
                    label=f"T{tier}: {name}"[:100],
                    value=str(tier),
                    description=(f"Equipped • {stat_label}" if is_equipped else stat_label)[:100],
                    emoji="✅" if is_equipped else ("⚔️" if slot == "weapon" else "🛡️"),
                    default=is_equipped,
                )
            )

        placeholder = (
            "Choose a sword/weapon tier to equip..."
            if slot == "weapon"
            else "Choose an armor tier to equip..."
        )
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options[:25],
            custom_id=f"rpg_select_{slot}",
        )

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This gear menu doesn't belong to you! Use `v!profile` to open your own.",
                ephemeral=True,
            )
            return

        chosen_tier = int(self.values[0])
        p = get_player(self.user_id)
        if not isinstance(p, dict) or not p:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        if self.slot == "weapon":
            data = SWORDS.get(chosen_tier)
            if not data:
                await interaction.response.send_message("❌ Invalid weapon tier.", ephemeral=True)
                return
            origin = p.get("sword_origin", "shop")
            p["sword_tier"] = chosen_tier
            p["sword_origin"] = origin
            update_player(self.user_id, p)
            perk = " (+15% Hunt Coins)" if origin == "crafted" else ""
            msg = f"⚔️ Equipped **Tier {chosen_tier}: {data['name'].title()}** `[{origin.upper()}]`{perk}!"
        else:
            data = ARMORS.get(chosen_tier)
            if not data:
                await interaction.response.send_message("❌ Invalid armor tier.", ephemeral=True)
                return
            origin = p.get("armor_origin", "shop")
            p["armor_tier"] = chosen_tier
            p["armor_origin"] = origin
            update_player(self.user_id, p)
            perk = " (+25% Gathering Yield)" if origin == "crafted" else ""
            msg = f"🛡️ Equipped **Tier {chosen_tier}: {data['name'].title()}** `[{origin.upper()}]`{perk}!"

        await interaction.response.edit_message(content=msg, view=None)


class GearSelectView(discord.ui.View):
    def __init__(self, cog, user_id: str, slot: str, current_tier: int):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.add_item(GearSelect(cog, user_id, slot, current_tier))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This gear menu doesn't belong to you! Use `v!profile` to open your own.",
                ephemeral=True,
            )
            return False
        return True


class RPGActionView(discord.ui.View):
    def __init__(self, cog, user_id):
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This action menu doesn't belong to you! Use `v!profile` to open your own.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="⚔️ Hunt", style=discord.ButtonStyle.danger, custom_id="rpg_hunt")
    async def hunt_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.execute_hunt(interaction)

    @discord.ui.button(label="🗺️ Adventure", style=discord.ButtonStyle.primary, custom_id="rpg_adventure")
    async def adventure_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.execute_adventure(interaction)

    @discord.ui.button(label="🪓 Chop", style=discord.ButtonStyle.success, custom_id="rpg_chop")
    async def chop_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.execute_chop(interaction)

    @discord.ui.button(label="🎣 Fish", style=discord.ButtonStyle.secondary, custom_id="rpg_fish")
    async def fish_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.execute_fish(interaction)

    @discord.ui.button(label="⚔️ Sword", style=discord.ButtonStyle.secondary, custom_id="rpg_equip_sword")
    async def equip_sword_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = get_player(self.user_id)
        current_tier = int(p.get("sword_tier", 1)) if isinstance(p, dict) else 1
        view = GearSelectView(self.cog, self.user_id, "weapon", current_tier)
        await interaction.response.send_message(
            "⚔️ Select which sword/weapon tier to equip:",
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(label="🛡️ Armor", style=discord.ButtonStyle.secondary, custom_id="rpg_equip_armor")
    async def equip_armor_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = get_player(self.user_id)
        current_tier = int(p.get("armor_tier", 1)) if isinstance(p, dict) else 1
        view = GearSelectView(self.cog, self.user_id, "armor", current_tier)
        await interaction.response.send_message(
            "🛡️ Select which armor tier to equip:",
            view=view,
            ephemeral=True,
        )


class AreaSelect(discord.ui.Select):
    def __init__(self, cog, user_id: str, current_area: int, unlocked_area: int):
        self.cog = cog
        self.user_id = str(user_id)

        max_unlocked = max(1, int(unlocked_area or 1))
        options = []
        for a_id in range(1, max_unlocked + 1):
            b_name = AREA_BIOMES.get(a_id, {}).get("name", f"Area {a_id}")
            req_lvl = AREA_LEVEL_REQUIREMENTS.get(a_id, 1)
            is_current = a_id == current_area
            desc = (
                f"Current location (Lv. {req_lvl}+)"
                if is_current
                else f"Travel to {b_name} (Lv. {req_lvl}+)"
            )[:100]
            options.append(
                discord.SelectOption(
                    label=f"Area {a_id}: {b_name}"[:100],
                    value=str(a_id),
                    description=desc,
                    emoji="📍" if is_current else "🧭",
                    default=is_current,
                )
            )

        super().__init__(
            placeholder="Select an unlocked area to travel to...",
            min_values=1,
            max_values=1,
            options=options[:25],
        )

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This travel menu doesn't belong to you! Use `v!area` to open your own.",
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        try:
            chosen_area = int(self.values[0])
            p = get_player(self.user_id)
            if not isinstance(p, dict):
                await interaction.followup.send(
                    "❌ Could not load your player profile.", ephemeral=True
                )
                return

            unlocked = self.cog._sync_unlocked_area(p)
            if chosen_area > unlocked:
                req_lvl = AREA_LEVEL_REQUIREMENTS.get(chosen_area, 1)
                await interaction.followup.send(
                    f"🔒 **Area {chosen_area}** is locked! Reach **Level {req_lvl}** first.",
                    ephemeral=True,
                )
                return

            p["area"] = chosen_area
            update_player(self.user_id, p)

            embed = self.cog.build_area_embed(p, unlocked)
            new_view = AreaTravelView(self.cog, self.user_id, chosen_area, unlocked)
            biome_name = AREA_BIOMES.get(chosen_area, {}).get("name", "Unknown Biome")
            unlock_info = AREA_UNLOCKS.get(chosen_area, "")
            unlock_line = f"\n🔓 *Unlocks:* {unlock_info}" if unlock_info else ""

            await interaction.edit_original_response(embed=embed, view=new_view)
            await interaction.followup.send(
                f"🧭 Traveled to **Area {chosen_area} – {biome_name}**!{unlock_line}",
                ephemeral=True,
            )
        except Exception as exc:
            print(f"[AreaSelect.callback error] {type(exc).__name__}: {exc}")
            await interaction.followup.send(
                "⚠️ Something went wrong while traveling. Check the bot logs for details.",
                ephemeral=True,
            )


class AreaTravelView(discord.ui.View):
    def __init__(self, cog, user_id: str, current_area: int, unlocked_area: int):
        super().__init__(timeout=900)
        self.user_id = str(user_id)
        self.add_item(AreaSelect(cog, user_id, current_area, unlocked_area))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This travel menu doesn't belong to you! Use `v!area` to open your own.",
                ephemeral=True,
            )
            return False
        return True

class EconomyAmountModal(discord.ui.Modal):
    def __init__(self, cog, user_id: str, action: str, source_view: "EconomyView"):
        title = "Deposit Coins to Bank" if action == "deposit" else "Withdraw Coins to Wallet"
        super().__init__(title=title)
        self.cog = cog
        self.user_id = user_id
        self.action = action
        self.source_view = source_view

        self.amount_input = discord.ui.TextInput(
            label="Amount (or type 'all')",
            placeholder="e.g. 500 or all",
            required=True,
            max_length=20,
        )
        self.add_item(self.amount_input)

    async def on_submit(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This economy menu doesn't belong to you! Use `v!economy` to open your own.",
                ephemeral=True,
            )
            return

        raw = self.amount_input.value.strip().lower()
        if self.action == "deposit":
            ok, msg, embed = self.cog.perform_deposit(self.user_id, raw, interaction.user.display_name)
        else:
            ok, msg, embed = self.cog.perform_withdraw(self.user_id, raw, interaction.user.display_name)

        if not ok:
            await interaction.response.send_message(msg, ephemeral=True)
            return

        await interaction.response.edit_message(embed=embed, view=self.source_view)
        await interaction.followup.send(msg, ephemeral=True)


class EconomyView(discord.ui.View):
    def __init__(self, cog, user_id: str):
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message(
                "❌ This economy menu doesn't belong to you! Use `v!economy` to open your own.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="💰 Balance", style=discord.ButtonStyle.primary, custom_id="econ_bal")
    async def balance_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = self.cog.build_balance_embed(self.user_id, interaction.user.display_name)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🏦 Deposit", style=discord.ButtonStyle.success, custom_id="econ_deposit")
    async def deposit_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(EconomyAmountModal(self.cog, self.user_id, "deposit", self))

    @discord.ui.button(label="💸 Withdraw", style=discord.ButtonStyle.secondary, custom_id="econ_withdraw")
    async def withdraw_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(EconomyAmountModal(self.cog, self.user_id, "withdraw", self))


class HelpView(discord.ui.View):
    def __init__(self, cog, user_id):
        super().__init__(timeout=120)
        self.cog = cog
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ This help menu doesn't belong to you!", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="⚔️ RPG Core", style=discord.ButtonStyle.primary, custom_id="help_rpg")
    async def rpg_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(title="✨ Starlight Sandbox - RPG Core Commands", color=discord.Color.blurple())
        embed.add_field(
            name="Actions & Hub",
            value=(
                "`v!profile` - View stats & action hub\n"
                "`v!hunt` - Hunt monsters in current biome\n"
                "`v!adventure` - Embark on an epic adventure\n"
                "`v!gather wood` / `fish` / `mine` - Gather resources in your biome\n"
                "`v!heal` - Use potions or life boosts to recover HP"
            ),
            inline=False,
        )
        embed.add_field(
            name="Progression & Economy",
            value=(
                "`v!area` - View biomes/unlocks or travel via dropdown menu\n"
                "`v!inventory` - Check items & materials\n"
                "`v!economy` - Balance, deposit & withdraw button hub\n"
                "`v!daily` - Claim daily coins\n"
                "`v!open` - Open loot boxes\n"
                "`v!quest view` / `claim` / `abandon` - Manage quests\n"
                "`v!givebundle` - Owner-only beta bundle reward command"
            ),
            inline=False,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🗺️ Area Expansions", style=discord.ButtonStyle.success, custom_id="help_areas")
    async def areas_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(title="🗺️ Starlight Sandbox - Area Expansions (Areas 2–15)", color=discord.Color.green())
        embed.add_field(name="Early Biomes (Areas 2–6)", value="`v!enchant`, `v!training`, `v!axe`, `v!net`, `v!pickup`, `v!ladder`, `v!farm`, `v!multidice`, `v!cook`, `v!casino`, `v!bowsaw`, `v!boat`, `v!pickaxe`", inline=False)
        embed.add_field(name="Mid-High Biomes (Areas 7–12)", value="`v!refine`, `v!big_arena`, `v!alchemy`, `v!tractor`, `v!wheel`, `v!chainsaw`, `v!bigboat`, `v!drill`, `v!minintboss`, `v!time_travel`, `v!temporal_forge`, `v!greenhouse`, `v!dynamite`, `v!petadventure`, `v!ultraining`, `v!badge`", inline=False)
        embed.add_field(name="Endgame Biomes (Areas 13–15)", value="`v!transmute`, `v!hardmode hunt`, `v!hardmode adventure`, `v!big_dice`, `v!time_jump`, `v!transcend`", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🎉 Party Games", style=discord.ButtonStyle.secondary, custom_id="help_party")
    async def party_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(title="🎉 Starlight Sandbox - Party Games Suite", color=discord.Color.gold())
        embed.add_field(name="Interactive Games", value="`v!cah` - Play Cards Against Humanity with buttons\n`v!trivia` - Test knowledge with interactive buttons\n`v!connect4` - Play Connect Four board with column buttons\n`v!bingo` - Generate a community Bingo card", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)


class RpgCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _sync_unlocked_area(self, p: dict) -> int:
        level = int(p.get("level", 1))
        unlocked = int(p.get("unlocked_area", p.get("area", 1)))
        eligible = 1
        for area_id, req_level in AREA_LEVEL_REQUIREMENTS.items():
            if level >= req_level:
                eligible = area_id
        if eligible > unlocked:
            unlocked = eligible
        p["unlocked_area"] = unlocked
        return unlocked

    def build_area_embed(self, p: dict, unlocked: int) -> discord.Embed:
        current_area = int(p.get("area", 1))
        current_biome = AREA_BIOMES.get(current_area, {}).get("name", "Unknown")
        lines = []
        for a_id in range(1, 16):
            b_name = AREA_BIOMES.get(a_id, {}).get("name", "Unknown")
            req_lvl = AREA_LEVEL_REQUIREMENTS.get(a_id, 1)
            marker = "📍 " if a_id == current_area else ("✅ " if a_id <= unlocked else "🔒 ")
            lines.append(f"{marker}**Area {a_id}:** {b_name} *(Lv. {req_lvl}+)*")

        embed = discord.Embed(
            title="🗺️ Biomes & Area Travel",
            description="\n".join(lines),
            color=discord.Color.green(),
        )
        embed.add_field(
            name="Current Location",
            value=f"Area {current_area} (**{current_biome}**) • Highest Unlocked: **Area {unlocked}**",
            inline=False,
        )
        embed.set_footer(text="Select an unlocked biome from the dropdown menu below to travel!")
        return embed

    def _update_quest_progress(self, p, action_type, amount=1):
        active = p.get("active_quest")
        if active and active["type"] == action_type and active["progress"] < active["target"]:
            active["progress"] = min(active["target"], active["progress"] + amount)

    def _advance_biome_quest(self, p, action_type, amount=1):
        bq = p.get("active_biome_quest")
        if not isinstance(bq, dict):
            return
        if bq.get("type") != action_type:
            return
        if action_type != "craft" and p.get("area", 1) != bq.get("area"):
            return
        target = int(bq.get("target", 1))
        bq["progress"] = min(target, int(bq.get("progress", 0)) + amount)

    def _check_level_up(self, p):
        xp_needed = p["level"] * 250
        messages = []

        while p["xp"] >= xp_needed:
            p["xp"] -= xp_needed
            p["level"] += 1
            p["max_hp"] += 20
            p["hp"] = p["max_hp"]
            messages.append(f"\n🎉 **LEVEL UP!** You reached **Level {p['level']}**! Max HP increased to {p['max_hp']}.")
            xp_needed = p["level"] * 250

        current_level = p.get("level", 1)
        current_unlocked = p.get("unlocked_area", p.get("area", 1))

        highest_eligible = 1
        for area_id, req_level in AREA_LEVEL_REQUIREMENTS.items():
            if current_level >= req_level:
                highest_eligible = area_id

        if highest_eligible > current_unlocked:
            p["unlocked_area"] = highest_eligible
            new_biome_name = AREA_BIOMES.get(highest_eligible, {}).get("name", "Unknown Zone")
            messages.append(f"\n🚀 **AREA UNLOCKED!** Your level progression automatically unlocked **Area {highest_eligible} ({new_biome_name})**!")

        return "".join(messages)

    def _get_gear_multipliers(self, p):
        sword_origin = p.get("sword_origin", "shop")
        armor_origin = p.get("armor_origin", "shop")

        coin_mult = 1.15 if sword_origin == "crafted" else 1.0  # Crafted swords give +15% hunt coins
        gathering_mult = 1.25 if armor_origin == "crafted" else 1.0  # Crafted armor gives +25% gathering yield

        return coin_mult, gathering_mult

    def _calculate_enemy_damage(self, p, encounter_type="mob"):
        """50% chance to deal damage; scales with area and reduces via equipped armor defense."""
        if random.random() >= 0.50:
            return 0  # 50% chance the enemy misses / player evades

        area = p.get("area", 1)
        armor_tier = p.get("armor_tier", 1)
        armor_def = ARMORS.get(armor_tier, {}).get("def", 0)

        if encounter_type == "boss":
            raw_dmg = random.randint(20, 35) * area
            mitigated = raw_dmg - int(armor_def * 0.6)
            return max(5, mitigated)
        elif encounter_type == "miniboss":
            raw_dmg = random.randint(12, 22) * area
            mitigated = raw_dmg - int(armor_def * 0.55)
            return max(3, mitigated)
        else:
            raw_dmg = random.randint(5, 12) * area
            mitigated = raw_dmg - int(armor_def * 0.5)
            return max(1, mitigated)
    def build_balance_embed(self, uid: str, display_name: str) -> discord.Embed:
        p = get_player(uid)
        wallet = p.get("wallet", 0)
        bank = p.get("bank", 0)
        embed = discord.Embed(title=f"🪙 {display_name}'s Economy Hub", color=discord.Color.gold())
        embed.add_field(
            name="Balances",
 value=f"🪙 **Wallet:** {wallet:,} coins\n🏛️ **Bank:** {bank:,} coins\n💎 **Total:** {wallet + bank:,} coins",
            inline=False,
        )
        embed.set_footer(text="Use the buttons below to refresh balance, deposit, or withdraw.")
        return embed

    def perform_deposit(self, uid: str, raw_amount: str, display_name: str):
        p = get_player(uid)
        wallet = p.get("wallet", 0)
        bank = p.get("bank", 0)

        if raw_amount in ("all", "max"):
            amount = wallet
        else:
            cleaned = raw_amount.replace(",", "")
            if not cleaned.isdigit():
                return False, "❌ Enter a positive number or `all`.", None
            amount = int(cleaned)

        if amount <= 0:
            return False, "❌ You don't have any coins to deposit!", None
        if amount > wallet:
            return False, f"❌ You only have **🪙 {wallet:,}** coins in your wallet!", None

        p["wallet"] = wallet - amount
        p["bank"] = bank + amount
        update_player(uid, p)
        return True, f"🏦 Deposited **🪙 {amount:,}** coins into your bank!", self.build_balance_embed(uid, display_name)

    def perform_withdraw(self, uid: str, raw_amount: str, display_name: str):
        p = get_player(uid)
        wallet = p.get("wallet", 0)
        bank = p.get("bank", 0)

        if raw_amount in ("all", "max"):
            amount = bank
        else:
            cleaned = raw_amount.replace(",", "")
            if not cleaned.isdigit():
                return False, "❌ Enter a positive number or `all`.", None
            amount = int(cleaned)

        if amount <= 0:
            return False, "❌ You don't have any coins in your bank to withdraw!", None
        if amount > bank:
            return False, f"❌ You only have **🪙 {bank:,}** coins in your bank!", None

        p["bank"] = bank - amount
        p["wallet"] = wallet + amount
        update_player(uid, p)
        return True, f"💸 Withdrew **🪙 {amount:,}** coins to your wallet!", self.build_balance_embed(uid, display_name)

    @commands.command(name="daily")
    async def daily(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        p = get_player(uid)
        now = time.time()
        last_daily = p.get("last_daily", 0)

        try:
            last_daily_ts = float(last_daily)
        except (TypeError, ValueError):
            last_daily_ts = 0.0
        elapsed = now - last_daily_ts
        if elapsed < DAILY_COOLDOWN_SECONDS:
            remaining = int(DAILY_COOLDOWN_SECONDS - elapsed)
            hours, rem = divmod(remaining, 3600)
            minutes, seconds = divmod(rem, 60)
            await ctx.send(
                f"⏳ You've already claimed your daily reward! Come back in **{hours}h {minutes}m {seconds}s**."
            )
            return

        p["last_daily"] = now
        p["wallet"] = p.get("wallet", 0) + DAILY_COIN_REWARD
        level_msg = self._check_level_up(p)
        update_player(uid, p)

        await ctx.send(
            f"🎁 **Daily Reward Claimed!** You received **+🪙 {DAILY_COIN_REWARD:,}** coins in your wallet.{level_msg}"
        )

    @commands.command(name="givebundle")
    @commands.is_owner()
    async def givebundle(
        self,
        ctx: commands.Context,
        member: discord.Member,
        coins: int = 5000,
        include_pack: bool = True,
        *,
        bundle_name: str = "Patch 4/5 Beta Tester Bundle",
    ):
        uid = str(member.id)
        p = get_player(uid)
        inv = p.setdefault("inventory", {})

        if coins > 0:
            p["wallet"] = p.get("wallet", 0) + coins

        granted_count = 0
        if include_pack:
            for item_key, qty in BETA_BUNDLE_ITEMS.items():
                if qty > 0:
                    inv[item_key.lower()] = inv.get(item_key.lower(), 0) + qty
                    granted_count += 1

        claimed = p.setdefault("claimed_beta_bundles", [])
        if bundle_name not in claimed:
            claimed.append(bundle_name)

        level_msg = self._check_level_up(p)
        update_player(uid, p)

        await ctx.send(
            f"🎁 Granted **{bundle_name}** to {member.mention}! "
            f"+🪙 **{coins:,}** coins and **{granted_count}** item types added to inventory.{level_msg}"
        )

    @commands.command(name="economy")
    async def economy(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        embed = self.build_balance_embed(uid, ctx.author.display_name)
        view = EconomyView(self, uid)
        await ctx.send(embed=embed, view=view)

    @commands.command(name="help")
    async def help(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        embed = discord.Embed(
            title="🌟 Starlight Sandbox - Help Hub",
            description="Select a category using the buttons below to explore the core RPG loop, area-locked expansion commands, and party games!",
            color=discord.Color.blurple(),
        )
        embed.set_footer(text="Starlight Community Bot • Button Navigation")
        view = HelpView(self, uid)
        await ctx.send(embed=embed, view=view)

    @commands.command(name="profile")
    async def profile(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        p = get_player(uid)
        if not isinstance(p, dict) or not p:
            await ctx.send("❌ No RPG profile found yet. Try running a starter command like `v!daily` or `v!hunt` first!")
            return

        area = int(p.get("area", 1))
        unlocked_area = int(p.get("unlocked_area", area))
        biome = AREA_BIOMES.get(area, {}).get("name", "Unknown Biome")

        sword_tier = int(p.get("sword_tier", 1))
        armor_tier = int(p.get("armor_tier", 1))
        s_origin = f"({str(p.get('sword_origin', 'shop')).upper()})"
        a_origin = f"({str(p.get('armor_origin', 'shop')).upper()})"

        sword_name = SWORDS.get(sword_tier, {}).get("name", f"Tier {sword_tier}").title()
        armor_name = ARMORS.get(armor_tier, {}).get("name", f"Tier {armor_tier}").title()

        level = int(p.get("level", 1))
        xp = int(p.get("xp", 0))
        max_hp = int(p.get("max_hp", 100))
        hp = int(p.get("hp", max_hp))
        wallet = int(p.get("wallet", 0))
        bank = int(p.get("bank", 0))

        embed = discord.Embed(title=f"✨ {ctx.author.display_name}'s RPG Profile", color=discord.Color.blurple())
        embed.add_field(
            name="Stats",
            value=(
                f"⭐ **Level:** {level} (`{xp}` / `{level * 250}` XP)\n"
                f"❤️ **HP:** `{hp}` / `{max_hp}`\n"
                f"🗺️ **Area:** {area} (**{biome}**) • Unlocked: **Area {unlocked_area}**"
            ),
            inline=False,
        )
        embed.add_field(
            name="Equipped Gear",
            value=(
                f"⚔️ **Weapon:** T{sword_tier} {sword_name} `{s_origin}`\n"
                f"🛡️ **Armor:** T{armor_tier} {armor_name} `{a_origin}`"
            ),
            inline=False,
        )
        embed.add_field(
            name="Wealth",
            value=f"🪙 **Wallet:** {wallet:,} • 🏛️ **Bank:** {bank:,}",
            inline=False,
        )
        view = RPGActionView(self, uid)
        await ctx.send(embed=embed, view=view)
    @commands.command(name="area", aliases=["areas", "travel"])
    async def area(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        p = get_player(uid)
        if not isinstance(p, dict) or not p:
            await ctx.send("❌ No RPG profile found yet. Try running a starter command like `v!daily` or `v!hunt` first.")
            return

        current_area = int(p.get("area", 1))
        unlocked = int(p.get("unlocked_area", current_area))

        if hasattr(self, "_sync_unlocked_area"):
            new_unlocked = int(self._sync_unlocked_area(p))
            if new_unlocked != unlocked:
                unlocked = new_unlocked
                p["unlocked_area"] = unlocked
                update_player(uid, p)

        embed = self.build_area_embed(p, unlocked)
        view = AreaTravelView(self, uid, current_area, unlocked)
        await ctx.send(embed=embed, view=view)

    @commands.command(name="adventure", aliases=["adv", "explore"])
    async def adventure(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        p = get_player(uid)
        if not isinstance(p, dict) or not p:
            await ctx.send("❌ No RPG profile found yet. Try running a starter command like `v!daily` or `v!hunt` first.")
            return

        current_area = int(p.get("area", 1))
        biome_name = AREA_BIOMES.get(current_area, {}).get("name", "Unknown Biome")
        await ctx.send(
            f"🧭 You are currently in **Area {current_area} ({biome_name})**. "
            f"Use `v!area` to open the travel menu, or use your area actions/commands to explore!"
        )

    def _run_hunt_logic(self, uid: str, display_name: str):
        p = get_player(uid)
        if not isinstance(p, dict):
            p = {}

        now = time.time()
        last_hunt = float(p.get("last_hunt", 0) or 0)
        cooldown = 30.0
        if hasattr(self, "_get_cooldown_multiplier"):
            cooldown *= float(self._get_cooldown_multiplier(p))

        elapsed = now - last_hunt
        if elapsed < cooldown:
            remaining = max(1, int(cooldown - elapsed))
            return False, f"⏳ You need to rest before hunting again! Try again in **{remaining}s**."

        max_hp = int(p.get("max_hp", 100))
        hp = int(p.get("hp", max_hp))
        if hp <= 10:
            return False, f"❤️ Your HP is too low (**{hp}/{max_hp}**)! Heal up before going on a hunt."

        area = int(p.get("area", 1))
        biome_info = AREA_BIOMES.get(area, {"name": "Whispering Woods", "drop": "soft bark"})
        biome_name = biome_info.get("name", "Unknown Biome")
        drop_item = biome_info.get("drop", "soft bark").lower()

        sword_tier = int(p.get("sword_tier", 1))
        armor_tier = int(p.get("armor_tier", 1))

        coins_earned = random.randint(25, 60) * area + (sword_tier * 10)
        xp_earned = random.randint(20, 45) * area
        raw_damage = random.randint(5, 14) + (area * 3)
        damage_taken = max(1, raw_damage - (armor_tier * 2))

        p["last_hunt"] = now
        p["hp"] = max(1, hp - damage_taken)
        p["wallet"] = int(p.get("wallet", 0)) + coins_earned
        p["xp"] = int(p.get("xp", 0)) + xp_earned

        inv = p.setdefault("inventory", {})
        drop_msg = ""
        if random.random() < 0.65:
            inv[drop_item] = inv.get(drop_item, 0) + 1
            drop_msg = f"\n📦 **Loot:** +1x **{drop_item.title()}**"

        level_msg = self._check_level_up(p) if hasattr(self, "_check_level_up") else ""
        update_player(uid, p)

        return True, (
            f"⚔️ **{display_name}** hunted in **Area {area} ({biome_name})**!\n"
            f"🪙 **Coins:** +{coins_earned:,} • ⭐ **XP:** +{xp_earned:,}\n"
            f"❤️ **HP:** {p['hp']}/{max_hp} (`-{damage_taken}` DMG)"
            f"{drop_msg}{level_msg}"
        )

    async def execute_hunt(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        _, msg = self._run_hunt_logic(uid, interaction.user.display_name)
        await interaction.response.send_message(msg)

    @commands.command(name="hunt")
    async def hunt(self, ctx: commands.Context):
        uid = str(ctx.author.id)
        _, msg = self._run_hunt_logic(uid, ctx.author.display_name)
        await ctx.send(msg)


async def setup(bot: commands.Bot):
    await bot.add_cog(RpgCog(bot))
