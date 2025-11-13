from __future__ import annotations

from typing import Any, Mapping

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN

import logging

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ARR Suite sensors for a config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinators: dict[str, DataUpdateCoordinator[Any]] = data["coordinators"]

    entities: list[SensorEntity] = []

    # Sonarr
    if "sonarr" in coordinators:
        entities.append(
            ArrQueueSensor(
                coordinators["sonarr"],
                "Sonarr Queue",
                "sonarr_queue",
                "sonarr",
                entry.entry_id,
            )
        )
        entities.append(
            ArrCalendarSensor(
                coordinators["sonarr"],
                "sonarr",
                entry.entry_id,
            )
        )

    # Radarr
    if "radarr" in coordinators:
        entities.append(
            ArrQueueSensor(
                coordinators["radarr"],
                "Radarr Queue",
                "radarr_queue",
                "radarr",
                entry.entry_id,
            )
        )
        entities.append(
            ArrCalendarSensor(
                coordinators["radarr"],
                "radarr",
                entry.entry_id,
            )
        )

    # SABnzbd
    if "sabnzbd" in coordinators:
        entities.append(
            SabStatusSensor(
                coordinators["sabnzbd"],
                entry.entry_id,
            )
        )

    # Jellyseerr
    if "jellyseerr" in coordinators:
        jelly_coord = coordinators["jellyseerr"]

        # General request buckets
        entities.append(
            JellyRequestsSensor(
                jelly_coord,
                "Jellyseerr Pending Requests",
                "jelly_pending",
                "pending",
                entry.entry_id,
            )
        )
        entities.append(
            JellyRequestsSensor(
                jelly_coord,
                "Jellyseerr Processing Requests",
                "jelly_processing",
                "processing",
                entry.entry_id,
            )
        )
        entities.append(
            JellyRequestsSensor(
                jelly_coord,
                "Jellyseerr Available Requests",
                "jelly_available",
                "available",
                entry.entry_id,
            )
        )

        # More specific buckets (movies / TV)
        entities.append(
            JellyRequestsSensor(
                jelly_coord,
                "Jellyseerr Pending Movies",
                "jelly_pending_movies",
                "pending_movies",
                entry.entry_id,
            )
        )
        entities.append(
            JellyRequestsSensor(
                jelly_coord,
                "Jellyseerr Pending TV Shows",
                "jelly_pending_tv",
                "pending_tv",
                entry.entry_id,
            )
        )

    _LOGGER.info(
        "ARR Suite: creating %d sensor entities for entry %s",
        len(entities),
        entry.entry_id,
    )

    async_add_entities(entities)


class ArrBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for all ARR Suite sensors."""

    _attr_icon = "mdi:download"

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[Any],
        name: str,
        unique_id: str,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._attr_name = name
        self._attr_unique_id = unique_id
        self._entry_id = entry_id

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def device_info(self) -> DeviceInfo:
        """Group all entities under a single ARR Suite device."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry_id)},
            name="ARR Suite",
            manufacturer="Sebastian",
            model="ARR Suite Monitor",
        )


class ArrQueueSensor(ArrBaseSensor):
    """Sensor for Sonarr/Radarr queue length and items."""

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[Any],
        name: str,
        unique_suffix: str,
        arr_type: str,
        entry_id: str,
    ) -> None:
        super().__init__(
            coordinator,
            name,
            f"arr_suite_{unique_suffix}",
            entry_id=entry_id,
        )
        self._arr_type = arr_type

    @property
    def native_value(self) -> int | None:
        data = self.coordinator.data or {}
        queue = data.get("queue") or []
        return len(queue)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        queue = self.coordinator.data.get("queue") or []
        return {
            "arr_type": self._arr_type,
            "items": queue,
        }


