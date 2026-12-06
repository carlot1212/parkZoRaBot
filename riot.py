import asyncio
import os

import aiohttp


class RiotError(Exception):
    pass


def riot_session():
    api_key = os.getenv("RIOT_API_KEY")
    if not api_key:
        raise RiotError("No Riot API key set. Add `RIOT_API_KEY=...` to `.env` and restart the bot.")
    return aiohttp.ClientSession(headers={"X-Riot-Token": api_key})


def _regional_base():
    # Account and match data live on regional hosts (americas, europe, asia, sea).
    region = os.getenv("RIOT_REGION", "americas").strip().lower() or "americas"
    return f"https://{region}.api.riotgames.com"


def _platform_base():
    # Live games live on platform hosts (na1, euw1, kr, ...).
    platform = os.getenv("RIOT_PLATFORM", "na1").strip().lower() or "na1"
    return f"https://{platform}.api.riotgames.com"


async def _get(session, url, params=None, not_found_ok=False):
    async with session.get(url, params=params) as response:
        if response.status == 200:
            return await response.json()
        if response.status == 404:
            if not_found_ok:
                return None
            raise RiotError(f"Riot API returned not found for {url}. Check the Riot ID.")
        if response.status in (401, 403):
            raise RiotError("Riot rejected the API key. If it was just created, wait a minute and try again. "
                            "Otherwise check `RIOT_API_KEY` in `.env` against the key at "
                            "https://developer.riotgames.com.")
        if response.status == 429:
            retry_after = response.headers.get("Retry-After", "a few")
            raise RiotError(f"Hit Riot's rate limit. Try again in {retry_after} seconds.")
        raise RiotError(f"Riot API returned an error ({response.status}).")


async def get_account(session, game_name, tag_line):
    return await _get(session, f"{_regional_base()}/riot/account/v1/accounts/by-riot-id/{game_name}/{tag_line}")


async def get_active_game(session, puuid):
    """The game the player is in right now, or None. Riot only shows a game once it has loaded:
    queue and champion select don't count."""
    return await _get(session, f"{_platform_base()}/lol/spectator/v5/active-games/by-summoner/{puuid}",
                      not_found_ok=True)


async def get_matches(session, puuid, count, start_time=None):
    """Most recent matches first. start_time (epoch seconds) limits it to games started after then."""
    params = {"start": 0, "count": count}
    if start_time is not None:
        params["startTime"] = int(start_time)
    match_ids = await _get(session, f"{_regional_base()}/lol/match/v5/matches/by-puuid/{puuid}/ids", params=params)
    return await asyncio.gather(*(_get(session, f"{_regional_base()}/lol/match/v5/matches/{match_id}")
                                  for match_id in match_ids))


def count_losses(matches, puuid):
    """Losses in these matches, not counting remakes."""
    losses = 0
    for match in matches:
        player = next(p for p in match["info"]["participants"] if p["puuid"] == puuid)
        if not player["win"] and not player.get("gameEndedInEarlySurrender"):
            losses += 1
    return losses
