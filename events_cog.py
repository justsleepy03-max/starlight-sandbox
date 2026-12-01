from datetime import datetime, timezone
import random
import time
import discord
from discord.ext import commands
from database import get_player, update_player

# Seasonal Event Window (UTC) — active now through post-Christmas
EVENT_NAME = "Starlight Winter Festival"
EVENT_START_UTC = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
EVENT_END_UTC = datetime(2026, 12, 28, 23, 59, tzinfo=timezone.utc)

SLEIGH_RUN_COOLDOWN = 30 * 60   # 30 minutes
FROST_BOSS_COOLDOWN = 60 * 60   # 1 hour

CHRISTMAS_WEAPONS = {
    "candy_cane_glaive": {
        "label": "Candy Cane Glaive",
        "slot": "sword",
        "flake_bonus": 0.20,      # +20% Snowflakes
        "boss_bonus_flakes": 0,
        "cd_reduction": 0.0,
    },
    "starlight_hollyblade": {
        "label": "Starlight Hollyblade",
        "slot": "sword",
        "flake_bonus": 0.35,      # +35% Snowflakes
        "boss_bonus_flakes": 10,  # +10 flat Snowflakes on Frost Boss
        "cd_reduction": 0.0,
    },
}

CHRISTMAS_ARMOR = {
    "tinsel_mail": {
        "label": "Tinsel Mail",
        "slot": "armor",
        "coin_bonus": 0.20,       # +20% Coins
        "cd_reduction": 0.0,
    },
    "frostbound_mantle": {
        "label": "Frostbound Mantle",
        "slot": "armor",
        "coin_bonus": 0.30,       # +30% Coins
        "cd_reduction": 0.10,     # 10% shorter Frost Boss cooldown
    },
}

ALL_CHRISTMAS_GEAR = {**CHRISTMAS_WEAPONS, **CHRISTMAS_ARMOR}

SNOWFLAKE_SHOP_ITEMS = {
    "common_egg": {
        "label": "Common Egg (x1)",
        "cost": 25,
        "desc": "15m hatch egg",
        "inv_key": "common egg",
        "qty": 1,
        "max_per_player": 5,
    },
    "starlight_dust_pack": {
        "label": "Starlight Dust (x3)",
        "cost": 30,
        "desc": "Crafting material",
        "mat_key": "starlight_dust",
        "qty": 3,
        "max_per_player": 5,
    },
    "golden_egg": {
        "label": "Golden Egg (x1)",
        "cost": 65,
        "desc": "2h hatch egg",
        "inv_key": "golden egg",
        "qty": 1,
        "max_per_player": 3,
    },
    "astral_shard_pack": {
        "label": "Astral Shard (x2)",
        "cost": 80,
        "desc": "Rare crafting material",
        "mat_key": "astral_shard",
        "qty": 2,
        "max_per_player": 3,
    },
    "candy_cane_glaive": {
        "label": "Candy Cane Glaive",
        "cost": 110,
        "desc": "Weapon • +20% Snowflakes",
        "gear_key": "candy_cane_glaive",
        "qty": 1,
        "max_per_player": 1,
    },
    "tinsel_mail": {
        "label": "Tinsel Mail",
        "cost": 110,
        "desc": "Armour • +20% Event Coins",
        "gear_key": "tinsel_mail",
        "qty": 1,
        "max_per_player": 1,
    },
    "celestial_egg": {
        "label": "Celestial Egg (x1)",
        "cost": 140,
        "desc": "6h hatch egg",
        "inv_key": "celestial egg",
        "qty": 1,
        "max_per_player": 2,
    },
    "starlight_hollyblade": {
        "label": "Starlight Hollyblade",
        "cost": 180,
        "desc": "Weapon • +35% Flakes & Boss bonus",
        "gear_key": "starlight_hollyblade",
        "qty": 1,
        "max_per_player": 1,
    },
    "frostbound_mantle": {
        "label": "Frostbound Mantle",
        "cost": 180,
        "desc": "Armour • +30% Coins & -10% Boss CD",
        "gear_key": "frostbound_mantle",
        "qty": 1,
        "max_per_player": 1,
    },
}


def is_event_active(now: datetime | None = None) -> bool:
    current = now or datetime.now(timezone.utc)
    return EVENT_START_UTC <= current <= EVENT_END_UTC


def _format_cooldown(remaining_seconds: int) -> str:
    rem = max(1, int(remaining_seconds))
    mins, secs = divmod(rem, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins}m {secs}s"
    return f"{mins}m {secs}s"


def _ensure_player(uid: str) -> dict | None:
    player = get_player(uid)
    return player if isinstance(player, dict) and player else None


