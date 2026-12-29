"""Offline flow, protocol and entity identity regression; HA registry is a test double."""
import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from test_release import Device, HOST
from test_entrypoint import module, Error
from rehau_local import api, commands

ROOT = Path(__file__).resolve().parents[1] / "custom_components/rehau_local"
NEW = "192.168.250.43"
ID = "LPRG000000001"
OTHER = "LPRG000000002"

class ConfigFlow:
    def __init__(self): self.flow_id=str(id(self)); self.context={}
    def __init_subclass__(cls, **kwargs): super().__init_subclass__()
    def _get_reconfigure_entry(self): return self.entry
    async def async_set_unique_id(self, uid): self.uid = uid
    def _abort_if_unique_id_configured(self): pass
    def async_show_form(self, **kw): return {"type":"form", **kw}
    def async_abort(self, **kw): return {"type":"abort", **kw}
    def async_create_entry(self, **kw): return {"type":"create_entry", **kw}
def load(name, deps):
    with patch.dict(sys.modules, deps):
        spec = importlib.util.spec_from_file_location("rehau_local."+name, ROOT/("__init__.py" if name=="entrypoint_reload" else name+".py"))
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = "rehau_local"
        spec.loader.exec_module(mod)
    return mod

def make_entry(host=HOST, identity=None):
    data = {"host":host,"future_option":"keep"}
    if identity: data["device_identity"]=identity
    return types.SimpleNamespace(entry_id=host+"-entry", unique_id=host, title="custom title",
        state="loaded", data=data, options={"enable_control":True,"other":17},
        runtime_data=types.SimpleNamespace(rehau_active=True,rehau_action_lock=asyncio.Lock(),data={}))

def reply(identity=ID, missing=None):
    return {"status_values":{"device_identity":identity},"errors":{},"missing":missing or []}

class FlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mod=load("config_flow",{
            "voluptuous":module("voluptuous",Schema=lambda x:x,Required=lambda x,**kw:x),
            "homeassistant":module("homeassistant",config_entries=types.SimpleNamespace(ConfigFlow=ConfigFlow,OptionsFlow=object,ConfigEntryState=types.SimpleNamespace(LOADED="loaded"))),
            "homeassistant.core":module("homeassistant.core",callback=lambda fn:fn)})
        self.entry=make_entry()
        self.entries=[self.entry]
        self.progress=[]
        self.reload=AsyncMock(return_value=True)
        self.update=Mock(side_effect=lambda e,**kw:setattr(e,"data",kw["data"]))
        self.job=AsyncMock(return_value=reply())
        self.hass=types.SimpleNamespace(data={},async_add_executor_job=self.job,
           config_entries=types.SimpleNamespace(async_entries=lambda _:self.entries,async_update_entry=self.update,async_reload=self.reload,flow=types.SimpleNamespace(async_progress_by_handler=lambda _:self.progress)))
        self.flow=self.mod.RehauConfigFlow()
        self.flow.hass=self.hass; self.flow.entry=self.entry
    def inputs(self,**kw): return {"host":NEW,"device_identity":ID,"confirm_identity":True,**kw}
    async def change(self,**kw): return await self.flow.async_step_reconfigure(self.inputs(**kw))
    def unchanged(self):
        self.assertEqual(self.entry.data,{"host":HOST,"future_option":"keep"})
        self.update.assert_not_called(); self.reload.assert_not_awaited()
        self.assertTrue(self.entry.runtime_data.rehau_active)
    async def test_open_no_network(self):
        r=await self.flow.async_step_reconfigure()
        self.assertEqual(r["step_id"],"reconfigure"); self.job.assert_not_awaited(); self.unchanged()
    async def test_legacy_migration(self):
        options=self.entry.options
        r=await self.change()
        self.assertEqual(r["reason"],"reconfigure_successful")
        self.assertEqual(self.entry.data,{"host":NEW,"future_option":"keep","device_identity":ID})
        self.assertEqual(self.entry.unique_id,HOST)
        self.assertEqual(self.entry.entry_id,HOST+"-entry")
        self.assertIs(self.entry.options,options)
        self.assertEqual(self.entry.title,"custom title")
        self.job.assert_awaited_once_with(self.mod.snapshot,NEW)
        self.reload.assert_awaited_once_with(self.entry.entry_id)
        self.assertFalse(self.entry.runtime_data.rehau_active)
    async def test_confirmation_strict(self):
        for v in (False,1,"true",None):
            self.assertIn("confirm_identity",(await self.change(confirm_identity=v))["errors"])
        self.job.assert_not_awaited(); self.unchanged()
    async def test_bad_host(self):
        for host in ("8.8.8.8","127.0.0.1","http://192.168.1.1","::1","192.168.1.1:80",""):
            self.assertIn("host",(await self.change(host=host))["errors"])
        self.job.assert_not_awaited(); self.unchanged()
    async def test_bad_id(self):
        for v in ("fake","LPRG123",None,"AA:BB:CC:DD:EE:FF"):
            self.assertIn("device_identity",(await self.change(device_identity=v))["errors"])
        self.job.assert_not_awaited(); self.unchanged()
    async def test_mismatch_and_absent(self):
        for identity in (OTHER,None):
            self.job.return_value=reply(identity)
            self.assertEqual((await self.change())["errors"]["base"],"identity_mismatch")
        self.unchanged()
    async def test_partial(self):
        self.job.return_value=reply(missing=["amtime"])
        self.assertEqual((await self.change())["errors"]["base"],"incomplete_device")
        self.unchanged()
    async def test_network_failure(self):
        self.job.side_effect=TimeoutError()
        self.assertEqual((await self.change())["errors"]["base"],"cannot_connect")
        self.unchanged()
    async def test_current_host_duplicate(self):
        e=make_entry("192.168.250.44"); e.data["host"]=NEW; self.entries.append(e)
        self.assertEqual((await self.change())["errors"]["base"],"host_in_use")
        self.job.assert_not_awaited(); self.unchanged()
    async def test_reserved_legacy_host(self):
        e=make_entry(NEW); e.data["host"]="192.168.250.44"; self.entries.append(e)
        self.assertEqual((await self.change())["errors"]["base"],"host_in_use")
        self.unchanged()
    async def test_device_duplicate(self):
        self.entries.append(make_entry("192.168.250.44",ID))
        self.assertEqual((await self.change())["errors"]["base"],"device_in_use")
        self.unchanged()
    async def test_observed_legacy_duplicate(self):
        e=make_entry("192.168.250.44"); e.runtime_data.data=reply()
        self.entries.append(e)
        self.assertEqual((await self.change())["errors"]["base"],"device_in_use")
        self.unchanged()
    async def test_old_identity_conflict(self):
        self.entry.runtime_data.data=reply(OTHER)
        self.assertEqual((await self.change())["reason"],"old_identity_mismatch")
        self.unchanged()
    async def test_bound_cannot_replace(self):
        self.entry.data["device_identity"]=OTHER
        self.assertIn("device_identity",(await self.change())["errors"])
        self.update.assert_not_called()
    async def test_same_address_bind_and_noop(self):
        self.assertEqual((await self.change(host=HOST))["reason"],"reconfigure_successful")
        self.flow=self.mod.RehauConfigFlow(); self.flow.hass=self.hass; self.flow.entry=self.entry
        self.assertEqual((await self.change(host=HOST))["reason"],"no_change")
        self.reload.assert_awaited_once()
    async def test_reload_false_safe(self):
        self.reload.return_value=False
        self.assertEqual((await self.change())["reason"],"reload_failed")
        self.assertEqual(self.entry.data["host"],NEW)
        self.assertFalse(self.entry.runtime_data.rehau_active)
        self.update.assert_called_once()
    async def test_reload_exception_safe(self):
        self.reload.side_effect=RuntimeError()
        self.assertEqual((await self.change())["reason"],"reload_failed")
        self.assertEqual(self.entry.data["device_identity"],ID)
        self.assertFalse(self.entry.runtime_data.rehau_active)
    async def test_save_failed(self):
        self.update.side_effect=RuntimeError()
        self.assertEqual((await self.change())["reason"],"save_failed")
        self.assertTrue(self.entry.runtime_data.rehau_active)
        self.reload.assert_not_awaited()
        self.assertEqual(self.entry.data["host"],HOST)
    async def test_reload_true_but_not_loaded(self):
        self.entry.state="setup_retry"
        self.assertEqual((await self.change())["reason"],"reload_failed")
        self.assertFalse(self.entry.runtime_data.rehau_active)
    async def test_stale_dialog(self):
        await self.flow.async_step_reconfigure()
        self.entry.data["host"]="192.168.250.44"
        self.assertEqual((await self.change())["reason"],"configuration_changed")
        self.job.assert_not_awaited()
    async def test_concurrent_reconfigs(self):
        f=self.mod.RehauConfigFlow(); f.hass=self.hass; f.entry=self.entry
        await f.async_step_reconfigure(); await self.flow.async_step_reconfigure()
        a,b=await asyncio.gather(self.change(),f.async_step_reconfigure(self.inputs(host="192.168.250.44")))
        self.assertEqual({a["reason"],b["reason"]},{"reconfigure_successful","configuration_changed"})
        self.reload.assert_awaited_once()
    async def test_wait_for_active_command_lock(self):
        lock=self.entry.runtime_data.rehau_action_lock
        await lock.acquire()
        task=asyncio.create_task(self.change())
        await asyncio.sleep(0)
        self.update.assert_not_called()
        lock.release()
        self.assertEqual((await task)["reason"],"reconfigure_successful")
    async def test_new_setup_duplicate_current_host(self):
        self.entry.data["host"]=NEW
        r=await self.flow.async_step_user({"host":NEW})
        self.assertEqual(r["errors"]["base"],"host_in_use")
        self.job.assert_not_awaited()
    async def test_new_setup_duplicate_identity(self):
        self.entry.data["device_identity"]=ID
        r=await self.flow.async_step_user({"host":NEW})
        self.assertEqual(r["errors"]["base"],"device_in_use")
    async def test_new_setup_binds_identity(self):
        r=await self.flow.async_step_user({"host":NEW})
        self.assertEqual(r["data"],{"host":NEW,"device_identity":ID})

    async def test_pending_user_host_blocks_reconfigure(self):
        self.progress.append({"flow_id":"other","context":{"rehau_pending_binding":{"host":NEW,"device_identity":OTHER}}})
        self.assertEqual((await self.change())["errors"]["base"],"host_in_use")
        self.job.assert_not_awaited(); self.unchanged()

    async def test_pending_user_identity_blocks_reconfigure(self):
        self.progress.append({"flow_id":"other","context":{"rehau_pending_binding":{"host":"192.168.250.99","device_identity":ID}}})
        self.assertEqual((await self.change())["errors"]["base"],"device_in_use")
        self.job.assert_not_awaited(); self.unchanged()

    async def test_user_completion_gap(self):
        first=self.mod.RehauConfigFlow(); first.hass=self.hass
        result=await first.async_step_user({"host":NEW})
        self.assertEqual(result["type"],"create_entry")
        self.progress.append({"flow_id":first.flow_id,"context":first.context})
        r=await self.flow.async_step_user({"host":"192.168.250.99"})
        self.assertEqual(r["errors"]["base"],"device_in_use")
        self.progress.clear()
        second=await self.flow.async_step_user({"host":"192.168.250.99"})
        self.assertEqual(second["type"],"create_entry")

    async def test_conflict_after_probe(self):
        async def probe(*args):
            self.entries.append(make_entry(NEW,OTHER))
            return reply()
        self.job.side_effect=probe
        self.assertEqual((await self.change())["errors"]["base"],"host_in_use")
        self.unchanged()

    async def test_removed_after_probe(self):
        async def probe(*args):
            self.entries.clear()
            return reply()
        self.job.side_effect=probe
        self.assertEqual((await self.change())["reason"],"configuration_changed")
        self.unchanged()

    async def test_conflict_while_waiting_for_action_lock(self):
        lock=self.entry.runtime_data.rehau_action_lock
        await lock.acquire()
        task=asyncio.create_task(self.change())
        await asyncio.sleep(0)
        self.entries.append(make_entry(NEW,OTHER))
        lock.release()
        self.assertEqual((await task)["reason"],"configuration_changed")
        self.unchanged()

    async def test_other_entry_cannot_reconfigure_to_same_host(self):
        other=make_entry("192.168.250.44",OTHER)
        self.entries.append(other)
        f=self.mod.RehauConfigFlow(); f.hass=self.hass; f.entry=other
        await self.change()
        r=await f.async_step_reconfigure(self.inputs(device_identity=OTHER))
        self.assertEqual(r["errors"]["base"],"host_in_use")
        self.assertEqual(other.data["host"],"192.168.250.44")
        self.reload.assert_awaited_once()

    async def test_two_entries_compete_for_identity(self):
        other=make_entry("192.168.250.44")
        self.entries.append(other)
        f=self.mod.RehauConfigFlow(); f.hass=self.hass; f.entry=other
        a,b=await asyncio.gather(self.change(),f.async_step_reconfigure(self.inputs(host="192.168.250.45")))
        self.assertEqual(a["reason"],"reconfigure_successful")
        self.assertEqual(b["errors"]["base"],"device_in_use")
        self.assertEqual(other.data["host"],"192.168.250.44")
        self.reload.assert_awaited_once()

