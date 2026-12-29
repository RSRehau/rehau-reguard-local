"""Configure and reconfigure the device without replacing its registry identity."""
import asyncio
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from .api import local_address, snapshot, valid_identity
from .const import DOMAIN

def flow_lock(hass):
    # Separate from DOMAIN, which contains only loaded entries for services.
    return hass.data.setdefault(DOMAIN + "_configuration_lock", asyncio.Lock())

class RehauConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def _conflicts(self, host, identity=None, exclude=None):
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.entry_id == exclude:
                continue
            if entry.data.get("host") == host or entry.unique_id == host:
                return "host_in_use"
            runtime = getattr(entry, "runtime_data", None)
            observed = (getattr(runtime, "data", None) or {}).get("status_values", {}).get("device_identity")
            if identity and identity in (entry.data.get("device_identity"), observed):
                return "device_in_use"
        # Creating a config entry is finalized by HA after async_create_entry
        # returns. Reserve the validated binding in the in-progress flow until
        # that flow finishes, so another IP/identity cannot slip into this gap.
        for progress in self.hass.config_entries.flow.async_progress_by_handler(DOMAIN):
            if progress["flow_id"] == self.flow_id:
                continue
            reservation = progress["context"].get("rehau_pending_binding")
            if reservation:
                if reservation["host"] == host:
                    return "host_in_use"
                if identity and reservation.get("device_identity") == identity:
                    return "device_in_use"
        return None

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                host = str(local_address(user_input["host"].strip()))
            except (ValueError, TypeError, AttributeError, KeyError):
                errors["host"] = "invalid_host"
            if not errors:
                await self.async_set_unique_id(host)
                self._abort_if_unique_id_configured()
                async with flow_lock(self.hass):
                    conflict = self._conflicts(host)
                    if conflict:
                        errors["base"] = conflict
                    else:
                        try:
                            data = await self.hass.async_add_executor_job(snapshot, host)
                        except Exception:
                            errors["base"] = "cannot_connect"
                        else:
                            identity = data["status_values"].get("device_identity")
                            conflict = self._conflicts(host, identity)
                            if conflict:
                                errors["base"] = conflict
                            else:
                                entry_data = {"host": host}
                                if identity:
                                    entry_data["device_identity"] = identity
                                self.context["rehau_pending_binding"] = dict(entry_data)
                                return self.async_create_entry(
                                    title="REHAU RE.GUARD 2.0", data=entry_data)
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("host"): str}), errors=errors)

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        old_host = entry.data["host"]
        bound = entry.data.get("device_identity")
        opening = (old_host, bound)
        if not hasattr(self, "_opening"):
            self._opening = opening
        if self._opening != opening:
            return self.async_abort(reason="configuration_changed")
        if user_input is not None:
            try:
                host = str(local_address(user_input["host"].strip()))
            except (ValueError, TypeError, AttributeError, KeyError):
                errors["host"] = "invalid_host"
            identity = user_input.get("device_identity", "")
            identity = identity.strip() if isinstance(identity, str) else ""
            if not valid_identity(identity) or (bound and identity != bound):
                errors["device_identity"] = "invalid_identity"
            if user_input.get("confirm_identity") is not True:
                errors["confirm_identity"] = "confirmation_required"
            if not errors:
                async with flow_lock(self.hass):
                    # Another dialog may have completed while this one was open.
                    if entry.data["host"] != old_host or entry.data.get("device_identity") != bound:
                        return self.async_abort(reason="configuration_changed")
                    runtime = getattr(entry, "runtime_data", None)
                    observed = (getattr(runtime, "data", None) or {}).get("status_values", {}).get("device_identity")
                    if not bound and observed and observed != identity:
                        return self.async_abort(reason="old_identity_mismatch")
                    conflict = self._conflicts(host, identity, entry.entry_id)
                    if conflict:
                        errors["base"] = conflict
                    else:
                        try:
                            data = await self.hass.async_add_executor_job(snapshot, host)
                        except Exception:
                            errors["base"] = "cannot_connect"
                        else:
                            if data["status_values"].get("device_identity") != identity:
                                errors["base"] = "identity_mismatch"
                            elif data["missing"] or data["errors"]:
                                errors["base"] = "incomplete_device"
                            elif (conflict := self._conflicts(host, identity, entry.entry_id)):
                                errors["base"] = conflict
                            else:
                                # Keep entry_id, unique_id, title, options and all other data.
                                # Await the real reload; don't report success on failure.
                                return await self._apply_host(entry, host, identity)
        schema = {
            vol.Required("host", default=old_host): str,
            vol.Required("device_identity", default=bound or ""): str,
            vol.Required("confirm_identity", default=False): bool,
        }
        return self.async_show_form(step_id="reconfigure", data_schema=vol.Schema(schema),
                                    errors=errors)

    async def _apply_host(self, entry, host, identity):
        old_data = dict(entry.data)
        if not self._binding_still_valid(entry, host, identity):
            return self.async_abort(reason="configuration_changed")
        new_data = {**old_data, "host": host, "device_identity": identity}
        if new_data == old_data:
            return self.async_abort(reason="no_change")
        # No writes may use an old runtime with newly stored connection data.
        coordinator = getattr(entry, "runtime_data", None)
        was_active = coordinator is not None and getattr(coordinator, "rehau_active", False)
        if was_active:
            async with coordinator.rehau_action_lock:
                # The executor or a pending action may have yielded. Check
                # membership, binding, other entries and runtime again.
                if (getattr(entry, "runtime_data", None) is not coordinator
                        or not self._binding_still_valid(entry, host, identity)):
                    return self.async_abort(reason="configuration_changed")
                coordinator.rehau_active = False
        try:
            self.hass.config_entries.async_update_entry(entry, data=new_data)
        except Exception:
            if dict(entry.data) == old_data:
                if coordinator is not None and getattr(entry, "runtime_data", None) is coordinator:
                    coordinator.rehau_active = was_active
                return self.async_abort(reason="save_failed")
            return self.async_abort(reason="reload_failed")
        try:
            if (await self.hass.config_entries.async_reload(entry.entry_id)
                    and entry.state is config_entries.ConfigEntryState.LOADED):
                return self.async_abort(reason="reconfigure_successful")
        except Exception:
            pass
        # Keep the new, verified identity binding. Automatically restoring an old
        # IP could contact a different device after DHCP reassignment.
        # The old runtime stays inactive; retry reload or explicitly reconfigure.
        return self.async_abort(reason="reload_failed")

    def _binding_still_valid(self, entry, host, identity):
        if not any(other is entry for other in self.hass.config_entries.async_entries(DOMAIN)):
            return False
        if (entry.data.get("host"), entry.data.get("device_identity")) != self._opening:
            return False
        runtime = getattr(entry, "runtime_data", None)
        observed = (getattr(runtime, "data", None) or {}).get("status_values", {}).get("device_identity")
        if not entry.data.get("device_identity") and observed and observed != identity:
            return False
        return not self._conflicts(host, identity, entry.entry_id)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return RehauOptionsFlow()

class RehauOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required("enable_control",default=self.config_entry.options.get("enable_control",False)):bool
        }))