def _get_event_state(player: dict) -> dict:
    ce = player.setdefault("christmas_event", {})
    if not isinstance(ce, dict):
        ce = {}
        player["christmas_event"] = ce
    ce.setdefault("snowflakes", 0)
    if not isinstance(ce.get("advent_claimed"), list):
        ce["advent_claimed"] = []
    ce.setdefault("daily_hunt_ts", 0)
    ce.setdefault("boss_kills", 0)
    if not isinstance(ce.get("purchased_items"), dict):
        ce["purchased_items"] = {}
    return ce


def _owned_christmas_gear(player: dict) -> list[str]:
    inv = player.get("inventory", {}) if isinstance(player.get("inventory"), dict) else {}
    ce = _get_event_state(player)
    purchased = ce.get("purchased_items", {})
    owned = []
    for key in ALL_CHRISTMAS_GEAR:
        if inv.get(key, 0) > 0 or purchased.get(key, 0) > 0:
            owned.append(key)
    return owned


def _active_christmas_bonuses(player: dict) -> dict:
    equipment = player.get("equipment", {}) if isinstance(player.get("equipment"), dict) else {}
    owned = set(_owned_christmas_gear(player))

    equipped_sword = equipment.get("sword")
    equipped_armor = equipment.get("armor")

    flake_bonus = 0.0
    boss_bonus_flakes = 0
    coin_bonus = 0.0
    cd_reduction = 0.0

    weapon_info = CHRISTMAS_WEAPONS.get(equipped_sword)
    if weapon_info and equipped_sword in owned:
        flake_bonus += float(weapon_info.get("flake_bonus", 0.0))
        boss_bonus_flakes += int(weapon_info.get("boss_bonus_flakes", 0))

    armor_info = CHRISTMAS_ARMOR.get(equipped_armor)
    if armor_info and equipped_armor in owned:
        coin_bonus += float(armor_info.get("coin_bonus", 0.0))
        cd_reduction += float(armor_info.get("cd_reduction", 0.0))

    return {
        "flake_bonus": flake_bonus,
        "boss_bonus_flakes": boss_bonus_flakes,
        "coin_bonus": coin_bonus,
        "cd_reduction": min(0.50, max(0.0, cd_reduction)),
        "equipped_sword_label": weapon_info["label"] if weapon_info and equipped_sword in owned else "None",
        "equipped_armor_label": armor_info["label"] if armor_info and equipped_armor in owned else "None",
    }


def _advent_reward_for_day(day: int) -> dict:
    is_milestone = day in {5, 10, 15, 20, 25}
    if day == 25:
        return {"snowflakes": 100, "coins": 2500, "egg_key": "celestial egg", "egg_label": "Celestial Egg"}
    if is_milestone:
        return {"snowflakes": 45 + day, "coins": 800, "egg_key": "golden egg", "egg_label": "Golden Egg"}
    return {"snowflakes": 20 + day * 2, "coins": 250 + day * 25, "egg_key": None, "egg_label": None}


def build_event_hub_embed(user: discord.abc.User, player: dict | None) -> discord.Embed:
    safe_player = player if isinstance(player, dict) else {}
    ce = _get_event_state(safe_player)
    now_dt = datetime.now(timezone.utc)
    active = is_event_active(now_dt)
    bonuses = _active_christmas_bonuses(safe_player)

    status_text = (
        f"🟢 Active until **{EVENT_END_UTC.strftime('%b %d, %Y')}**"
        if active
        else "🔴 Currently offline / out of season"
    )
    advent_count = len(set(ce.get("advent_claimed", [])))

    flake_pct = int(round(bonuses["flake_bonus"] * 100))
    coin_pct = int(round(bonuses["coin_bonus"] * 100))
    cd_pct = int(round(bonuses["cd_reduction"] * 100))

    bonus_lines = []
    if flake_pct > 0:
        bonus_lines.append(f"+{flake_pct}% Snowflakes")
    if bonuses["boss_bonus_flakes"] > 0:
        bonus_lines.append(f"+{bonuses['boss_bonus_flakes']} Boss Snowflakes")
    if coin_pct > 0:
        bonus_lines.append(f"+{coin_pct}% Event Coins")
    if cd_pct > 0:
        bonus_lines.append(f"-{cd_pct}% Boss Cooldown")
    bonus_summary = ", ".join(bonus_lines) if bonus_lines else "None equipped"

    embed = discord.Embed(
        title=f"🎄 {EVENT_NAME} Hub",
        description=(
            f"Welcome, **{user.display_name}**! Earn **❄️ Snowflakes** from holiday activities "
            f"and spend them in the **Snowflake Shop**.\n**Status:** {status_text}"
        ),
        color=discord.Color.teal() if active else discord.Color.dark_grey(),
    )
    embed.add_field(
        name="❄️ Your Holiday Stats",
        value=(
            f"**Snowflakes:** `{ce['snowflakes']:,}`\n"
            f"**Advent Days Claimed:** `{advent_count}/25`\n"
            f"**Frost Bosses Defeated:** `{ce['boss_kills']}`"
        ),
        inline=False,
    )
    embed.add_field(
        name="🛡️ Festive Loadout & Bonuses",
        value=(
            f"**Weapon:** {bonuses['equipped_sword_label']}\n"
            f"**Armour:** {bonuses['equipped_armor_label']}\n"
            f"**Active Buffs:** {bonus_summary}"
        ),
        inline=False,
    )
    embed.add_field(
        name="✨ Ways to Earn",
        value=(
            "• **Advent Claim:** 1 reward per UTC day (Dec 1–25)\n"
            "• **Sleigh Run:** 30m cooldown for Snowflakes, coins & materials\n"
            "• **Frost Boss:** 1h cooldown for bonus Snowflakes & coins\n"
            "• **Equip Gear:** Toggle owned Christmas weapons & armour"
        ),
        inline=False,
    )
    return embed


