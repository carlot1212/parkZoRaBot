import asyncio
import os

import aiohttp
import discord

DEFAULT_MATCH_COUNT = 5
MAX_MATCH_COUNT = 10

QUEUE_NAMES = {
    400: "Normal Draft",
    420: "Ranked Solo/Duo",
    430: "Normal Blind",
    440: "Ranked Flex",
    450: "ARAM",
    490: "Quickplay",
    700: "Clash",
    900: "ARURF",
    1700: "Arena",
    1900: "URF",
}

POSITION_NAMES = {
    "TOP": "Top",
    "JUNGLE": "Jungle",
    "MIDDLE": "Mid",
    "BOTTOM": "Bot",
    "UTILITY": "Support",
}


class RiotError(Exception):
    pass


def parse_riot_id(text: str):
    """Split 'Game Name#TAG [count]' into (game_name, tag_line, count)."""
    if "#" not in text:
        raise RiotError("Use your full Riot ID, like `!matches Name#TAG` (optionally add a number of games).")

    game_name, rest = text.rsplit("#", 1)
    parts = rest.split()
    if not game_name.strip() or not parts:
        raise RiotError("Use your full Riot ID, like `!matches Name#TAG` (optionally add a number of games).")

    tag_line = parts[0]
    count = DEFAULT_MATCH_COUNT
    if len(parts) > 1:
        if not parts[1].isdigit():
            raise RiotError("The number of games has to be a number, like `!matches Name#TAG 10`.")
        count = max(1, min(int(parts[1]), MAX_MATCH_COUNT))

    return game_name.strip(), tag_line, count


async def _get(session, url, params=None):
    async with session.get(url, params=params) as response:
        if response.status == 200:
            return await response.json()
        if response.status == 404:
            raise RiotError("Couldn't find that Riot ID. Check the spelling and the tag after the #.")
        if response.status in (401, 403):
            raise RiotError("Riot rejected the API key. Dev keys expire every 24 hours: grab a new one at "
                            "https://developer.riotgames.com and update `RIOT_API_KEY` in `.env`.")
        if response.status == 429:
            retry_after = response.headers.get("Retry-After", "a few")
            raise RiotError(f"Hit Riot's rate limit. Try again in {retry_after} seconds.")
        raise RiotError(f"Riot API returned an error ({response.status}). Try again in a bit.")


async def fetch_match_history(game_name: str, tag_line: str, count: int):
    api_key = os.getenv("RIOT_API_KEY")
    if not api_key:
        raise RiotError("No Riot API key set. Add `RIOT_API_KEY=...` to `.env` and restart the bot.")
    region = os.getenv("RIOT_REGION", "americas").strip().lower() or "americas"
    base = f"https://{region}.api.riotgames.com"

    async with aiohttp.ClientSession(headers={"X-Riot-Token": api_key}) as session:
        account = await _get(session, f"{base}/riot/account/v1/accounts/by-riot-id/{game_name}/{tag_line}")
        puuid = account["puuid"]

        match_ids = await _get(session, f"{base}/lol/match/v5/matches/by-puuid/{puuid}/ids",
                               params={"start": 0, "count": count})
        matches = await asyncio.gather(*(_get(session, f"{base}/lol/match/v5/matches/{match_id}")
                                         for match_id in match_ids))

    riot_id = f"{account.get('gameName', game_name)}#{account.get('tagLine', tag_line)}"
    return riot_id, puuid, matches


def _summarize_match(match, puuid):
    info = match["info"]
    player = next(p for p in info["participants"] if p["puuid"] == puuid)

    queue = QUEUE_NAMES.get(info.get("queueId"), info.get("gameMode", "Unknown").title())
    position = POSITION_NAMES.get(player.get("teamPosition"), "")
    cs = player.get("totalMinionsKilled", 0) + player.get("neutralMinionsKilled", 0)
    minutes = info.get("gameDuration", 0) // 60
    ended = info.get("gameEndTimestamp", info.get("gameCreation", 0)) // 1000

    result = "✅ Win" if player["win"] else "❌ Loss"
    champion = f"{player['championName']} ({position})" if position else player["championName"]
    kda = f"{player['kills']}/{player['deaths']}/{player['assists']}"

    return player["win"], f"{result} · **{champion}** · {kda} · {cs} CS · {queue} · {minutes}m · <t:{ended}:R>"


def build_history_embed(riot_id, puuid, matches):
    if not matches:
        return discord.Embed(title=riot_id, description="No recent matches found.")

    summaries = [_summarize_match(match, puuid) for match in matches]
    wins = sum(1 for won, _ in summaries if won)
    losses = len(summaries) - wins

    embed = discord.Embed(
        title=f"{riot_id}: last {len(summaries)} games ({wins}W {losses}L)",
        description="\n".join(line for _, line in summaries),
        color=discord.Color.green() if wins >= losses else discord.Color.red(),
    )
    return embed


async def show_match_history(ctx, riot_id_text: str):
    try:
        game_name, tag_line, count = parse_riot_id(riot_id_text)
        async with ctx.typing():
            riot_id, puuid, matches = await fetch_match_history(game_name, tag_line, count)
        await ctx.send(embed=build_history_embed(riot_id, puuid, matches))
    except RiotError as error:
        await ctx.send(str(error))