class IdentityProtocolTests(unittest.TestCase):
    def setUp(self):
        self.dev=Device()
        self.dev.status.update({"Device name":ID,"MAC address":ID})
        api._HOSTS.clear()
        for p in (patch.object(api,"build_opener",self.dev.opener),patch.object(commands,"build_opener",self.dev.opener),patch("time.sleep")):
            p.start(); self.addCleanup(p.stop)
    def test_confirmed_identity_read_only(self):
        self.assertEqual(api.snapshot(HOST)["status_values"]["device_identity"],ID)
        self.assertEqual(set(self.dev.gets),api.READ_ONLY_PATHS)
        self.assertFalse(self.dev.posts)
    def test_missing_inconsistent_invalid(self):
        for value in (OTHER,"AA:BB:CC:DD:EE:FF","LPRG123",None):
            if value is None: self.dev.status.pop("MAC address")
            else: self.dev.status["MAC address"]=value
            self.assertNotIn("device_identity",api.snapshot(HOST)["status_values"])
        self.assertFalse(self.dev.posts)
    def test_duplicate_identity_label(self):
        html="".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k,v in self.dev.status.items())
        with patch.object(api,"get",return_value=html+f"<tr><td>Device name</td><td>{ID}</td></tr>"):
            self.assertNotIn("device_identity",api.status_values(HOST))
    def test_wrong_device_no_post(self):
        with self.assertRaises(commands.CommandError): commands.execute(HOST,"set_valve","Geschlossen",OTHER)
        self.assertFalse(self.dev.posts)
    def test_identity_change_at_final_preflight(self):
        with patch.object(commands,"status_values",return_value={"device_identity":OTHER}):
            with self.assertRaisesRegex(commands.CommandError,"Letzte Vorprüfung"):
                commands.execute(HOST,"set_valve","Geschlossen",ID)
        self.assertFalse(self.dev.posts)
    def test_identity_guarded_command_simulated(self):
        self.assertEqual(commands.execute(HOST,"set_valve","Geschlossen",ID)[1],"confirmed")
        self.assertEqual(len(self.dev.posts),1)
    def test_missing_identity_blocks_write(self):
        del self.dev.status["Device name"]
        with self.assertRaises(commands.CommandError): commands.execute(HOST,"set_valve","Geschlossen",ID)
        self.assertFalse(self.dev.posts)

class RegistryTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_23_identity_and_device_url(self):
        class Coordinator:
            def __init__(self,c): self.coordinator=c
        class Sensor: pass
        class Attr:
            def __getattr__(self,k): return k
        mod=load("sensor",{
          "homeassistant.helpers.entity":module("homeassistant.helpers.entity",EntityCategory=Attr()),
          "homeassistant.components.sensor":module("homeassistant.components.sensor",SensorEntity=Sensor,SensorDeviceClass=Attr(),SensorStateClass=Attr()),
          "homeassistant.helpers.update_coordinator":module("homeassistant.helpers.update_coordinator",CoordinatorEntity=Coordinator),
          "homeassistant.helpers.device_registry":module("homeassistant.helpers.device_registry",DeviceInfo=dict)})
        entry=make_entry()
        before=[]; after=[]
        await mod.async_setup_entry(None,entry,before.extend)
        entry.data.update(host=NEW,device_identity=ID)
        await mod.async_setup_entry(None,entry,after.extend)
        self.assertEqual(len(before),23)
        self.assertEqual(len({x._attr_unique_id for x in before}),23)
        self.assertEqual([x._attr_unique_id for x in before],[x._attr_unique_id for x in after])
        for a,b in zip(before,after):
            self.assertEqual(a._attr_device_info["identifiers"],b._attr_device_info["identifiers"])
            self.assertEqual(b._attr_device_info["configuration_url"],"http://"+NEW+"/")

class ReloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_callbacks_switch_poll_and_service_target(self):
        class Coordinator:
            def __init__(self,*args,update_method,**kwargs):
                self.update_method=update_method; self.data=None
            async def async_config_entry_first_refresh(self):
                self.data=await self.update_method()
        mod=load("entrypoint_reload",{
            "voluptuous":module("voluptuous",Schema=lambda v:v,Optional=lambda v:v,Required=lambda v:v,In=lambda v:v,Invalid=Error),
            "homeassistant.const":module("homeassistant.const",Platform=types.SimpleNamespace(SENSOR="sensor")),
            "homeassistant.core":module("homeassistant.core",SupportsResponse=types.SimpleNamespace(OPTIONAL="optional")),
            "homeassistant.exceptions":module("homeassistant.exceptions",ConfigEntryError=Error,HomeAssistantError=Error),
            "homeassistant.helpers.update_coordinator":module("homeassistant.helpers.update_coordinator",DataUpdateCoordinator=Coordinator,UpdateFailed=Error)})
        entry=make_entry()
        data=reply(); data["configuration"]={}; data["control"]={}
        jobs=[]
        async def job(fn,host,*args):
            jobs.append((fn,host,*args)); return data
        manager=types.SimpleNamespace(async_forward_entry_setups=AsyncMock(),async_unload_platforms=AsyncMock(return_value=True))
        hass=types.SimpleNamespace(config_entries=manager,data={},async_add_executor_job=job)
        self.assertTrue(await mod.async_setup_entry(hass,entry))
        old=entry.runtime_data
        self.assertEqual(jobs[-1][1],HOST)
        self.assertTrue(await mod.async_unload_entry(hass,entry))
        entry.data.update(host=NEW,device_identity=ID)
        self.assertTrue(await mod.async_setup_entry(hass,entry))
        self.assertEqual(jobs[-1][1],NEW)
        self.assertIsNot(old,entry.runtime_data)
        self.assertFalse(old.rehau_active)
        with self.assertRaises(Error): await old.update_method()
        self.assertEqual(jobs[-1][1],NEW)
        data["status_values"]["device_identity"]=OTHER
        with self.assertRaises(Error): await entry.runtime_data.update_method()
        manager.async_unload_platforms.return_value=False
        entry.data["host"]=HOST
        self.assertFalse(await mod.async_unload_entry(hass,entry))
        self.assertFalse(entry.runtime_data.rehau_active)
