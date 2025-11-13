from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    CONF_SONARR_URL,
    CONF_SONARR_APIKEY,
    CONF_RADARR_URL,
    CONF_RADARR_APIKEY,
    CONF_JELLYSEERR_URL,
    CONF_JELLYSEERR_APIKEY,
    CONF_SAB_URL,
    CONF_SAB_APIKEY,
    DEFAULT_SCAN_INTERVAL,
)
from .api_client import RadarrClient, SonarrClient, JellyseerrClient, SabnzbdClient

PLATFORMS: list[str] = ["sensor"]

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    data = entry.data

    sonarr_client: SonarrClient | None = None
    radarr_client: RadarrClient | None = None
    jelly_client: JellyseerrClient | None = None
    sab_client: SabnzbdClient | None = None

    if data.get(CONF_SONARR_URL) and data.get(CONF_SONARR_APIKEY):
        sonarr_client = SonarrClient(
            session, data[CONF_SONARR_URL], data[CONF_SONARR_APIKEY]
        )

    if data.get(CONF_RADARR_URL) and data.get(CONF_RADARR_APIKEY):
        radarr_client = RadarrClient(
            session, data[CONF_RADARR_URL], data[CONF_RADARR_APIKEY]
        )

    if data.get(CONF_JELLYSEERR_URL) and data.get(CONF_JELLYSEERR_APIKEY):
        jelly_client = JellyseerrClient(
            session, data[CONF_JELLYSEERR_URL], data[CONF_JELLYSEERR_APIKEY]
        )

    if data.get(CONF_SAB_URL) and data.get(CONF_SAB_APIKEY):
        sab_client = SabnzbdClient(
            session, data[CONF_SAB_URL], data[CONF_SAB_APIKEY]
        )

    # ----------------- Coordinators -----------------
    coordinators: dict[str, DataUpdateCoordinator[Any]] = {}

    async def _make_coordinator(name: str, update_method):
        return DataUpdateCoordinator(
            hass,
            _LOGGER,  # type: ignore[arg-type]
            name=name,
            update_method=update_method,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )

    # Sonarr
    if sonarr_client:
        async def async_update_sonarr():
            try:
                queue = await sonarr_client.get_queue()
                calendar = await sonarr_client.get_calendar()
                return {"queue": queue, "calendar": calendar}
            except Exception as err:  # noqa: BLE001
                raise UpdateFailed(f"Sonarr update failed: {err}") from err

        coordinators["sonarr"] = await _make_coordinator(
            "ARR Sonarr", async_update_sonarr
        )
        await coordinators["sonarr"].async_config_entry_first_refresh()

    # Radarr
    if radarr_client:
        async def async_update_radarr():
            try:
                queue = await radarr_client.get_queue()
                calendar = await radarr_client.get_calendar()
                return {"queue": queue, "calendar": calendar}
            except Exception as err:  # noqa: BLE001
                raise UpdateFailed(f"Radarr update failed: {err}") from err

        coordinators["radarr"] = await _make_coordinator(
            "ARR Radarr", async_update_radarr
        )
        await coordinators["radarr"].async_config_entry_first_refresh()

    # Jellyseerr – with enrichment & pending_movies / pending_tv
    if jelly_client:
        async def async_update_jelly() -> dict[str, Any]:
            """Fetch and enrich Jellyseerr request data."""

            async def _fetch(filter_name: str) -> list[dict[str, Any]]:
                raw = await jelly_client.get_requests(
                    filter_=filter_name,
                    take=100,
                    media_type="all",
                    sort="added",
                    sort_direction="desc",
                )
                results = raw.get("results") or []
                if not isinstance(results, list):
                    return []

                enriched: list[dict[str, Any]] = []

                for req in results:
                    media = req.get("media") or {}
                    tmdb_id = media.get("tmdbId")
                    tvdb_id = media.get("tvdbId")

                    media_type = (
                        media.get("mediaType")
                        or media.get("type")
                        or ("movie" if media.get("title") else "tv")
                    )

                    title: str | None = None
                    poster: str | None = None
                    release_date: str | None = None

                    # Optional enrichment via movie/tv endpoints
                    if isinstance(tmdb_id, int):
                        try:
                            if media_type == "movie":
                                details = await jelly_client.get_movie(tmdb_id)
                                title = details.get(
                                    "title") or details.get("originalTitle")
                                poster = details.get("posterPath")
                                release_date = details.get("releaseDate")
                            elif media_type == "tv":
                                details = await jelly_client.get_tv(tmdb_id)
                                title = details.get(
                                    "name") or details.get("originalName")
                                poster = details.get("posterPath")
                                release_date = details.get("firstAirDate")
                        except Exception as err:  # noqa: BLE001
                            _LOGGER.debug(
                                "ARR Suite: Jellyseerr detail fetch failed for %s %s: %s",
                                media_type,
                                tmdb_id,
                                err,
                            )

                    enriched.append(
                        {
                            "id": req.get("id"),
                            "status": req.get("status"),
                            "media_type": media_type,
                            "jelly_media_id": media.get("id"),
                            "tmdb_id": tmdb_id,
                            "tvdb_id": tvdb_id,
                            "title": title,
                            "poster": poster,
                            "release_date": release_date,
                            "is4k": req.get("is4k"),
                            "created_at": req.get("createdAt"),
                            "updated_at": req.get("UpdatedAt")
                            or req.get("updatedAt"),
                        }
                    )

                return enriched

            pending = await _fetch("pending")
            processing = await _fetch("processing")
            available = await _fetch("available")

            pending_movies = [i for i in pending if i.get(
                "media_type") == "movie"]
            pending_tv = [i for i in pending if i.get("media_type") == "tv"]

            return {
                "pending": pending,
                "processing": processing,
                "available": available,
                "pending_movies": pending_movies,
                "pending_tv": pending_tv,
            }

        coordinators["jellyseerr"] = await _make_coordinator(
            "ARR Jellyseerr", async_update_jelly
        )
        await coordinators["jellyseerr"].async_config_entry_first_refresh()

    # SABnzbd + control services
    if sab_client:
        async def async_update_sab():
            try:
                queue = await sab_client.get_queue()
                status = await sab_client.get_status()
                return {"queue": queue, "status": status}
            except Exception as err:  # noqa: BLE001
                raise UpdateFailed(f"SABnzbd update failed: {err}") from err

        coordinators["sabnzbd"] = await _make_coordinator(
            "ARR SABnzbd", async_update_sab
        )
        await coordinators["sabnzbd"].async_config_entry_first_refresh()

        # register services once
        if not hass.services.has_service(DOMAIN, "pause_downloads"):

            async def handle_pause(call: ServiceCall) -> None:
                await sab_client.pause()
                await coordinators["sabnzbd"].async_request_refresh()

            async def handle_resume(call: ServiceCall) -> None:
                await sab_client.resume()
                await coordinators["sabnzbd"].async_request_refresh()

            async def handle_set_speed(call: ServiceCall) -> None:
                speed = call.data.get("speed")
                await sab_client.set_speed_limit(speed)
                await coordinators["sabnzbd"].async_request_refresh()

            hass.services.async_register(
                DOMAIN, "pause_downloads", handle_pause)
            hass.services.async_register(
                DOMAIN, "resume_downloads", handle_resume)
            hass.services.async_register(
                DOMAIN, "set_speed_limit", handle_set_speed)

    # store coordinators for sensor.py
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinators": coordinators,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok and DOMAIN in hass.data:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
