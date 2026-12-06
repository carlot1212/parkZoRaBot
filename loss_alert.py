import datetime
import logging
from zoneinfo import ZoneInfo

import discord

from riot import riot_session, get_account, get_active_game, get_matches, count_losses

WATCHED_GAME_NAME = "aoZoRa"
WATCHED_TAG_LINE = "1212"
PING_MEMBER = "parkchou"
ALERT_CHANNEL = "general"
LOSS_THRESHOLD = 2
DAY_START_HOUR = 5
TIMEZONE = ZoneInfo("America/Los_Angeles")

# A child of the "discord" logger, so warnings land in discord.log with the bot's own logs.
log = logging.getLogger("discord.loss_alert")

_puuid = None
_last_checked_game_id = None


def day_start(now: datetime.datetime) -> datetime.datetime:
    """The most recent 5 AM: losses are counted from then."""
    start = now.replace(hour=DAY_START_HOUR, minute=0, second=0, microsecond=0)
    if now < start:
        start -= datetime.timedelta(days=1)
    return start


async def check_loss_streak(bot):
    """If the watched player is in a game after LOSS_THRESHOLD+ losses today, ping PING_MEMBER once for that game."""
    try:
        await _check_loss_streak(bot)
    except Exception:
        # Log and carry on: an uncaught error would stop the 30-minute loop for good.
        log.exception("Loss streak check failed")


async def _check_loss_streak(bot):
    global _puuid, _last_checked_game_id

    async with riot_session() as session:
        if _puuid is None:
            _puuid = (await get_account(session, WATCHED_GAME_NAME, WATCHED_TAG_LINE))["puuid"]

        game = await get_active_game(session, _puuid)
        # Losses can't change mid-game, so each game only needs checking once.
        if game is None or game.get("gameId") == _last_checked_game_id:
            return

        since = day_start(datetime.datetime.now(TIMEZONE))
        matches = await get_matches(session, _puuid, count=100, start_time=since.timestamp())
        losses = count_losses(matches, _puuid)
        _last_checked_game_id = game.get("gameId")

    if losses < LOSS_THRESHOLD:
        return

    for guild in bot.guilds:
        channel = discord.utils.get(guild.channels, name=ALERT_CHANNEL)
        member = discord.utils.get(guild.members, name=PING_MEMBER)
        if channel and member:
            await channel.send(f"{member.mention} {WATCHED_GAME_NAME} is in a game after {losses} losses. "
                               f"I give you permission to beat his ass")
