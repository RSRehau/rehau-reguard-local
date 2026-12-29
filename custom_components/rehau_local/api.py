"""Local read-only HTTP transport."""
from html.parser import HTMLParser
from urllib.request import HTTPRedirectHandler,ProxyHandler,Request,build_opener
from urllib.error import URLError
from threading import RLock,Lock
import time
import re
from ipaddress import IPv4Address, IPv4Network
from .settings import parse,KEYS
READ_ONLY_PATHS=frozenset({"/status.html","/control.html","/configure.html"})
VALID={"valvepos":{"0","1"},"opmode":{"0","1"},"deact":{"0","1","2"}}
class ControlParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.current = None
        self.selected = {}
        self.seen = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "select":
            self.current = attrs.get("name")
            if self.current in VALID:
                if self.current in self.seen:
                    raise ValueError("Doppeltes Steuerungsfeld")
                self.seen.add(self.current)
        elif tag == "option" and self.current in VALID and "selected" in attrs:
            if "disabled" in attrs:
                raise ValueError("Ausgewählte Option deaktiviert")
            if self.current in self.selected:
                raise ValueError("Mehrere ausgewählte Optionen")
            self.selected[self.current] = attrs.get("value")

    def handle_endtag(self, tag):
        if tag == "select":
            self.current = None


def parse_control(html):
    parser = ControlParser()
    parser.feed(html)
    parser.close()
    if any(parser.selected.get(key) not in values for key, values in VALID.items()):
        raise ValueError("Unvollständige oder unbekannte Steuerungswerte")
    return parser.selected



def local_address(host):
    address=IPv4Address(host)
    if not any(address in IPv4Network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise ValueError("Private IPv4 address required")
    return address

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None
def _request_once(host,path,payload=None):
    if payload is not None:
        raise ValueError("GET transport does not permit writes.")
    if path not in READ_ONLY_PATHS:raise ValueError("Read-only page not approved")
    address=local_address(host)
    opener=build_opener(ProxyHandler({}),NoRedirect())
    with opener.open(Request(f"http://{address}{path}",data=payload,method="GET",headers={"Cache-Control":"no-cache","Connection":"close"}),timeout=6) as r:
        b=r.read(262145)
        if len(b)>262144:raise ValueError("Response too large")
        return b.decode(r.headers.get_content_charset() or "utf-8",errors="replace")
_GUARD=Lock()
_HOSTS={}
def _host_state(host):
    with _GUARD:return _HOSTS.setdefault(host,{"lock":RLock(),"last":0.0,"cooldown":0.0})
def _reset(err):
    return isinstance(err,ConnectionResetError) or isinstance(err,URLError) and isinstance(err.reason,ConnectionResetError)
def request(host,path,payload=None):
    if payload is not None:
        raise ValueError("GET transport does not permit writes.")
    if path not in READ_ONLY_PATHS:raise ValueError("Read-only page not approved")
    host=str(local_address(host))
    # Serialize short HTTP exchanges to avoid overlapping device requests.
    state=_host_state(host)
    with state["lock"]:
        if time.monotonic()<state["cooldown"]:
            raise ConnectionResetError("REHAU-Verbindung zurückgesetzt – kurze Abrufpause.")
        def once():
            wait=.35-(time.monotonic()-state["last"])
            if wait>0:time.sleep(wait)
            try:return _request_once(host,path,payload)
            finally:state["last"]=time.monotonic()
        try:return once()
        except Exception as err:
            if not _reset(err):raise
            # Only one retry of a read.
            time.sleep(2)
            try:return once()
            except Exception as next_err:
                if _reset(next_err):state["cooldown"]=time.monotonic()+15
                raise
def get(host,path):return request(host,path)
class TableParser(HTMLParser):
    def __init__(self):super().__init__();self.row=None;self.cell=None;self.data={};self.duplicates=set()
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.row=[]
        elif tag=="td" and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag=="td" and self.row is not None and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        elif tag=="tr" and self.row is not None:
            if len(self.row)>=2:
                key=self.row[0].lower()
                if key in self.data:self.duplicates.add(key)
                self.data[key]=self.row[1]
            self.row=None;self.cell=None
def valid_identity(value):
    """Only the documented LPRG device identifier, not a MAC address."""
    return isinstance(value, str) and re.fullmatch(r"LPRG[0-9]{9}", value) is not None

def require_identity(data, expected):
    if expected and data.get("status_values", {}).get("device_identity") != expected:
        raise ValueError("REHAU device identity missing or different")

def status_values(host):
    p=TableParser();p.feed(get(host,"/status.html"));p.close()
    keys={"total consumption":"gesamtverbrauch","flow":"durchfluss","pressure":"druck","temperature":"temperatur","last error code":"fehlercode","system event code":"ereigniscode","backup battery level":"backup_batterie","fw version":"firmware"}
    status={v:p.data[k] for k,v in keys.items() if k in p.data and k not in p.duplicates}
    if not all(k in status for k in ("gesamtverbrauch","durchfluss","druck","temperatur","fehlercode","ereigniscode")):raise ValueError("Status page incomplete")
    name, mac_label = p.data.get("device name"), p.data.get("mac address")
    if (valid_identity(name) and name == mac_label
            and not {"device name", "mac address"} & p.duplicates):
        status["device_identity"] = name
    return status

def snapshot(host,partial=False):
    # No stale data substituted for a failed section. Config flow still requires all three.
    errors={};data={"status_values":{},"control":{},"configuration":{},"missing":sorted(KEYS)}
    for section,reader in (("configuration",lambda:parse(get(host,"/configure.html"))),("status_values",lambda:status_values(host)),("control",lambda:parse_control(get(host,"/control.html")))):
        try:
            value=reader()
            if section=="configuration":
                values,missing=value
                if not values:raise ValueError("Configuration page incomplete")
                data.update(configuration=values,missing=missing)
            else:data[section]=value
        except Exception as err:
            if not partial:raise
            errors[section]=f"{type(err).__name__}: {str(err)[:120]}"
    data["errors"]=errors
    return data
