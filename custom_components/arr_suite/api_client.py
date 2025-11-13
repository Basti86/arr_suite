from __future__ import annotations


from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from aiohttp import ClientSession, ClientError


class RadarrClient:
    def __init__(self, session: ClientSession, base_url: str, api_key: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    async def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{self._base_url}/api/v3/{path.lstrip('/')}"
        headers = {"X-Api-Key": self._api_key}
        try:
            async with self._session.get(url, headers=headers, params=params) as resp:
                resp.raise_for_status()
                return await resp.json()
        except ClientError as err:
            raise RuntimeError(f"Radarr request failed: {err}") from err

    async def get_queue(self) -> List[Dict[str, Any]]:
        data = await self._get("queue")
        # Radarr returns {"page":..., "pageSize":..., "records": [...]} in v3
        if isinstance(data, dict) and "records" in data:
            return data["records"]
        return data

    async def get_calendar(self, lookahead_days: int = 28) -> list[dict[str, Any]]:
        """Return a *normalized* calendar list for Radarr.

        We compute start/end internally based on `lookahead_days`, so callers
        (like the HA coordinator) can just call get_calendar() with no args.
        """
        now = datetime.utcnow()
        start = now
        end = now + timedelta(days=lookahead_days)

        raw = await self._get(
            "calendar",
            params={
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
        )

        items: list[dict[str, Any]] = []
        for movie in raw or []:
            if not isinstance(movie, dict):
                continue

            items.append(
                {
                    "source": "radarr",
                    "media_type": "movie",
                    "title": movie.get("title"),
                    "subtitle": None,
                    "air_date": (
                        movie.get("physicalRelease")
                        or movie.get("digitalRelease")
                        or movie.get("inCinemas")
                    ),
                    "ids": {
                        "radarr_id": movie.get("id"),
                        "tmdb": movie.get("tmdbId"),
                        "imdb": movie.get("imdbId"),
                    },
                    "year": movie.get("year"),
                }
            )

        return items


class SonarrClient:
    def __init__(self, session: ClientSession, base_url: str, api_key: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    async def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{self._base_url}/api/v3/{path.lstrip('/')}"
        headers = {"X-Api-Key": self._api_key}
        try:
            async with self._session.get(url, headers=headers, params=params) as resp:
                resp.raise_for_status()
                return await resp.json()
        except ClientError as err:
            raise RuntimeError(f"Sonarr request failed: {err}") from err

    async def get_queue(self) -> List[Dict[str, Any]]:
        data = await self._get("queue")
        if isinstance(data, dict) and "records" in data:
            return data["records"]
        return data

    async def get_calendar(self, lookahead_days: int = 28) -> list[dict[str, Any]]:
        """Return a *normalized* calendar list for Sonarr.

        Same idea as Radarr: we hide start/end behind a simple lookahead_days
        parameter so the HA side just calls get_calendar().
        """
        now = datetime.utcnow()
        start = now
        end = now + timedelta(days=lookahead_days)

        raw = await self._get(
            "calendar",
            params={
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
        )

        items: list[dict[str, Any]] = []
        for ep in raw or []:
            if not isinstance(ep, dict):
                continue

            series = ep.get("series") or {}

            items.append(
                {
                    "source": "sonarr",
                    "media_type": "episode",
                    "title": (
                        series.get("title")
                        or ep.get("seriesTitle")
                        or ep.get("title")
                    ),
                    "subtitle": ep.get("title"),
                    "air_date": ep.get("airDateUtc") or ep.get("airDate"),
                    "season": ep.get("seasonNumber"),
                    "episode": ep.get("episodeNumber"),
                    "ids": {
                        "sonarr_series_id": ep.get("seriesId"),
                        "tmdb": series.get("tmdbId"),
                        "tvdb": series.get("tvdbId") or ep.get("tvdbId"),
                        "imdb": series.get("imdbId"),
                    },
                }
            )

        return items


class JellyseerrClient:
    """Very small Jellyseerr API wrapper."""

    def __init__(self, session: ClientSession, base_url: str, api_key: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    async def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        # NOTE: Jellyseerr API prefix is /api/v1
        url = f"{self._base_url}/api/v1/{path.lstrip('/')}"
        headers = {
            "X-Api-Key": self._api_key,
            "Accept": "application/json",
        }
        try:
            async with self._session.get(url, headers=headers, params=params) as resp:
                resp.raise_for_status()
                return await resp.json()
        except ClientError as err:
            raise RuntimeError(f"Jellyseerr request failed: {err}") from err

    async def get_requests(
        self,
        filter_: Optional[str] = None,
        take: int = 100,
        media_type: str = "all",
        sort: str = "added",
        sort_direction: str = "desc",
    ) -> Dict[str, Any]:
        """Return Jellyseerr requests with useful defaults."""
        params: Dict[str, Any] = {
            "take": take,
            "mediaType": media_type,
            "sort": sort,
            "sortDirection": sort_direction,
        }
        if filter_:
            params["filter"] = filter_

        data = await self._get("request", params=params)
        # API returns { "pageInfo": {...}, "results": [...] }
        if not isinstance(data, dict):
            return {"pageInfo": {}, "results": []}
        data.setdefault("pageInfo", {})
        data.setdefault("results", [])
        return data

    async def get_movie(self, tmdb_id: int) -> Dict[str, Any]:
        """Return TMDB-backed movie details via Jellyseerr."""
        if tmdb_id is None:
            return {}
        data = await self._get(f"movie/{tmdb_id}")
        return data if isinstance(data, dict) else {}

    async def get_tv(self, tmdb_id: int) -> Dict[str, Any]:
        """Return TMDB-backed TV details via Jellyseerr."""
        if tmdb_id is None:
            return {}
        data = await self._get(f"tv/{tmdb_id}")
        return data if isinstance(data, dict) else {}


class SabnzbdClient:
    def __init__(self, session: ClientSession, base_url: str, api_key: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    async def _get(self, mode: str, extra_params: Optional[Dict[str, Any]] = None) -> Any:
        params: Dict[str, Any] = {
            "mode": mode,
            "output": "json",
            "apikey": self._api_key,
        }
        if extra_params:
            params.update(extra_params)

        try:
            async with self._session.get(self._base_url + "/api", params=params) as resp:
                resp.raise_for_status()
                return await resp.json()
        except ClientError as err:
            raise RuntimeError(f"SABnzbd request failed: {err}") from err

    async def get_queue(self) -> Any:
        return await self._get("queue")

    async def get_status(self) -> Any:
        return await self._get("server_stats")

    async def pause(self) -> None:
        """Pause all downloads."""
        await self._get("pause")

    async def resume(self) -> None:
        """Resume all downloads."""
        await self._get("resume")

    async def set_speed_limit(self, value: str | int | None) -> Any:
        """
        Set speed limit.

        value examples:
          - 0 or None -> unlimited
          - 400       -> 400 KB/s
          - "400K"    -> 400 KB/s
          - "5M"      -> 5 MB/s
        """
        if value is None or value == "":
            value_str = "0"
        elif isinstance(value, int):
            value_str = str(value)
        else:
            value_str = str(value)

        url = f"{self._base_url}/api"
        params = {
            "mode": "config",
            "name": "speedlimit",
            "value": value_str,
            "output": "json",
            "apikey": self._api_key,
        }

        try:
            async with self._session.get(url, params=params) as resp:
                resp.raise_for_status()
                return await resp.json()
        except ClientError as err:
            raise RuntimeError(
                f"SABnzbd speedlimit request failed: {err}") from err
