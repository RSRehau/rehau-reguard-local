"""Configure the local device; control requires separate opt-in."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from .api import local_address, snapshot
from .const import DOMAIN

class RehauConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                host = str(local_address(user_input["host"].strip()))
            except ValueError:
                errors["host"] = "invalid_host"
            if not errors:
                await self.async_set_unique_id(host)
                self._abort_if_unique_id_configured()
                try:
                    await self.hass.async_add_executor_job(snapshot, host)
                except Exception:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_create_entry(title="REHAU RE.GUARD 2.0", data={"host":host})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Required("host"):str}), errors=errors)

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
