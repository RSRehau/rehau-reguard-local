"""Entry-point callback contract tests with minimal HA API doubles, not HA runtime."""
import asyncio
import importlib.util
import sys
import types
import unittest
from unittest.mock import patch, AsyncMock, Mock
from pathlib import Path
import test_release

ROOT=Path(__file__).resolve().parents[1]
def module(name,**kwargs):
    m=types.ModuleType(name)
    m.__dict__.update(kwargs)
    return m

class Error(Exception):pass

class EntrypointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        imports={
            "voluptuous":module("voluptuous",Schema=lambda x:x,Optional=lambda x:x,Required=lambda x:x,In=lambda x:x,Invalid=Error),
            "homeassistant":module("homeassistant"),
            "homeassistant.const":module("homeassistant.const",Platform=types.SimpleNamespace(SENSOR="sensor")),
            "homeassistant.core":module("homeassistant.core",SupportsResponse=types.SimpleNamespace(OPTIONAL="optional")),
            "homeassistant.exceptions":module("homeassistant.exceptions",ConfigEntryError=Error,HomeAssistantError=Error),
            "homeassistant.helpers":module("homeassistant.helpers"),
            "homeassistant.helpers.update_coordinator":module("homeassistant.helpers.update_coordinator",DataUpdateCoordinator=Mock(),UpdateFailed=Error),
        }
        with patch.dict(sys.modules,imports):
            spec=importlib.util.spec_from_file_location("rehau_local.entrypoint",ROOT/"custom_components/rehau_local/__init__.py")
            self.mod=importlib.util.module_from_spec(spec)
            self.mod.__package__="rehau_local"
            spec.loader.exec_module(self.mod)
        self.handlers={}
        self.c=types.SimpleNamespace(rehau_action_lock=asyncio.Lock(),rehau_active=True,async_set_updated_data=Mock(),async_set_update_error=Mock())
        self.entry=types.SimpleNamespace(data={"host":test_release.HOST},options={"enable_control":True},runtime_data=self.c)
        self.data={"control":{"opmode":"1","valvepos":"1","deact":"0"},"errors":{}}
        self.hass=types.SimpleNamespace(data={"rehau_local":{"e":self.entry}},auth=types.SimpleNamespace(async_get_user=AsyncMock(return_value=types.SimpleNamespace(is_admin=True))),services=types.SimpleNamespace(async_register=lambda domain,name,handler,**kwargs:self.handlers.__setitem__(name,handler)),async_add_executor_job=AsyncMock(return_value=(self.data,"confirmed")))
        await self.mod.async_setup(self.hass,{})
        self.call=types.SimpleNamespace(context=types.SimpleNamespace(user_id="user",parent_id=None),data={"target":"Offen","confirm":True},service="set_valve",return_response=True)

    async def run_action(self):return await self.handlers["set_valve"](self.call)

    async def test_only_three_actions(self):
        self.assertEqual(set(self.handlers),{"set_presence","set_valve","set_temporary_deactivation"})

    async def test_admin_opt_in(self):
        r=await self.run_action()
        self.assertEqual(r["result"],"confirmed")
        self.hass.async_add_executor_job.assert_awaited_once()
        self.c.async_set_updated_data.assert_called_once()

    async def test_read_only_default(self):
        self.entry.options={}
        with self.assertRaises(Error):await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_non_admin(self):
        self.hass.auth.async_get_user.return_value=types.SimpleNamespace(is_admin=False)
        with self.assertRaises(Error):await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_no_user(self):
        self.call.context.user_id=None
        with self.assertRaises(Error):await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_parent_context(self):
        self.call.context.parent_id="automation"
        with self.assertRaises(Error):await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_unloaded(self):
        self.c.rehau_active=False
        with self.assertRaises(Error):await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_ambiguous(self):
        self.hass.data["rehau_local"]["e2"]=types.SimpleNamespace(data={"host":"192.168.250.43"})
        with self.assertRaises(Error):await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()

    async def test_error_no_optimistic_state(self):
        self.hass.async_add_executor_job.side_effect=ValueError("uncertain")
        with self.assertRaises(Error):await self.run_action()
        self.c.async_set_update_error.assert_called_once()
        self.c.async_set_updated_data.assert_not_called()

    async def test_no_response_requested(self):
        self.call.return_response=False
        self.assertIsNone(await self.run_action())

    async def test_confirmation_identity(self):
        for v in (False,1,"true",None):
            with self.assertRaises(Error):self.mod.require_confirmation(v)
        self.assertTrue(self.mod.require_confirmation(True))

    async def test_stale_host_rejects(self):
        self.c.rehau_host=test_release.HOST; self.entry.data["host"]="192.168.250.43"
        with self.assertRaises(Error): await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()
    async def test_stale_identity_rejects(self):
        self.c.rehau_identity="LPRG000000001"; self.entry.data["device_identity"]="LPRG000000002"
        with self.assertRaises(Error): await self.run_action()
        self.hass.async_add_executor_job.assert_not_awaited()
    async def test_new_host_identity_passed(self):
        self.c.rehau_host="192.168.250.43"; self.c.rehau_identity="LPRG000000001"
        self.entry.data={"host":"192.168.250.43","device_identity":"LPRG000000001"}
        await self.run_action()
        self.hass.async_add_executor_job.assert_awaited_once_with(self.mod.execute,"192.168.250.43","set_valve","Offen","LPRG000000001")

