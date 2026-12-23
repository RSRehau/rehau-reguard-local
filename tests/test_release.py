"""Offline end-to-end protocol regression. Network access is replaced at opener boundary."""
import copy
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch, Mock
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
pkg=types.ModuleType("rehau_local")
pkg.__path__=[str(ROOT/"custom_components"/"rehau_local")]
sys.modules["rehau_local"]=pkg
from rehau_local import api, commands, settings

HOST="192.168.250.42"  # Synthetic address, never contacted.

def selection(key,value,options):
    return '<select name="'+key+'">'+''.join(f'<option value="{v}"'+(' selected' if v==value else '')+'>'+v+'</option>' for v in sorted(options))+'</select>'

class Device:
    def __init__(self):
        self.control={"valvepos":"1","opmode":"1","deact":"0"}
        self.config={"presflow":360,"presvol":400,"prestime":30,"absflow":198,"absvol":10,"abstime":1,"deactime":1,"deact":"0","amtime":24,"amreact":"0","amchange":"0"}
        self.status={"Total consumption":"123.4","Flow":"0","Pressure":"4.2","Temperature":"15","Last error code":"0","System event code":"0","Backup battery level":"100","FW version":commands.FIRMWARE}
        self.posts=[]
        self.gets=[]
        self.lag=0
        self.pending=None
        self.ignore=False
        self.post_error=False
        self.missing_page=None
        self.preflight_change=False
        self.after_change=False

    def opener(self,proxy,redirect):
        assert proxy.proxies=={} and isinstance(redirect,api.NoRedirect)
        return self

    def open(self,req,timeout):
        assert timeout==6
        u=urlsplit(req.full_url)
        assert u.hostname==HOST and u.scheme=="http" and not u.query and not u.fragment
        path=u.path
        if req.get_method()=="POST":
            self.posts.append((path,{k:v[0] for k,v in parse_qs(req.data.decode()).items()}))
            if not self.ignore:
                self.pending=self.posts[-1]
                if not self.lag:
                    self.apply()
            if self.post_error:
                raise ConnectionResetError("uncertain")
            html="OK"
        else:
            assert req.get_method()=="GET" and req.data is None
            self.gets.append(path)
            if path==self.missing_page:
                raise OSError("page unavailable")
            if path=="/configure.html":
                if self.pending:
                    if self.lag:
                        self.lag-=1
                    else:
                        self.apply()
                if self.preflight_change and self.gets.count(path)==2:
                    self.config["amtime"]=48
                html=''.join(f'<input name="{k}" value="{v}">' for k,v in self.config.items() if k in settings.NUM)
                html+=''.join(selection(k,v,settings.SELECT[k]) for k,v in self.config.items() if k in settings.SELECT)
            elif path=="/control.html":
                html=''.join(selection(k,v,api.VALID[k]) for k,v in self.control.items())
            elif path=="/status.html":
                html=''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k,v in self.status.items())
            else:
                raise AssertionError(path)
        res=Mock()
        res.read.return_value=html.encode()
        res.headers.get_content_charset.return_value="utf-8"
        res.__enter__=Mock(return_value=res)
        res.__exit__=Mock(return_value=False)
        return res

    def apply(self):
        path,payload=self.pending
        if path=="/control.html":
            self.control.update(payload)
        else:
            self.control["deact"]=self.config["deact"]=payload["deact"]
            self.config["deactime"]=int(payload["deactime"])
        if self.after_change:
            self.config["amtime"]=48
        self.pending=None

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.dev=Device()
        api._HOSTS.clear()
        for p in (patch.object(api,"build_opener",self.dev.opener),patch.object(commands,"build_opener",self.dev.opener),patch("time.sleep")):
            p.start()
            self.addCleanup(p.stop)

    def perform(self,action,target):
        return commands.execute(HOST,action,target)

    def test_read(self):
        d=api.snapshot(HOST)
        self.assertEqual(d["control"],self.dev.control)
        self.assertEqual(d["configuration"],self.dev.config)
        self.assertEqual(d["missing"],[])
        self.assertEqual(d["status_values"]["gesamtverbrauch"],"123.4")
        self.assertFalse(self.dev.posts)

    def test_partial(self):
        self.dev.missing_page="/control.html"
        d=api.snapshot(HOST,partial=True)
        self.assertIn("control",d["errors"])
        self.assertEqual(d["control"],{})
        self.assertTrue(d["configuration"])
        self.assertTrue(d["status_values"])

    def test_presence_roundtrip(self):
        baseline=copy.deepcopy(self.dev.config)
        for t,mode in (("Abwesend","0"),("Anwesend","1")):
            d,out=self.perform("set_presence",t)
            self.assertEqual(out,"confirmed")
            self.assertEqual(d["control"],{"valvepos":"1","opmode":mode,"deact":"0"})
            self.assertEqual(self.dev.posts[-1],("/control.html",d["control"]))
            self.assertEqual(d["configuration"],baseline)
        self.assertEqual(len(self.dev.posts),2)

    def valve_cycle(self,mode):
        self.dev.control["opmode"]=mode
        self.dev.lag=2
        for t,v in (("Geschlossen","0"),("Offen","1")):
            d,out=self.perform("set_valve",t)
            self.assertEqual(out,"confirmed")
            self.assertEqual(d["control"],{"valvepos":v,"opmode":mode,"deact":"0"})
            self.assertEqual(self.dev.posts[-1],("/control.html",d["control"]))
        self.assertEqual(len(self.dev.posts),2)

    def test_valve_home(self):self.valve_cycle("1")
    def test_valve_away(self):self.valve_cycle("0")

    def deact_cycle(self,mode,duration):
        self.dev.control["opmode"]=mode
        self.dev.config["deactime"]=duration
        for t,v in (("Temporär","1"),("Reaktivieren","0")):
            d,out=self.perform("set_temporary_deactivation",t)
            self.assertEqual(out,"confirmed")
            self.assertEqual(d["control"],{"valvepos":"1","opmode":mode,"deact":v})
            self.assertEqual(d["configuration"]["deactime"],duration)
            self.assertEqual(self.dev.posts[-1],("/configure.html",{"deact":v,"deactime":str(duration)}))
        self.assertEqual(len(self.dev.posts),2)

    def test_deact_home(self):self.deact_cycle("1",1)
    def test_deact_away(self):self.deact_cycle("0",1)
    def test_duration_not_hardcoded(self):self.deact_cycle("0",3)

    def test_reactivate_after_app_change(self):
        self.perform("set_temporary_deactivation","Temporär")
        self.dev.config["deactime"]=2
        d,out=self.perform("set_temporary_deactivation","Reaktivieren")
        self.assertEqual(out,"confirmed")
        self.assertEqual(d["configuration"]["deactime"],2)

    def test_reactivation_alarm_flow(self):
        self.dev.control["deact"]=self.dev.config["deact"]="1"
        self.dev.status["Last error code"]="7"
        self.dev.status["Flow"]="180"
        self.assertEqual(self.perform("set_temporary_deactivation","Reaktivieren")[1],"confirmed")

    def test_alarm_blocks_valve(self):
        self.dev.control["valvepos"]="0"
        self.dev.status["Last error code"]="7"
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Offen")
        self.assertFalse(self.dev.posts)

    def test_event_blocks_open(self):
        self.dev.control["valvepos"]="0"
        self.dev.status["System event code"]="7"
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Offen")
        self.assertFalse(self.dev.posts)

    def test_active_flow_blocks_start(self):
        self.dev.status["Flow"]="180"
        with self.assertRaises(commands.CommandError):self.perform("set_temporary_deactivation","Temporär")
        self.assertFalse(self.dev.posts)

    def test_invalid_flow(self):
        for v in ("NaN","Inf","bogus","-1"):
            self.dev.status["Flow"]=v
            with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertFalse(self.dev.posts)

    def test_unknown_firmware(self):
        self.dev.status["FW version"]="unknown"
        self.assertEqual(api.snapshot(HOST)["status_values"]["firmware"],"unknown")
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertFalse(self.dev.posts)

    def test_missing_data_blocks(self):
        del self.dev.config["amtime"]
        with self.assertRaises(commands.CommandError):self.perform("set_presence","Abwesend")
        self.assertFalse(self.dev.posts)

    def test_conflicting_deact_blocks(self):
        self.dev.config["deact"]="1"
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertFalse(self.dev.posts)

    def test_permanent_not_writable(self):
        for v in ("Permanent","duration"):
            with self.assertRaises(commands.CommandError):self.perform("set_temporary_deactivation",v)
        self.dev.control["deact"]=self.dev.config["deact"]="2"
        with self.assertRaises(commands.CommandError):self.perform("set_temporary_deactivation","Reaktivieren")
        self.assertFalse(self.dev.posts)

    def test_closed_presence_not_tested(self):
        self.dev.control["valvepos"]="0"
        with self.assertRaises(commands.CommandError):self.perform("set_presence","Abwesend")
        self.assertFalse(self.dev.posts)

    def test_closed_deactivation_not_tested(self):
        self.dev.control["valvepos"]="0"
        with self.assertRaises(commands.CommandError):self.perform("set_temporary_deactivation","Temporär")
        self.assertFalse(self.dev.posts)

    def test_automatik_on_does_not_block_away(self):
        self.dev.config["amchange"]="1"
        self.valve_cycle("0")
        self.assertEqual(self.dev.config["amchange"],"1")

    def test_noop_no_post(self):
        self.assertEqual(self.perform("set_valve","Offen")[1],"already_set")
        self.assertFalse(self.dev.posts)

    def test_config_conflict_before_post(self):
        self.dev.preflight_change=True
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertFalse(self.dev.posts)

    def test_post_error_no_retry(self):
        self.dev.post_error=True
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertEqual(len(self.dev.posts),1)
        self.assertEqual(self.dev.control["valvepos"],"0") # POST reached device despite error.
        self.assertGreater(api._host_state(HOST)["cooldown"],0)

    def test_no_confirmation_no_retry(self):
        self.dev.ignore=True
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertEqual(len(self.dev.posts),1)

    def test_unrelated_change_no_success(self):
        self.dev.after_change=True
        with self.assertRaises(commands.CommandError):self.perform("set_valve","Geschlossen")
        self.assertEqual(len(self.dev.posts),1)

    def test_unsupported_commands(self):
        for name in ("set_limits","set_absence_assistant","leak_test","set_duration"):
            with self.assertRaises(commands.CommandError):self.perform(name,"1")
        self.assertFalse(self.dev.posts)

    def test_duration_invalid(self):
        for d in (0,1.5):
            self.dev.config["deactime"]=d
            with self.assertRaises(commands.CommandError):self.perform("set_temporary_deactivation","Temporär")
        self.assertFalse(self.dev.posts)

    def _split_transition(self, mode, first_page, target, desired):
        self.dev.control["opmode"]=mode
        old="0" if target=="1" else "1"
        self.dev.control["deact"]=self.dev.config["deact"]=old
        original=api.snapshot(HOST)
        mixed=copy.deepcopy(original)
        mixed[first_page]["deact"]=target
        final=copy.deepcopy(original)
        final["control"]["deact"]=final["configuration"]["deact"]=target
        with patch.object(commands,"snapshot",side_effect=[original,mixed,final]) as reads:
            result,out=self.perform("set_temporary_deactivation",desired)
        self.assertEqual(out,"confirmed")
        self.assertEqual(result,final)
        self.assertEqual(reads.call_count,3)
        self.assertEqual(len(self.dev.posts),1)

    def test_split_deact_control_first(self):
        self._split_transition("0","control","1","Temporär")

    def test_split_deact_config_first(self):
        self._split_transition("1","configuration","1","Temporär")

    def test_split_reactivation(self):
        self._split_transition("0","control","0","Reaktivieren")

    def test_split_never_consistent(self):
        original=api.snapshot(HOST)
        mixed=copy.deepcopy(original)
        mixed["configuration"]["deact"]="1"
        with patch.object(commands,"snapshot",side_effect=[original,mixed,mixed,mixed]):
            with self.assertRaisesRegex(commands.CommandError,"Rücklesung 3/3"):
                self.perform("set_temporary_deactivation","Temporär")
        self.assertEqual(len(self.dev.posts),1)

    def test_split_duration_changed_aborts(self):
        original=api.snapshot(HOST)
        mixed=copy.deepcopy(original)
        mixed["configuration"].update(deact="1",deactime=2)
        with patch.object(commands,"snapshot",side_effect=[original,mixed]):
            with self.assertRaisesRegex(commands.CommandError,"Unerwartete Zustandsänderung"):
                self.perform("set_temporary_deactivation","Temporär")
        self.assertEqual(len(self.dev.posts),1)

    def test_split_alarm_aborts(self):
        original=api.snapshot(HOST)
        mixed=copy.deepcopy(original)
        mixed["configuration"]["deact"]="1"
        mixed["status_values"]["fehlercode"]="7"
        with patch.object(commands,"snapshot",side_effect=[original,mixed]):
            with self.assertRaisesRegex(commands.CommandError,"Fehler/Ereignis"):
                self.perform("set_temporary_deactivation","Temporär")
        self.assertEqual(len(self.dev.posts),1)

    def test_post_error_stage(self):
        from urllib.error import HTTPError
        with patch.object(commands,"_post",side_effect=HTTPError("http://"+HOST,500,"Test",None,None)) as post:
            with self.assertRaisesRegex(commands.CommandError,"POST /configure.html: HTTP 500"):
                self.perform("set_temporary_deactivation","Temporär")
        post.assert_called_once()

    def test_preflight_error_stage(self):
        self.dev.preflight_change=True
        with self.assertRaisesRegex(commands.CommandError,"Letzte Vorprüfung"):
            self.perform("set_temporary_deactivation","Temporär")
        self.assertFalse(self.dev.posts)

    def test_api_path_allowlist(self):
        for path in ("/restart.html","/control.html?x=1","/control.html#x"):
            with self.assertRaises(ValueError):api.request(HOST,path)
        for path in api.READ_ONLY_PATHS:
            with self.assertRaises(ValueError):api.request(HOST,path,b"valvepos=0")
        self.assertFalse(self.dev.gets)
        self.assertFalse(self.dev.posts)

    def test_invalid_host(self):
        for h in ("8.8.8.8","127.0.0.1","169.254.1.1","0.0.0.0","SIMULATION","http://192.168.1.1","192.168.1.1:8080"):
            with self.assertRaises(ValueError):api.request(h,"/status.html")
        self.assertFalse(self.dev.gets)

    def test_parser_duplicate(self):
        self.assertNotIn("presflow",settings.parse('<input name="presflow" value="10"><input name="presflow" value="20">')[0])
        with self.assertRaises(ValueError):api.parse_control(selection("valvepos","0",api.VALID["valvepos"])*2)

    def test_post_allowlist(self):
        for path,payload in (("/restart.html",{}),("/configure.html",{"presvol":"10"}),("/configure.html",{"deact":"2","deactime":"1"}),("/control.html",{"deact":"1","valvepos":"1","opmode":"1"})):
            with self.assertRaises(commands.CommandError):commands._post(HOST,path,payload)
        self.assertFalse(self.dev.posts)

if __name__=="__main__":unittest.main(verbosity=2)
