"""One explicit local command, with live preflight and bounded readback.

No retries of writes. No automatic valve opening or protection changes.
"""
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
import math
import time
from .api import local_address, snapshot, get, parse_control, NoRedirect, _host_state, require_identity, status_values
from .settings import KEYS, parse

FIRMWARE = "2.7.2 $3100.1021 2 19"
TARGETS = {
    "set_presence": ("opmode", {"Anwesend": "1", "Abwesend": "0"}),
    "set_valve": ("valvepos", {"Offen": "1", "Geschlossen": "0"}),
    "set_temporary_deactivation": ("deact", {"Temporär": "1", "Reaktivieren": "0"}),
}

class CommandError(ValueError):
    pass

def _validate(data, *, allow_deact_transition=False):
    c, g, s = (data[k] for k in ("control", "configuration", "status_values"))
    if data["errors"] or data["missing"] or set(g) != KEYS:
        raise CommandError(f"Gerätedaten unvollständig: fehlend={data['missing']}; Lesefehler={data['errors']}")
    if s.get("firmware") != FIRMWARE:
        raise CommandError("Firmware nicht für Schreibzugriffe geprüft.")
    if set(c) != {"valvepos", "opmode", "deact"} or c["valvepos"] not in ("0","1") or c["opmode"] not in ("0","1") or c["deact"] not in ("0","1","2") or g["deact"] not in ("0","1","2") or (not allow_deact_transition and c["deact"] != g["deact"]):
        raise CommandError(f"Steuerungswerte widersprüchlich: control={c}; config.deact={g.get('deact')}")
    return c, g, s

def _plan(data, action, desired):
    c, g, s = _validate(data)
    if action not in TARGETS or desired not in TARGETS[action][1]:
        raise CommandError("Nicht unterstützte Aktion.")
    field, values = TARGETS[action]
    target = values[desired]
    if c[field] == target:
        return None
    if c["deact"] == "2":
        raise CommandError("Permanente Deaktivierung: Hersteller-App verwenden.")
    reactivating = field == "deact" and target == "0"
    if not reactivating:
        if s.get("fehlercode") != "0" or s.get("ereigniscode") != "0":
            raise CommandError("Fehler/Ereignis gemeldet – Hersteller-App vor Ort prüfen.")
        try:
            flow = float(str(s["durchfluss"]).replace(",","."))
        except (ValueError, KeyError) as err:
            raise CommandError("Durchfluss nicht lesbar.") from err
        if not math.isfinite(flow) or flow != 0:
            raise CommandError("Wasserentnahme aktiv oder Durchfluss unbekannt.")
    if field != "deact" and c["deact"] != "0":
        raise CommandError("Zuerst temporäre Deaktivierung beenden.")
    if field != "valvepos" and c["valvepos"] != "1":
        raise CommandError("Dieser Übergang ist bei geschlossenem Ventil nicht geprüft.")
    expected = {**c, field: target}
    if field == "deact":
        duration = g["deactime"]
        if type(duration) is not int or duration <= 0:
            raise CommandError("Gespeicherte Dauer nicht eindeutig lesbar.")
        # Only the existing duration is transmitted; there is no duration input.
        return "/configure.html", {"deactime": str(duration), "deact": target}, expected, {**g,"deact":target}
    return "/control.html", expected.copy(), expected, g.copy()

def _post(host, path, payload):
    """Private transport, called only after plan and live preflight."""
    host = str(local_address(host))
    if path == "/control.html":
        if set(payload) != {"valvepos","opmode","deact"} or payload["deact"] != "0" or payload["valvepos"] not in ("0","1") or payload["opmode"] not in ("0","1"):
            raise CommandError("Ungültiges Steuerformular.")
    elif path == "/configure.html":
        if set(payload) != {"deactime","deact"} or payload["deact"] not in ("0","1") or not payload["deactime"].isascii() or not payload["deactime"].isdigit() or int(payload["deactime"]) <= 0:
            raise CommandError("Ungültiges Deaktivierungsformular.")
    else:
        raise CommandError("Schreibpfad nicht freigegeben.")
    state = _host_state(host)
    if time.monotonic() < state["cooldown"]:
        raise CommandError("Abrufpause aktiv.")
    wait = .35 - (time.monotonic() - state["last"])
    if wait > 0:
        time.sleep(wait)
    req = Request(f"http://{host}{path}", data=urlencode(payload).encode("ascii"),
                  method="POST", headers={"Content-Type":"application/x-www-form-urlencoded","Cache-Control":"no-cache","Connection":"close"})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=6) as response:
            if len(response.read(262145)) > 262144:
                raise CommandError("Antwort zu groß.")
    finally:
        state["last"] = time.monotonic()

