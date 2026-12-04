import random
import discord
from discord import app_commands
from discord.ext import commands
from database import get_player, update_player
from pets_cog import (
    DEFAULT_MOVE_POOL,
    MAX_EQUIPPED_MOVES,
    MOVE_UNLOCK_INTERVAL,
    PET_DATABASE,
    _apply_pet_xp,
    _normalize_user_data,
    load_pets_data,
    part1_unlocked,
    save_pets_data,
)


def _move_pool(pet_name: str) -> list[str]:
    return list(PET_DATABASE.get(pet_name, {}).get("moves") or DEFAULT_MOVE_POOL)


def _battle_moves(pet: dict) -> list[str]:
    equipped = list(pet.get("equipped_moves") or [])[:MAX_EQUIPPED_MOVES]
    if equipped:
        return equipped
    unlocked = list(pet.get("unlocked_moves") or [])[:MAX_EQUIPPED_MOVES]
    return unlocked or ["Quick Strike"]


def _save_pet(user_id: str, updated_pet: dict):
    data = load_pets_data()
    user_data = _normalize_user_data(data, user_id)
    pid = updated_pet.get("pet_id")
    for idx, entry in enumerate(user_data.get("inventory", [])):
        if entry.get("pet_id") == pid:
            user_data["inventory"][idx] = updated_pet
            break
    active = user_data.get("active_pet")
    if isinstance(active, dict) and active.get("pet_id") == pid:
        user_data["active_pet"] = updated_pet
    save_pets_data(data)


def _moves_embed(pet: dict) -> discord.Embed:
    pool = _move_pool(pet["name"])
    unlocked = list(pet.get("unlocked_moves") or [])
    equipped = list(pet.get("equipped_moves") or [])

    embed = discord.Embed(
        title=f"✨ {pet['name']} — Moves (Lv.{pet['level']})",
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name=f"Equipped ({len(equipped)}/{MAX_EQUIPPED_MOVES})",
        value=", ".join(equipped) if equipped else "None (uses `Quick Strike` in PvP)",
        inline=False,
    )
    embed.add_field(
        name=f"Unlocked ({len(unlocked)})",
        value=", ".join(unlocked) if unlocked else f"Unlocks every {MOVE_UNLOCK_INTERVAL} levels",
        inline=False,
    )
    upcoming = [
        f"• `{m}` — *Lv.{i * MOVE_UNLOCK_INTERVAL}*"
        for i, m in enumerate(pool, start=1)
        if m not in unlocked
    ]
    if upcoming:
        embed.add_field(name="🔒 Upcoming Moves", value="\n".join(upcoming), inline=False)
    return embed