class ChristmasGearEquipView(discord.ui.View):
    def __init__(self, uid: str, player: dict):
        super().__init__(timeout=120)
        self.uid = uid
        owned = _owned_christmas_gear(player)
        options = []
        for key in owned:
            info = ALL_CHRISTMAS_GEAR[key]
            slot_label = "Weapon" if info["slot"] == "sword" else "Armour"
            options.append(
                discord.SelectOption(
                    label=f"Equip {info['label']}",
                    value=key,
                    description=f"{slot_label} slot",
                    emoji="🎄",
                )
            )
        options.append(
            discord.SelectOption(
                label="Unequip Festive Gear",
                value="unequip_all",
                description="Clear festive weapon & armour slots",
                emoji="✖️",
            )
        )

        select = discord.ui.Select(
            placeholder="Select a Christmas weapon or armour piece to equip...",
            min_values=1,
            max_values=1,
            options=options,
        )
        select.callback = self.on_select
        self.add_item(select)

    async def on_select(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.uid:
            await interaction.response.send_message("❌ This gear selector isn't for you.", ephemeral=True)
            return

        choice = interaction.data["values"][0]
        player = _ensure_player(self.uid)
        if not player:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        equipment = player.setdefault("equipment", {"sword": None, "armor": None, "horse": None, "pet": None})

        if choice == "unequip_all":
            if equipment.get("sword") in ALL_CHRISTMAS_GEAR:
                equipment["sword"] = None
            if equipment.get("armor") in ALL_CHRISTMAS_GEAR:
                equipment["armor"] = None
            update_player(self.uid, player)
            await interaction.response.send_message("✖️ Unequipped active festive gear.", ephemeral=True)
            return

        gear_info = ALL_CHRISTMAS_GEAR.get(choice)
        if not gear_info:
            await interaction.response.send_message("❌ Gear item not found.", ephemeral=True)
            return

        slot = gear_info["slot"]
        equipment[slot] = choice
        update_player(self.uid, player)
        await interaction.response.send_message(
            f"🎄 Equipped **{gear_info['label']}** into your **{slot}** slot!",
            ephemeral=True,
        )


class SnowflakeShopSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(
                label=item["label"],
                value=key,
                description=f"{item['cost']} Snowflakes • {item['desc']}",
                emoji="❄️",
            )
            for key, item in SNOWFLAKE_SHOP_ITEMS.items()
        ]
        super().__init__(
            placeholder="🛒 Spend Snowflakes on holiday items & gear...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="starlight:event_shop_select",
        )

    async def callback(self, interaction: discord.Interaction):
        if not is_event_active():
            await interaction.response.send_message(
                "❄️ The holiday event is not currently active!",
                ephemeral=True,
            )
            return

        choice_key = self.values[0]
        item = SNOWFLAKE_SHOP_ITEMS.get(choice_key)
        if not item:
            await interaction.response.send_message("❌ Item unavailable.", ephemeral=True)
            return

        uid = str(interaction.user.id)
        player = _ensure_player(uid)
        if not player:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        ce = _get_event_state(player)
        purchased = ce["purchased_items"]
        bought_count = int(purchased.get(choice_key, 0))
        limit = int(item.get("max_per_player", 99))

        if bought_count >= limit:
            await interaction.response.send_message(
                f"❌ You've already reached the event limit (**{bought_count}/{limit}**) for **{item['label']}**!",
                ephemeral=True,
            )
            return

        cost = int(item["cost"])
        if ce["snowflakes"] < cost:
            await interaction.response.send_message(
                f"❌ You need **{cost} ❄️ Snowflakes** for **{item['label']}**, but you only have **{ce['snowflakes']}**.",
                ephemeral=True,
            )
            return

        ce["snowflakes"] -= cost
        purchased[choice_key] = bought_count + 1

        if "inv_key" in item:
            inv = player.setdefault("inventory", {})
            inv[item["inv_key"]] = inv.get(item["inv_key"], 0) + item["qty"]
        elif "mat_key" in item:
            mats = player.setdefault("materials", {})
            mats[item["mat_key"]] = mats.get(item["mat_key"], 0) + item["qty"]
        elif "gear_key" in item:
            gear_key = item["gear_key"]
            inv = player.setdefault("inventory", {})
            inv[gear_key] = inv.get(gear_key, 0) + item["qty"]
            gear_meta = ALL_CHRISTMAS_GEAR.get(gear_key)
            if gear_meta:
                equipment = player.setdefault("equipment", {"sword": None, "armor": None, "horse": None, "pet": None})
                equipment[gear_meta["slot"]] = gear_key

        update_player(uid, player)

        extra_note = " (Auto-equipped!)" if "gear_key" in item else ""
        await interaction.response.send_message(
            f"🎁 Redeemed **{item['label']}** for **{cost} ❄️ Snowflakes**!{extra_note} "
            f"({bought_count + 1}/{limit} claimed • Remaining: **{ce['snowflakes']} ❄️**)",
            ephemeral=True,
        )