def execute(host, action, desired, expected_identity=None):
    host = str(local_address(host))
    state = _host_state(host)
    with state["lock"]:
        try:
            before = snapshot(host, partial=True)
            require_identity(before, expected_identity)
            plan = _plan(before, action, desired)
        except Exception as err:
            raise CommandError(f"Vorprüfung: {err}; kein Schreibbefehl.") from err
        if plan is None:
            return before, "already_set"
        path, payload, expected, config = plan
        try:
            # A concurrent app update before sending aborts instead of being overwritten.
            if parse(get(host,"/configure.html")) != (before["configuration"], []) or parse_control(get(host,"/control.html")) != before["control"]:
                raise CommandError("Gerätezustand wurde vor dem Senden geändert.")
            if expected_identity:
                require_identity({"status_values": status_values(host)}, expected_identity)
        except Exception as err:
            raise CommandError(f"Letzte Vorprüfung: {err}; kein Schreibbefehl.") from err
        try:
            _post(host, path, payload)
        except Exception as err:
            state["cooldown"] = time.monotonic() + 15
            detail = f"HTTP {err.code}" if isinstance(err, HTTPError) else type(err).__name__
            raise CommandError(f"POST {path}: {detail}; Schreibantwort unklar. Nicht wiederholen; tatsächlichen Zustand am Gerät/in der App prüfen.") from err
        # The two device pages may be captured at different instants. Only a
        # deact transition between the old and requested values may be transient.
        is_deact = action == "set_temporary_deactivation"
        last = "keine Rücklesung"
        for attempt, delay in enumerate((2,3,5), 1):
            time.sleep(delay)
            try:
                after = snapshot(host,partial=True)
                require_identity(after, expected_identity)
                c,g,s = _validate(after, allow_deact_transition=is_deact)
                last = (f"control={c}; config.deact={g['deact']}; "
                        f"deactime={g['deactime']}; Fehlercode={s.get('fehlercode')}; "
                        f"Ereigniscode={s.get('ereigniscode')}")
                if (is_deact and desired != "Reaktivieren") or (not is_deact and c == expected and g == config):
                    if s.get("fehlercode") != "0" or s.get("ereigniscode") != "0":
                        raise CommandError("Fehler/Ereignis beim Rücklesen.")
                if c == expected and g == config:
                    return after, "confirmed"
                if is_deact:
                    # Only the single targeted field can lag, on either page.
                    # All other fields must be exactly unchanged, including duration.
                    allowed = {before["control"]["deact"], expected["deact"]}
                    if (c["deact"] not in allowed or g["deact"] not in allowed
                        or {k:v for k,v in c.items() if k != "deact"} != {k:v for k,v in expected.items() if k != "deact"}
                        or {k:v for k,v in g.items() if k != "deact"} != {k:v for k,v in config.items() if k != "deact"}):
                        raise CommandError("Unerwartete Zustandsänderung.")
                elif c != before["control"] or g != before["configuration"]:
                    raise CommandError("Unerwartete Zustandsänderung.")
            except Exception as err:
                raise CommandError(f"Rücklesung {attempt}/3: {err}; {last}. Zielzustand nicht eindeutig bestätigt. Keine Wiederholung; App/Gerät vor Ort prüfen.") from err
        raise CommandError(f"Rücklesung 3/3: Zielzustand nicht bestätigt; {last}. Keine Wiederholung; App/Gerät vor Ort prüfen.")
