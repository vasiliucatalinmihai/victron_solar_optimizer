"""Finds Cerbo GX devices of the victron_gx integration and resolves the entities the optimizer needs."""

from __future__ import annotations

import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ...const import VICTRON_GX_DOMAIN
from .cerbo_entity_map import CerboEntityMap
from .cerbo_entity_role import CerboDeviceKind, CerboEntityRole


class CerboDiscovery:
    """Finds Cerbo GX devices of the victron_gx integration and resolves the entities the optimizer needs."""

    _SYSTEM_SUFFIX = "_system_0"

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._devices = dr.async_get(hass)
        self._entities = er.async_get(hass)

    def gx_devices(self) -> list[dr.DeviceEntry]:
        """All victron_gx system devices (one per GX)."""
        return [
            device
            for entry in self._hass.config_entries.async_entries(VICTRON_GX_DOMAIN)
            for device in dr.async_entries_for_config_entry(self._devices, entry.entry_id)
            if self._portal_id(device) is not None
        ]

    def resolve(self, device_id: str) -> CerboEntityMap:
        """Map every CerboEntityRole to entity ids of the GX with this device id."""
        device = self._devices.async_get(device_id)
        portal = self._portal_id(device) if device else None
        if device is None or portal is None:
            raise ValueError(f"{device_id} is not a victron_gx GX device")
        patterns = {role: self._pattern(portal, role) for role in CerboEntityRole}
        found: dict[CerboEntityRole, list[str]] = {role: [] for role in CerboEntityRole}
        for entry in er.async_entries_for_config_entry(self._entities, self._entry_id(device)):
            if entry.disabled_by is not None:
                continue
            for role, pattern in patterns.items():
                if pattern.fullmatch(entry.unique_id):
                    found[role].append(entry.entity_id)
        return CerboEntityMap(
            portal_id=portal,
            entities={r: tuple(sorted(ids)) for r, ids in found.items() if ids},
            vebus_model=self._vebus_model(device, portal),
        )

    @staticmethod
    def _entry_id(device: dr.DeviceEntry) -> str:
        """The device's config entry (HA >= 2026.x: ``config_entry_id``; older: primary entry)."""
        if hasattr(device, "config_entry_id"):
            return device.config_entry_id or ""
        return device.primary_config_entry or ""

    def _portal_id(self, device: dr.DeviceEntry) -> str | None:
        for domain, ident in device.identifiers:
            if domain == VICTRON_GX_DOMAIN and ident.endswith(self._SYSTEM_SUFFIX):
                return ident[: -len(self._SYSTEM_SUFFIX)]
        return None

    def _vebus_model(self, gx: dr.DeviceEntry, portal: str) -> str | None:
        pattern = re.compile(rf"{re.escape(portal)}_vebus_\d+")
        for device in dr.async_entries_for_config_entry(self._devices, self._entry_id(gx)):
            if any(d == VICTRON_GX_DOMAIN and pattern.fullmatch(i) for d, i in device.identifiers):
                return device.model
        return None

    @staticmethod
    def _pattern(portal: str, role: CerboEntityRole) -> re.Pattern[str]:
        kind = re.escape(role.device_kind.value).replace(re.escape("{n}"), r"\d+")
        if role.device_kind is CerboDeviceKind.SYSTEM:
            kind = re.escape(CerboDeviceKind.SYSTEM.value)
        return re.compile(rf"{re.escape(portal)}_{kind}_{re.escape(role.suffix)}")