class MoveSelectView(discord.ui.View):
    def __init__(self, user_id: str, pet_id: str, unlocked: list[str], equipped: list[str]):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pet_id = pet_id

        options = [
            discord.SelectOption(
                label=move[:100],
                value=move[:100],
                description="Equipped" if move in equipped else "Select to equip",
                default=move in equipped,
            )
            for move in unlocked[:25]
        ]
        self.select = discord.ui.Select(
            placeholder=f"Pick up to {MAX_EQUIPPED_MOVES} unlocked moves...",
            min_values=0,
            max_values=min(MAX_EQUIPPED_MOVES, len(options)),
            options=options,
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_select(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.user_id:
            return await interaction.response.send_message("❌ Not your move selector.", ephemeral=True)

        data = load_pets_data()
        user_data = _normalize_user_data(data, self.user_id)
        pet = next((p for p in user_data.get("inventory", []) if p.get("pet_id") == self.pet_id), None)
        if not pet:
            return await interaction.response.send_message("❌ Pet not found.", ephemeral=True)

        chosen = [m for m in self.select.values if m in pet.get("unlocked_moves", [])][:MAX_EQUIPPED_MOVES]
        pet["equipped_moves"] = chosen
        active = user_data.get("active_pet")
        if isinstance(active, dict) and active.get("pet_id") == pet.get("pet_id"):
            user_data["active_pet"] = pet
        save_pets_data(data)

        await interaction.response.edit_message(
            embed=_moves_embed(pet),
            view=MoveSelectView(self.user_id, self.pet_id, pet.get("unlocked_moves", []), chosen),
        )


class PetMovesActionView(discord.ui.View):
    def __init__(self, user_id: str, pet: dict):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pet_id = pet["pet_id"]

    @discord.ui.button(label="🔄 Swap / Equip Moves", style=discord.ButtonStyle.primary)
    async def swap_moves(self, interaction: discord.Interaction, button: discord.ui.Button):
        if str(interaction.user.id) != self.user_id:
            return await interaction.response.send_message("❌ Not your pet.", ephemeral=True)

        data = load_pets_data()
        user_data = _normalize_user_data(data, self.user_id)
        pet = next((p for p in user_data.get("inventory", []) if p.get("pet_id") == self.pet_id), None)
        if not pet or not pet.get("unlocked_moves"):
            return await interaction.response.send_message("❌ No unlocked moves available for this pet yet.", ephemeral=True)

        view = MoveSelectView(self.user_id, pet["pet_id"], pet["unlocked_moves"], pet.get("equipped_moves", []))
        await interaction.response.send_message("Choose moves to equip:", view=view, ephemeral=True)


class PvPBattleView(discord.ui.View):
    def __init__(
        self,
        p1_user: discord.abc.User,
        p1_pet: dict,
        p2_user: discord.abc.User | None = None,
        p2_pet: dict | None = None,
    ):
        super().__init__(timeout=180)
        self.p1_user = p1_user
        self.p1_id = str(p1_user.id)
        self.p1_pet = p1_pet
        self.p2_user = p2_user

        lvl1 = max(1, int(p1_pet.get("level", 1)))
        self.p1_max_hp = 85 + lvl1 * 14
        self.p1_hp = self.p1_max_hp
        self.p1_guard = False
        self.p1_moves = _battle_moves(p1_pet)

        if p2_user is not None and p2_pet is not None:
            self.is_dummy = False
            self.p2_id: str | None = str(p2_user.id)
            self.p2_pet = p2_pet
            lvl2 = max(1, int(p2_pet.get("level", 1)))
            self.p2_max_hp = 85 + lvl2 * 14
            self.p2_moves = _battle_moves(p2_pet)
        else:
            self.is_dummy = True
            self.p2_id = None
            lvl2 = lvl1
            self.p2_pet = {"name": "Training Dummy", "level": lvl2}
            self.p2_max_hp = 70 + lvl2 * 12
            self.p2_moves = ["Dummy Slam", "Target Bash"]

        self.p2_hp = self.p2_max_hp
        self.p2_guard = False
        self.turn_id = self.p1_id
        self.finished = False
        self.log = [f"⚔️ **{self.p1_pet['name']}** vs **{self.p2_pet['name']}**!"]
        self._build_buttons()

    def _build_buttons(self):
        self.clear_items()
        moves = self.p1_moves if self.is_dummy or self.turn_id == self.p1_id else self.p2_moves
        for i, move in enumerate(moves[:4]):
            btn = discord.ui.Button(label=f"⚔️ {move}"[:80], style=discord.ButtonStyle.primary, row=0 if i < 2 else 1)
            btn.callback = self._make_move(move)
            self.add_item(btn)

        guard_btn = discord.ui.Button(label="🛡️ Guard", style=discord.ButtonStyle.secondary, row=2)
        guard_btn.callback = self._guard
        self.add_item(guard_btn)

        forfeit_btn = discord.ui.Button(label="🏳️ Forfeit", style=discord.ButtonStyle.danger, row=2)
        forfeit_btn.callback = self._forfeit
        self.add_item(forfeit_btn)

    def _make_move(self, move_name: str):
        async def cb(interaction: discord.Interaction):
            await self._attack(interaction, move_name)
        return cb

    def _lock_buttons(self):
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    async def _check_turn(self, interaction: discord.Interaction) -> bool:
        if self.finished:
            await interaction.response.send_message("Battle is already over.", ephemeral=True)
            return False
        uid = str(interaction.user.id)
        if self.is_dummy:
            if uid != self.p1_id:
                await interaction.response.send_message("❌ Only the challenger can play this match.", ephemeral=True)
                return False
            return True
        if uid not in {self.p1_id, self.p2_id}:
            await interaction.response.send_message("❌ You aren't in this battle.", ephemeral=True)
            return False
        if uid != self.turn_id:
            await interaction.response.send_message("⏳ Not your turn yet!", ephemeral=True)
            return False
        return True

    def _dmg(self, level: int, guarding: bool, mult: float = 1.0) -> tuple[int, bool]:
        val = (random.randint(12, 20) + max(1, int(level)) * 3) * mult
        crit = random.random() < 0.15
        if crit:
            val *= 1.35
        if guarding:
            val *= 0.5
        return max(3, int(val)), crit

    async def _guard(self, interaction: discord.Interaction):
        if not await self._check_turn(interaction):
            return
        if str(interaction.user.id) == self.p1_id:
            self.p1_guard = True
            self.log.append(f"🛡️ **{self.p1_pet['name']}** guards!")
            self.turn_id = self.p2_id or "DUMMY"
        else:
            self.p2_guard = True
            self.log.append(f"🛡️ **{self.p2_pet['name']}** guards!")
            self.turn_id = self.p1_id
        await self._step_turn(interaction)

    async def _forfeit(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        if uid not in {self.p1_id, self.p2_id}:
            return await interaction.response.send_message("❌ You aren't in this battle.", ephemeral=True)
        self.finished = True
        self._lock_buttons()
        if uid == self.p1_id:
            self.log.append(f"🏳️ **{self.p1_pet['name']}** forfeited! **{self.p2_pet['name']}** wins.")
            await interaction.response.edit_message(embed=self._embed(), view=self)
        else:
            self.log.append(f"🏳️ **{self.p2_pet['name']}** forfeited! **{self.p1_pet['name']}** wins.")
            await self._finish(interaction, p1_won=True)
        self.stop()

    async def _attack(self, interaction: discord.Interaction, move_name: str):
        if not await self._check_turn(interaction):
            return
        uid = str(interaction.user.id)
        if uid == self.p1_id:
            dmg, crit = self._dmg(self.p1_pet.get("level", 1), self.p2_guard)
            self.p2_guard = False
            self.p2_hp = max(0, self.p2_hp - dmg)
            self.log.append(f"💥 **{self.p1_pet['name']}** used **{move_name}** for **{dmg}**{' *(CRIT!)*' if crit else ''}!")
            if self.p2_hp <= 0:
                await self._finish(interaction, p1_won=True)
                self.stop()
                return
            self.turn_id = self.p2_id or "DUMMY"
        else:
            dmg, crit = self._dmg(self.p2_pet.get("level", 1), self.p1_guard)
            self.p1_guard = False
            self.p1_hp = max(0, self.p1_hp - dmg)
            self.log.append(f"💥 **{self.p2_pet['name']}** used **{move_name}** for **{dmg}**{' *(CRIT!)*' if crit else ''}!")
            if self.p1_hp <= 0:
                await self._finish(interaction, p1_won=False)
                self.stop()
                return
            self.turn_id = self.p1_id
        await self._step_turn(interaction)

    async def _step_turn(self, interaction: discord.Interaction):
        if self.is_dummy and not self.finished and self.turn_id == "DUMMY":
            move = random.choice(self.p2_moves)
            dmg, crit = self._dmg(self.p2_pet.get("level", 1), self.p1_guard, mult=0.72)
            self.p1_guard = False
            self.p1_hp = max(0, self.p1_hp - dmg)
            self.log.append(f"🤖 **{self.p2_pet['name']}** used **{move}** for **{dmg}**{' *(CRIT!)*' if crit else ''}!")
            self.turn_id = self.p1_id
            if self.p1_hp <= 0:
                await self._finish(interaction, p1_won=False)
                self.stop()
                return

        self._build_buttons()
        await interaction.response.edit_message(embed=self._embed(), view=self)

    async def _finish(self, interaction: discord.Interaction, p1_won: bool):
        self.finished = True
        self._lock_buttons()
        xp = 20 if self.is_dummy else 35
        coins = 50 if self.is_dummy else 120

        if p1_won:
            win_user, win_pet, win_uid = self.p1_user, self.p1_pet, self.p1_id
        else:
            win_user, win_pet, win_uid = self.p2_user, self.p2_pet, self.p2_id

        lvl_res = {"leveled_up": False, "new_level": win_pet.get("level", 1), "newly_unlocked": []}
        if win_uid and not self.is_dummy:
            lvl_res = _apply_pet_xp(win_pet, xp)
            _save_pet(win_uid, win_pet)
        elif p1_won:
            lvl_res = _apply_pet_xp(self.p1_pet, xp)
            _save_pet(self.p1_id, self.p1_pet)

        if win_user and not getattr(win_user, "bot", False):
            player = get_player(str(win_user.id))
            player["wallet"] = player.get("wallet", 0) + coins
            update_player(str(win_user.id), player)

        extra = f" 🎉 Lv.{lvl_res['new_level']}!" if lvl_res.get("leveled_up") else ""
        self.log.append(f"🏆 **{win_pet['name']}** wins! (+{xp} XP, +🪙 {coins}){extra}")
        await interaction.response.edit_message(embed=self._embed(), view=self)

    def _embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="⚔️ Starlight Pet PvP",
            description="\n".join(self.log[-7:]),
            color=discord.Color.green() if self.finished else discord.Color.gold(),
        )
        embed.add_field(
            name=f"{self.p1_pet['name']} (Lv.{self.p1_pet['level']})",
            value=f"❤️ `{self.p1_hp}/{self.p1_max_hp}`{' 🛡️' if self.p1_guard else ''}",
            inline=True,
        )
        embed.add_field(
            name=f"{self.p2_pet['name']} (Lv.{self.p2_pet['level']})",
            value=f"❤️ `{self.p2_hp}/{self.p2_max_hp}`{' 🛡️' if self.p2_guard else ''}",
            inline=True,
        )
        return embed


class PvPInviteView(discord.ui.View):
    def __init__(self, p1_user: discord.abc.User, p1_pet: dict, p2_user: discord.Member, p2_pet: dict):
        super().__init__(timeout=60)
        self.p1_user, self.p1_pet = p1_user, p1_pet
        self.p2_user, self.p2_pet = p2_user, p2_pet

    @discord.ui.button(label="⚔️ Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.p2_user.id:
            return await interaction.response.send_message("❌ Only the challenged player can accept.", ephemeral=True)
        battle = PvPBattleView(self.p1_user, self.p1_pet, self.p2_user, self.p2_pet)
        await interaction.response.edit_message(embed=battle._embed(), view=battle)
        self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.p2_user.id:
            return await interaction.response.send_message("❌ Only the challenged player can decline.", ephemeral=True)
        await interaction.response.edit_message(content=f"❌ {self.p2_user.mention} declined the battle.", embed=None, view=None)
        self.stop()


class PetPvPCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="pet-moves", description="View or swap equipped moves for your active pet.")
    async def pet_moves(self, interaction: discord.Interaction):
        if not part1_unlocked():
            return await interaction.response.send_message("🔒 Pet moves aren't unlocked yet.", ephemeral=True)
        data = load_pets_data()
        user_data = _normalize_user_data(data, str(interaction.user.id))
        save_pets_data(data)
        pet = user_data.get("active_pet")
        if not pet:
            return await interaction.response.send_message("❌ Equip a pet first with `/equip`.", ephemeral=True)
        await interaction.response.send_message(embed=_moves_embed(pet), view=PetMovesActionView(str(interaction.user.id), pet), ephemeral=True)

    @app_commands.command(name="pet-pvp", description="Battle a Training Dummy or challenge another player.")
    @app_commands.describe(opponent="Optional player to challenge (leave blank for Training Dummy)")
    async def pet_pvp(self, interaction: discord.Interaction, opponent: discord.Member | None = None):
        if not part1_unlocked():
            return await interaction.response.send_message("🔒 Pet PvP isn't unlocked yet.", ephemeral=True)

        data = load_pets_data()
        p1_data = _normalize_user_data(data, str(interaction.user.id))
        p1_pet = p1_data.get("active_pet")
        if not p1_pet:
            return await interaction.response.send_message("❌ Equip a pet first with `/equip`.", ephemeral=True)

        if opponent is None or opponent.id == interaction.user.id or opponent.bot:
            save_pets_data(data)
            battle = PvPBattleView(interaction.user, p1_pet)
            return await interaction.response.send_message(embed=battle._embed(), view=battle)

        p2_data = _normalize_user_data(data, str(opponent.id))
        p2_pet = p2_data.get("active_pet")
        save_pets_data(data)
        if not p2_pet:
            return await interaction.response.send_message(f"❌ **{opponent.display_name}** has no active pet equipped.", ephemeral=True)

        embed = discord.Embed(
            title="⚔️ Pet PvP Challenge",
            description=f"{opponent.mention}, **{interaction.user.display_name}** challenges you!\n**{p1_pet['name']}** vs **{p2_pet['name']}**",
            color=discord.Color.orange(),
        )
        await interaction.response.send_message(content=opponent.mention, embed=embed, view=PvPInviteView(interaction.user, p1_pet, opponent, p2_pet))


async def setup(bot: commands.Bot):
    await bot.add_cog(PetPvPCog(bot))
