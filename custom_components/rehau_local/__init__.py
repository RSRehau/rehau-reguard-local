"""Unofficial local RE.GUARD 2.0 integration."""
from datetime import datetime, timedelta, timezone
import asyncio
import logging
import voluptuous as vol
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from .api import local_address, snapshot, require_identity
from .commands import execute, TARGETS
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]
VERSION = "0.1.1"

def full_snapshot(host, data=None):
    if data is None:
        data = snapshot(host, partial=True)
    if len(data.get("errors",{})) == 3:
        raise ValueError("All device reads failed")
    return {**data,"fetched_at":datetime.now(timezone.utc).isoformat(),"integration_version":VERSION}

def require_confirmation(value):
    if value is not True:
        raise vol.Invalid("Explicit confirmation required")
    return value

async def async_setup(hass, config):
    async def handle(call):
        user = await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if not user or not user.is_admin or call.context.parent_id is not None:
            raise HomeAssistantError("Nur ausdrücklich bestätigte direkte Administrator-Aktion.")
        entries = list(hass.data.get(DOMAIN,{}).values())
        chosen = [e for e in entries if call.data.get("host") in (None,e.data["host"])]
        if len(chosen) != 1:
            raise HomeAssistantError("Gerät nicht eindeutig; IP-Adresse angeben.")
        entry = chosen[0]
        coordinator = entry.runtime_data
        async with coordinator.rehau_action_lock:
            if not coordinator.rehau_active or entry.options.get("enable_control") is not True:
                raise HomeAssistantError("Steuerung nicht freigegeben. Integration konfigurieren.")
            host = entry.data["host"]
            identity = entry.data.get("device_identity")
            # A queued action must never cross a host/identity change or reload.
            if (getattr(coordinator, "rehau_host", host) != host
                    or getattr(coordinator, "rehau_identity", identity) != identity
                    or (call.data.get("host") is not None and call.data["host"] != host)):
                raise HomeAssistantError("Gerätekonfiguration geändert; Aktion erneut vor Ort prüfen.")
            try:
                result, outcome = await hass.async_add_executor_job(execute,host,call.service,call.data["target"],identity)
            except Exception as err:
                # A failed command does not imply the valve remained in its prior state.
                coordinator.async_set_update_error(UpdateFailed("Steuerung nicht bestätigt; Gerät prüfen."))
                _LOGGER.warning("REHAU-Aktion %s nicht bestätigt: %s", call.service, err)
                raise HomeAssistantError(str(err)) from None
            coordinator.async_set_updated_data(full_snapshot(entry.data["host"],result))
            return {"result":outcome,"control":result["control"]} if call.return_response else None
    for name, (_, mapping) in TARGETS.items():
        hass.services.async_register(DOMAIN,name,handle,schema=vol.Schema({
            vol.Optional("host"):str,
            vol.Required("confirm"):require_confirmation,
            vol.Required("target"):vol.In(list(mapping)),
        }),supports_response=SupportsResponse.OPTIONAL)
    return True

async def async_setup_entry(hass, entry):
    try:
        host = str(local_address(entry.data["host"]))
    except (ValueError, KeyError) as err:
        raise ConfigEntryError("Ungültiger alter Eintrag; bitte entfernen und neu einrichten.") from err
    identity = entry.data.get("device_identity")
    lock = asyncio.Lock()
    async def update():
        try:
            async with lock:
                if not coordinator.rehau_active or entry.data["host"] != host or entry.data.get("device_identity") != identity:
                    raise ValueError("Stale REHAU coordinator")
                data = await hass.async_add_executor_job(full_snapshot,host)
                require_identity(data, identity)
                return data
        except Exception as err:
            raise UpdateFailed(f"REHAU-Abruf fehlgeschlagen: {type(err).__name__}") from None
    coordinator = DataUpdateCoordinator(hass,_LOGGER,config_entry=entry,name="REHAU lokal",update_method=update,update_interval=timedelta(seconds=60))
    coordinator.rehau_action_lock = lock
    coordinator.rehau_active = True
    coordinator.rehau_host = host
    coordinator.rehau_identity = identity
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    hass.data.setdefault(DOMAIN,{})[entry.entry_id] = entry
    return True

async def async_unload_entry(hass, entry):
    coordinator = entry.runtime_data
    async with coordinator.rehau_action_lock:
        coordinator.rehau_active = False
        if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
            coordinator.rehau_active = (entry.data["host"] == coordinator.rehau_host
                                        and entry.data.get("device_identity") == coordinator.rehau_identity)
            return False
        hass.data.get(DOMAIN,{}).pop(entry.entry_id,None)
    return True