class ArrCalendarSensor(ArrBaseSensor):
    """Sensor for upcoming Sonarr/Radarr items."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[Any],
        arr_type: str,
        entry_id: str,
    ) -> None:
        super().__init__(
            coordinator,
            name=f"{arr_type.capitalize()} Upcoming",
            unique_id=f"arr_suite_{arr_type}_calendar",
            entry_id=entry_id,
        )
        self._arr_type = arr_type

    @property
    def native_value(self) -> int | None:
        data = self.coordinator.data or {}
        calendar = data.get("calendar") or []
        if isinstance(calendar, list):
            return len(calendar)
        return 0

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        # Expecting a normalized list of dicts from the client:
        #   {
        #     "source": "sonarr"/"radarr",
        #     "media_type": "episode"/"movie",
        #     "title": "...",
        #     "subtitle": "...",
        #     "air_date": "...",
        #     "ids": {...},
        #     ...
        #   }
        items = self.coordinator.data.get("calendar") or []
        return {
            "items": items,
        }


class SabStatusSensor(ArrBaseSensor):
    """SABnzbd speed as a percentage of its limit + basic status."""

    _attr_icon = "mdi:server-network"
    _attr_native_unit_of_measurement = "%"
    _attr_suggested_display_precision = 0

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[Any],
        entry_id: str,
    ) -> None:
        super().__init__(
            coordinator,
            name="SABnzbd Speed",
            unique_id="arr_suite_sab_speed",
            entry_id=entry_id,
        )

    def _extract_speed_info(self) -> tuple[float, float, str]:
        """Return (current_kbps, limit_kbps, state_str)."""
        data = self.coordinator.data or {}
        queue = data.get("queue") or {}
        status = data.get("status") or {}

        # SAB often nests data under "queue"
        if isinstance(queue, dict) and isinstance(queue.get("queue"), dict):
            q = queue["queue"]
        else:
            q = queue if isinstance(queue, dict) else {}

        cur = q.get("kbpersec") or status.get("kbpersec") or 0
        limit = (
            q.get("speedlimit_abs")
            or q.get("speedlimit")
            or status.get("speedlimit")
            or 0
        )
        state = (q.get("status") or status.get("status") or "").lower()

        try:
            cur_f = float(cur)
        except (TypeError, ValueError):
            cur_f = 0.0

        try:
            limit_f = float(limit)
        except (TypeError, ValueError):
            limit_f = 0.0

        if not state:
            # Your requirement: unknown => inactive
            state = "inactive"

        return cur_f, limit_f, state

    @property
    def native_value(self) -> float | None:
        """Return speed in % of configured limit (for gauge)."""
        cur, limit, _state = self._extract_speed_info()
        if limit <= 0:
            # No explicit limit: treat as 0% instead of NaN
            return 0
        return round((cur / limit) * 100)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        cur, limit, state = self._extract_speed_info()
        data = self.coordinator.data or {}
        queue = data.get("queue") or {}
        return {
            # "downloading", "paused", "inactive", ...
            "status": state,
            "current_kbps": cur,
            "limit_kbps": limit,
            "raw_queue": queue,
        }


class JellyRequestsSensor(ArrBaseSensor):
    """Sensor for Jellyseerr request lists."""

    _attr_icon = "mdi:playlist-play"

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[dict[str, Any]],
        name: str,
        unique_suffix: str,
        key: str,
        entry_id: str,
    ) -> None:
        super().__init__(
            coordinator,
            name,
            f"arr_suite_{unique_suffix}",
            entry_id,
        )
        self._key = key

    @property
    def native_value(self) -> int | None:  # type: ignore[override]
        data = self.coordinator.data or {}
        raw = data.get(self._key)

        if isinstance(raw, dict):
            # Some APIs return { "results": [...] }
            items = raw.get("results", []) or []
        elif isinstance(raw, list):
            items = raw
        else:
            items = []

        return len(items)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        data = self.coordinator.data or {}
        raw = data.get(self._key)

        if isinstance(raw, dict):
            items = raw.get("results", []) or []
        elif isinstance(raw, list):
            items = raw
        else:
            items = []

        return {"items": items}