class EventHubView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(SnowflakeShopSelect())

    @discord.ui.button(
        label="Advent Claim",
        style=discord.ButtonStyle.success,
        emoji="📅",
        custom_id="starlight:event_advent_btn",
        row=1,
    )
    async def advent_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        now_dt = datetime.now(timezone.utc)
        if not is_event_active(now_dt):
            await interaction.response.send_message("❄️ The holiday event is not active right now.", ephemeral=True)
            return

        if now_dt.month != 12 or now_dt.day > 25:
            await interaction.response.send_message(
                "📅 Advent rewards are available from **December 1 to December 25 (UTC)**!",
                ephemeral=True,
            )
            return

        day = now_dt.day
        uid = str(interaction.user.id)
        player = _ensure_player(uid)
        if not player:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        ce = _get_event_state(player)
        claimed = ce["advent_claimed"]

        if day in claimed:
            await interaction.response.send_message(
                f"✅ You already claimed **Day {day}**'s Advent reward! Come back tomorrow for **Day {min(25, day + 1)}**.",
                ephemeral=True,
            )
            return

        reward = _advent_reward_for_day(day)
        claimed.append(day)
        claimed.sort()
        ce["snowflakes"] += reward["snowflakes"]
        player["wallet"] = player.get("wallet", 0) + reward["coins"]

        egg_line = ""
        if reward["egg_key"]:
            inv = player.setdefault("inventory", {})
            inv[reward["egg_key"]] = inv.get(reward["egg_key"], 0) + 1
            egg_line = f"\n• **1x {reward['egg_label']}**"

        update_player(uid, player)

        await interaction.response.send_message(
            f"🎄 **Day {day} Advent Claimed!**\n"
            f"• **+{reward['snowflakes']} ❄️ Snowflakes**\n"
            f"• **+{reward['coins']:,} Coins**{egg_line}",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Sleigh Run",
        style=discord.ButtonStyle.primary,
        emoji="🛷",
        custom_id="starlight:event_sleigh_btn",
        row=1,
    )
    async def sleigh_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_event_active():
            await interaction.response.send_message("❄️ The holiday event is not active right now.", ephemeral=True)
            return

        uid = str(interaction.user.id)
        player = _ensure_player(uid)
        if not player:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        ce = _get_event_state(player)
        now_ts = int(time.time())
        last_ts = int(ce.get("daily_hunt_ts", 0) or 0)
        elapsed = now_ts - last_ts

        if elapsed < SLEIGH_RUN_COOLDOWN:
            await interaction.response.send_message(
                f"⏳ Your sleigh is resting! Next run ready in **{_format_cooldown(SLEIGH_RUN_COOLDOWN - elapsed)}**.",
                ephemeral=True,
            )
            return

        bonuses = _active_christmas_bonuses(player)
        ce["daily_hunt_ts"] = now_ts
        base_flakes = random.randint(15, 30)
        base_coins = random.randint(250, 650)

        flakes_earned = int(round(base_flakes * (1.0 + bonuses["flake_bonus"])))
        coins_earned = int(round(base_coins * (1.0 + bonuses["coin_bonus"])))

        ce["snowflakes"] += flakes_earned
        player["wallet"] = player.get("wallet", 0) + coins_earned

        mat_drop = random.choice([None, "starlight_dust", "beast_fang", "astral_shard"])
        mat_line = ""
        if mat_drop:
            mats = player.setdefault("materials", {})
            mats[mat_drop] = mats.get(mat_drop, 0) + 1
            mat_line = f"\n• **1x `{mat_drop}`**"

        update_player(uid, player)

        await interaction.response.send_message(
            f"🛷 **Sleigh Run Complete!**\n"
            f"• **+{flakes_earned} ❄️ Snowflakes**\n"
            f"• **+{coins_earned:,} Coins**{mat_line}",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Frost Boss",
        style=discord.ButtonStyle.danger,
        emoji="☃️",
        custom_id="starlight:event_boss_btn",
        row=1,
    )
    async def boss_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_event_active():
            await interaction.response.send_message("❄️ The holiday event is not active right now.", ephemeral=True)
            return

        uid = str(interaction.user.id)
        player = _ensure_player(uid)
        if not player:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        bonuses = _active_christmas_bonuses(player)
        effective_cd = max(60, int(FROST_BOSS_COOLDOWN * (1.0 - bonuses["cd_reduction"])))

        cooldowns = player.setdefault("cooldowns", {})
        now_ts = int(time.time())
        last_boss = int(cooldowns.get("frost_boss", 0) or 0)
        elapsed = now_ts - last_boss

        if elapsed < effective_cd:
            await interaction.response.send_message(
                f"☃️ **Starlight Frost Golem** is reforming! Challenge again in **{_format_cooldown(effective_cd - elapsed)}**.",
                ephemeral=True,
            )
            return

        cooldowns["frost_boss"] = now_ts
        ce = _get_event_state(player)
        ce["boss_kills"] = int(ce.get("boss_kills", 0) or 0) + 1

        base_flakes = random.randint(25, 45)
        base_coins = random.randint(500, 1100)

        flakes_earned = int(round(base_flakes * (1.0 + bonuses["flake_bonus"]))) + bonuses["boss_bonus_flakes"]
        coins_earned = int(round(base_coins * (1.0 + bonuses["coin_bonus"])))

        ce["snowflakes"] += flakes_earned
        player["wallet"] = player.get("wallet", 0) + coins_earned

        update_player(uid, player)

        await interaction.response.send_message(
            f"⚔️ You defeated the **Starlight Frost Golem** (Kill #{ce['boss_kills']})!\n"
            f"• **+{flakes_earned} ❄️ Snowflakes**\n"
            f"• **+{coins_earned:,} Coins**",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Equip Gear",
        style=discord.ButtonStyle.secondary,
        emoji="🛡️",
        custom_id="starlight:event_equip_btn",
        row=2,
    )
    async def equip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_event_active():
            await interaction.response.send_message("❄️ The holiday event is not active right now.", ephemeral=True)
            return

        uid = str(interaction.user.id)
        player = _ensure_player(uid)
        if not player:
            await interaction.response.send_message("❌ No RPG profile found yet.", ephemeral=True)
            return

        owned = _owned_christmas_gear(player)
        if not owned:
            await interaction.response.send_message(
                "❌ You don't own any Christmas weapons or armour yet! Buy some in the **Snowflake Shop** dropdown above.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "🛡️ Choose your festive equipment:",
            view=ChristmasGearEquipView(uid, player),
            ephemeral=True,
        )


class ShopEventLaunchButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Christmas Event",
            style=discord.ButtonStyle.secondary,
            emoji="🎄",
            custom_id="starlight:open_event_hub",
        )

    async def callback(self, interaction: discord.Interaction):
        if not is_event_active():
            await interaction.response.send_message(
                "❄️ No seasonal event is active right now.",
                ephemeral=True,
            )
            return

        uid = str(interaction.user.id)
        player = _ensure_player(uid)
        embed = build_event_hub_embed(interaction.user, player)
        await interaction.response.send_message(embed=embed, view=EventHubView(), ephemeral=True)


def attach_event_button(view: discord.ui.View) -> discord.ui.View:
    """Adds the Christmas Event button to an existing discord.ui.View (such as /shop)."""
    if is_event_active():
        view.add_item(ShopEventLaunchButton())
    return view


class EventsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(EventHubView())


async def setup(bot: commands.Bot):
    await bot.add_cog(EventsCog(bot))
