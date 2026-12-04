import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import zipfile

import discord
from discord import app_commands
from discord.ext import commands
from database import wipe_all_players, wipe_single_player

# Optional: add extra Discord user IDs as strings here if needed (e.g., {"123456789012345678"})
EXTRA_OWNER_IDS: set[str] = set()

DATA_DIR = Path("data")
MAINTENANCE_FILE = DATA_DIR / "maintenance.json"
BACKUP_DIR = DATA_DIR / "backups"
TEST_GUILD_ID = 1570758404476244120


async def _is_bot_admin_user(bot: commands.Bot, user: discord.abc.User) -> bool:
    if str(user.id) in EXTRA_OWNER_IDS:
        return True
    if hasattr(bot, "is_owner"):
        try:
            return await bot.is_owner(user)
        except Exception:
            return False
    return False


async def _is_bot_admin(interaction: discord.Interaction) -> bool:
    if not isinstance(interaction.client, commands.Bot):
        return False
    return await _is_bot_admin_user(interaction.client, interaction.user)


def _is_prefix_admin():
    async def predicate(ctx: commands.Context) -> bool:
        return await _is_bot_admin_user(ctx.bot, ctx.author)
    return commands.check(predicate)


class WipeConfirmView(discord.ui.View):
    def __init__(self, invoker_id: str, target_user: Optional[discord.User] = None):
        super().__init__(timeout=30)
        self.invoker_id = invoker_id
        self.target_user = target_user
        self.resolved = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.invoker_id:
            await interaction.response.send_message(
                "❌ Only the admin who ran `/wipe` can confirm or cancel this action.",
                ephemeral=True
            )
            return False
        if not await _is_bot_admin(interaction):
            await interaction.response.send_message(
                "❌ You do not have permission to execute this wipe.",
                ephemeral=True
            )
            return False
        return True

    def _disable_all(self):
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

    @discord.ui.button(label="⚠️ Confirm Wipe", style=discord.ButtonStyle.danger)
    async def confirm_wipe(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.resolved = True
        self._disable_all()

        if self.target_user is not None:
            found, backup_path = wipe_single_player(self.target_user.id)
            backup_name = os.path.basename(backup_path) if backup_path else "No prior data file found"

            if found:
                desc = (
                    f"**{self.target_user.mention}**'s profile has been reset to clean starter defaults.\n\n"
                    f"🎯 **Target Reset:** `{self.target_user}` (`{self.target_user.id}`)\n"
                    f"💾 **Pre-Wipe Backup:** `{backup_name}`"
                )
            else:
                desc = (
                    f"No saved profile was found for **{self.target_user.mention}** (`{self.target_user.id}`), so no data was altered.\n\n"
                    f"💾 **Pre-Wipe Backup:** `{backup_name}`"
                )

            embed = discord.Embed(
                title="🧹 Single-Player Wipe Complete",
                description=desc,
                color=discord.Color.green()
            )
        else:
            wiped_count, backup_path = wipe_all_players()
            backup_name = os.path.basename(backup_path) if backup_path else "No prior data file found"

            embed = discord.Embed(
                title="🧹 Server Wipe Complete — Fresh Start!",
                description=(
                    "All player profiles have been reset to clean starter defaults.\n\n"
                    f"👥 **Profiles Reset:** `{wiped_count}`\n"
                    f"💾 **Pre-Wipe Backup:** `{backup_name}`"
                ),
                color=discord.Color.green()
            )
            embed.set_footer(text="Starlight RPG • Happy New Year!")

        await interaction.response.edit_message(embed=embed, view=self)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_wipe(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.resolved = True
        self._disable_all()

        embed = discord.Embed(
            title="🛑 Wipe Cancelled",
            description="No player profiles or economy stats were modified.",
            color=discord.Color.blurple()
        )
        await interaction.response.edit_message(embed=embed, view=self)
        self.stop()

    async def on_timeout(self):
        if not self.resolved:
            self._disable_all()


class AdminCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.maintenance_enabled = False
        self.maintenance_reason = (
            "V1B3 is currently undergoing scheduled maintenance. Please check back shortly!"
        )
        self._load_maintenance_state()

        # Global maintenance guards for both slash commands and prefix commands
        self._old_tree_check = bot.tree.interaction_check
        bot.tree.interaction_check = self._interaction_maintenance_check
        bot.add_check(self._prefix_maintenance_check)

    async def cog_unload(self):
        self.bot.tree.interaction_check = self._old_tree_check
        self.bot.remove_check(self._prefix_maintenance_check)

    def _load_maintenance_state(self):
        if MAINTENANCE_FILE.exists():
            try:
                data = json.loads(MAINTENANCE_FILE.read_text(encoding="utf-8"))
                self.maintenance_enabled = bool(data.get("enabled", False))
                self.maintenance_reason = str(data.get("reason", self.maintenance_reason))
            except Exception:
                pass

    def _save_maintenance_state(self):
        MAINTENANCE_FILE.parent.mkdir(parents=True, exist_ok=True)
        MAINTENANCE_FILE.write_text(
            json.dumps(
                {
                    "enabled": self.maintenance_enabled,
                    "reason": self.maintenance_reason,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    async def _interaction_maintenance_check(self, interaction: discord.Interaction) -> bool:
        if self._old_tree_check and not await self._old_tree_check(interaction):
            return False
        if not self.maintenance_enabled:
            return True
        if await _is_bot_admin(interaction):
            return True

        if not interaction.response.is_done():
            await interaction.response.send_message(
                f"🛠️ {self.maintenance_reason}",
                ephemeral=True,
            )
        return False

    async def _prefix_maintenance_check(self, ctx: commands.Context) -> bool:
        if not self.maintenance_enabled:
            return True
        if await _is_bot_admin_user(self.bot, ctx.author):
            return True

        await ctx.send(f"🛠️ {self.maintenance_reason}")
        return False

    # ------------------------------------------------------------------
    # Existing Slash Command: /wipe (preserved unchanged)
    # ------------------------------------------------------------------
    @app_commands.command(name="wipe", description="Admin only: Backup and reset a specific player or all player profiles.")
    @app_commands.describe(target="Optional user to wipe individually (leave empty to wipe everyone)")
    async def wipe(self, interaction: discord.Interaction, target: Optional[discord.User] = None):
        if not await _is_bot_admin(interaction):
            return await interaction.response.send_message(
                "❌ This command is restricted to the bot owner/admin.",
                ephemeral=True
            )

        if target is not None:
            warning_embed = discord.Embed(
                title="⚠️ Confirm Single-Player Wipe",
                description=(
                    f"This will **reset {target.mention}**'s profile (coins, levels, XP, inventory, gear, quests, and Spire/NG+ progress) "
                    "back to starter defaults.\n\n"
                    "Other players' data will stay untouched, and a timestamped backup will be saved automatically first.\n"
                    "*You have **30 seconds** to confirm or cancel.*"
                ),
                color=discord.Color.orange()
            )
        else:
            warning_embed = discord.Embed(
                title="⚠️ Confirm Full Starlight RPG Wipe",
                description=(
                    "This will **reset every player's profile** (coins, levels, XP, inventory, gear, quests, and Spire/NG+ progress) "
                    "back to starter defaults.\n\n"
                    "A timestamped backup will be saved automatically before the wipe runs.\n"
                    "*You have **30 seconds** to confirm or cancel.*"
                ),
                color=discord.Color.red()
            )

        view = WipeConfirmView(invoker_id=str(interaction.user.id), target_user=target)
        await interaction.response.send_message(embed=warning_embed, view=view, ephemeral=True)

    # ------------------------------------------------------------------
    # Prefix Admin Commands (v! prefix — zero slash command slots used)
    # ------------------------------------------------------------------
    @commands.command(name="maintenance", aliases=["maint"])
    @_is_prefix_admin()
    async def maintenance(self, ctx: commands.Context, mode: str = "status", *, reason: str = ""):
        """Usage: v!maintenance on [reason] | v!maintenance off | v!maintenance status"""
        mode_clean = mode.lower().strip()
        if mode_clean in {"on", "enable", "true", "1"}:
            self.maintenance_enabled = True
            if reason.strip():
                self.maintenance_reason = reason.strip()
            self._save_maintenance_state()
            await ctx.send(
                f"🛠️ **Maintenance Mode ENABLED.** Regular users are now blocked from commands.\n> {self.maintenance_reason}"
            )
        elif mode_clean in {"off", "disable", "false", "0"}:
            self.maintenance_enabled = False
            self._save_maintenance_state()
            await ctx.send("✅ **Maintenance Mode DISABLED.** V1B3 is live for all players!")
        else:
            state = "🛠️ **ENABLED**" if self.maintenance_enabled else "✅ **DISABLED**"
            await ctx.send(f"Current Maintenance Status: {state}\n> {self.maintenance_reason}")

    @commands.command(name="reload")
    @_is_prefix_admin()
    async def reload_cog(self, ctx: commands.Context, extension: str):
        """Hot-reload a cog without restarting. Usage: v!reload pets_cog"""
        ext = extension.strip()
        if not ext.endswith("_cog") and ext not in self.bot.extensions:
            ext = f"{ext}_cog"
        try:
            await self.bot.reload_extension(ext)
            await ctx.send(f"🔄 Reloaded `{ext}` cleanly.")
        except Exception as e:
            await ctx.send(f"❌ Failed to reload `{ext}`: `{e}`")

    @commands.command(name="sync")
    @_is_prefix_admin()
    async def sync_commands(self, ctx: commands.Context, scope: str = "all"):
        """Manually sync slash commands. Usage: v!sync [all|global|guild|clear]"""
        scope_clean = scope.lower().strip()
        try:
            if scope_clean == "global":
                synced = await self.bot.tree.sync()
                await ctx.send(f"✅ Synced `{len(synced)}` global slash commands.")
            elif scope_clean == "guild":
                guild = discord.Object(id=TEST_GUILD_ID)
                self.bot.tree.copy_global_to(guild=guild)
                synced = await self.bot.tree.sync(guild=guild)
                await ctx.send(f"✅ Synced `{len(synced)}` commands to test guild `{TEST_GUILD_ID}`.")
            elif scope_clean == "clear":
                guild = discord.Object(id=TEST_GUILD_ID)
                self.bot.tree.clear_commands(guild=guild)
                await self.bot.tree.sync(guild=guild)
                await ctx.send(f"🧹 Cleared guild-specific commands on `{TEST_GUILD_ID}`.")
            else:
                global_synced = await self.bot.tree.sync()
                guild = discord.Object(id=TEST_GUILD_ID)
                self.bot.tree.copy_global_to(guild=guild)
                guild_synced = await self.bot.tree.sync(guild=guild)
                await ctx.send(
                    f"✅ Synced `{len(global_synced)}` global commands and `{len(guild_synced)}` test guild commands."
                )
        except Exception as e:
            await ctx.send(f"❌ Sync failed: `{e}`")

    @commands.command(name="backup")
    @_is_prefix_admin()
    async def manual_backup(self, ctx: commands.Context):
        """Create a timestamped zip snapshot of the data directory. Usage: v!backup"""
        if not DATA_DIR.exists():
            return await ctx.send("⚠️ `data/` directory does not exist yet—nothing to back up.")

        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        zip_path = BACKUP_DIR / f"starlight_backup_{stamp}.zip"

        file_count = 0
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for item in DATA_DIR.rglob("*"):
                if item.is_file() and BACKUP_DIR not in item.parents:
                    zf.write(item, arcname=item.relative_to(DATA_DIR))
                    file_count += 1

        await ctx.send(f"💾 Saved backup `{zip_path.name}` (`{file_count}` files archived).")

    @commands.command(name="status")
    @_is_prefix_admin()
    async def set_status(self, ctx: commands.Context, activity_type: str = "clear", *, text: str = ""):
        """Set V1B3's status. Usage: v!status playing StarlightRPG | v!status clear"""
        kind = activity_type.lower().strip()
        if kind == "clear":
            await self.bot.change_presence(activity=None)
            return await ctx.send("🧹 Cleared V1B3's custom status.")

        if not text.strip():
            return await ctx.send("❌ Provide status text, e.g. `v!status playing Pets Part 1 | /help`.")

        activities = {
            "playing": discord.ActivityType.playing,
            "watching": discord.ActivityType.watching,
            "listening": discord.ActivityType.listening,
            "competing": discord.ActivityType.competing,
        }
        chosen = activities.get(kind, discord.ActivityType.playing)
        await self.bot.change_presence(activity=discord.Activity(type=chosen, name=text.strip()))
        await ctx.send(f"✅ Updated V1B3's status to **{kind.title()}** `{text.strip()}`.")

    @commands.command(name="adminhelp")
    @_is_prefix_admin()
    async def admin_help(self, ctx: commands.Context):
        """List all prefix admin commands."""
        embed = discord.Embed(
            title="🛠️ V1B3 Staff & Admin Commands (`v!`)",
            description=(
                "`v!maintenance <on|off|status> [reason]` — Toggle maintenance mode\n"
                "`v!reload <cog_name>` — Hot-reload a cog without restarting\n"
                "`v!sync [all|global|guild|clear]` — Sync or clear slash commands\n"
                "`v!backup` — Create a timestamped zip backup of `data/`\n"
                "`v!status <playing|watching|listening|clear> [text]` — Set bot status\n"
                "`/wipe [target]` — Backup & reset a player or all players"
            ),
            color=discord.Color.gold()
        )
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(AdminCog(bot))
