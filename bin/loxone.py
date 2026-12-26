"""Werte direkt vom Miniserver lesen: Bausteine aus der Struktur (LoxAPP3.json) auswählen, Ausgänge abfragen.

Verwendet den Miniserver-Zugang, der in LoxBerry eingetragen ist. Es wird nur gelesen (…/all), nie geschaltet.
Sichtbar sind alle Bausteine, die dieser Benutzer in der Loxone-App sehen darf.
Lehnt der Miniserver die Anmeldung ab, wird pausiert: sonst sperrt er den ganzen LoxBerry aus.
"""
import base64
import html
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

PAUSE_S = (110, 15 * 60)      # after the first refusal, after every further one
TIMEOUT = 8
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{16}$")
KWH = {"kWh": 1.0, "Wh": 0.001, "MWh": 1000.0}
# types without a usable number
OHNE = {"Webpage", "Intercom", "IntercomV2", "CentralLightController", "CentralJalousie", "LightControllerV2", "Jalousie", "AudioZoneV2", "MediaClient",
        "SystemScheme", "NfcCodeTouch", "TextInput", "Radio", "AlarmClock", "Pushbutton", "Tracker", "StatusMonitor", ""}


class LoxoneError(Exception):
    pass


class Denied(LoxoneError):
    """login refused or address blocked: do not try again soon"""


def miniservers(general):
    """general.json -> {number: {"name","base","auth"}}"""
    out = {}
    for nr, m in ((general or {}).get("Miniserver") or {}).items():
        if not isinstance(m, dict) or not m.get("Ipaddress"):
            continue
        tls = str(m.get("Preferhttps") or "").lower() in ("1", "true", "on") or m.get("Transport") == "https"
        host = str(m["Ipaddress"])
        port = m.get("Porthttps") if tls else m.get("Port")
        user = m.get("Admin_raw") or urllib.parse.unquote(str(m.get("Admin") or ""))
        pw = m.get("Pass_raw") or urllib.parse.unquote(str(m.get("Pass") or ""))
        out[str(nr)] = {"name": str(m.get("Name") or "Miniserver %s" % nr),
                        "base": "%s://%s%s" % ("https" if tls else "http", "[%s]" % host if ":" in host else host, ":%s" % port if port else ""),
                        "auth": "Basic " + base64.b64encode(("%s:%s" % (user, pw)).encode("utf-8")).decode("ascii")}
    return out


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None                                      # the login must not travel to another address


def get(ms, path, timeout=TIMEOUT):
    return get_raw(ms, path, timeout).decode("utf-8", "replace")


def get_raw(ms, path, timeout=TIMEOUT):
    req = urllib.request.Request(ms["base"] + path, headers={"Authorization": ms["auth"], "User-Agent": "LoxBerry-Strommanager"})
    try:
        with urllib.request.build_opener(_Stay).open(req, timeout=timeout) as r:
            return r.read(16 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Denied("Der Miniserver lehnt die Anmeldung ab (HTTP %d). Zugang in den LoxBerry-Einstellungen prüfen." % e.code) from None
        if 300 <= e.code < 400:
            raise LoxoneError("Der Miniserver leitet um (vermutlich auf https). Bitte in den LoxBerry-Einstellungen anpassen.") from None
        raise LoxoneError("Baustein nicht gefunden" if e.code == 404 else "Miniserver: HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError) as e:
        why = getattr(e, "reason", e)
        if isinstance(why, ssl.SSLError):
            raise LoxoneError("Das Zertifikat des Miniservers passt nicht zur eingetragenen Adresse") from None
        raise LoxoneError("Miniserver nicht erreichbar (%s)" % type(why).__name__) from None


def _counter(c):
    """recorded energy counter of a meter -> [group, factor to kWh] or None"""
    for g in (c.get("statisticV2") or {}).get("groups") or []:
        for p in g.get("dataPoints") or []:
            unit = re.sub(r"[^A-Za-z]", "", str(p.get("format") or ""))
            if g.get("accumulated") and p.get("output") == "total" and unit in KWH and re.match(r"^\d+$", str(g.get("id"))):
                return [str(g["id"]), KWH[unit]]
    return None


def statistic(ms, uuid, group, since, until):
    """recorded energy per hour, binary"""
    if not UUID.match(uuid or ""):
        raise LoxoneError("Baustein ungültig")
    return get_raw(ms, "/jdev/sps/getStatistic/%s/diff/%d/%d/hour/%d" % (uuid, since, until, int(group)), 30)


def record(ms, uuid, month):
    """recorded analog value of a month (YYYYMM), XML"""
    if not UUID.match(uuid or "") or not re.match(r"^\d{6}$", month):
        raise LoxoneError("Baustein ungültig")
    return get_raw(ms, "/stats/%s.%s.xml" % (uuid, month), 30)


def parse_structure(raw, nr):
    """-> [{"ms","u","n","t","r","k","e","s","z","a"}]: number, uuid, name, type, room, category, unit, direction, recorded counter, analog values recorded?"""
    try:
        d = json.loads(raw)
        rooms, cats, controls = d.get("rooms") or {}, d.get("cats") or {}, d["controls"]
        out = []
        for uid, c in controls.items():
            if c.get("type") in OHNE or not UUID.match(uid):
                continue
            det = c.get("details") or {}
            fmt = str(det.get("actualFormat") or det.get("format") or "")
            out.append({"ms": str(nr), "u": uid, "n": str(c.get("name") or ""), "t": str(c.get("type") or ""), "r": (rooms.get(c.get("room")) or {}).get("name") or "",
                        "k": (cats.get(c.get("cat")) or {}).get("name") or "", "e": re.sub(r"%[-+0-9.]*[a-z]", "", fmt).replace("%%", "%").strip()[:10],
                        "s": str(det.get("type") or ""), "z": _counter(c), "a": bool((c.get("statistic") or {}).get("outputs"))})
        return sorted(out, key=lambda c: (c["r"].lower(), c["n"].lower()))
    except (ValueError, KeyError, AttributeError, TypeError):
        raise LoxoneError("Die Struktur des Miniservers ist nicht lesbar") from None


def number(text):
    """ "49.1°" -> 49.1 """
    m = re.match(r"^\s*(-?\d+(?:[.,]\d+)?)", str(text or ""))
    return float(m.group(1).replace(",", ".")) if m else None


def parse_all(raw):
    """answer of /all -> [(output name, value)]; the first entry "" is the main value"""
    m = re.search(r"<LL\b[^>]*?\bvalue=\"([^\"]*)\"[^>]*>", raw)
    if not m:
        raise LoxoneError("Unerwartete Antwort des Miniservers")
    code = re.search(r"\bCode=\"(\d+)\"", m.group(0))
    if code and code.group(1) != "200":
        raise LoxoneError("Baustein nicht gefunden")
    out = [("", number(html.unescape(m.group(1))))]
    for tag in re.findall(r"<output\b[^>]*>", raw):
        a = dict(re.findall(r"(\w+)=\"([^\"]*)\"", tag))
        if a.get("name"):
            out.append((html.unescape(a["name"]), number(html.unescape(a.get("value", "")))))
    return [(n, x) for n, x in out if x is not None]


MITTEL = ("raum",)                # several blocks: mean instead of sum


def outputs(ms, uuid):
    if not UUID.match(uuid or ""):
        raise LoxoneError("Baustein ungültig")
    return parse_all(get(ms, "/dev/sps/io/%s/all" % uuid))


def read(servers, jobs, getter=outputs):
    """jobs = {key: {"teile": [{"ms","uuid","aus"}], "faktor"}} -> ({key: value}, {key: error}, denied?). Every block is asked only once."""
    cache, values, errors, denied = {}, {}, {}, set()
    for key, job in jobs.items():
        total = 0.0
        try:
            for p in job["teile"]:
                nr, uid = p["ms"], p["uuid"]
                if nr not in servers:
                    raise LoxoneError("Miniserver %s ist in LoxBerry nicht eingetragen" % nr)
                if nr in denied:
                    raise Denied("Der Miniserver lehnt die Anmeldung ab")
                if (nr, uid) not in cache:
                    try:
                        cache[nr, uid] = dict(getter(servers[nr], uid))
                    except Denied:
                        denied.add(nr)
                        raise
                    except LoxoneError as e:
                        cache[nr, uid] = e
                got = cache[nr, uid]
                if isinstance(got, LoxoneError):
                    raise got
                if p.get("aus", "") not in got:
                    raise LoxoneError("%s: Ausgang „%s“ liefert keine Zahl" % (p.get("name") or "Baustein", p.get("aus") or "Hauptwert"))
                total += got[p.get("aus", "")]
            if key in MITTEL:
                total /= max(1, len(job["teile"]))
            values[key] = total * float(job.get("faktor") or 1)
        except LoxoneError as e:
            errors[key] = str(e)
    return values, errors, bool(denied)


def climate(controls, parts):
    """blocks with recorded temperatures: (inside, outside), each a control or None. parts = source of the room temperature"""
    rec = [c for c in controls if c.get("a")]
    name = lambda c: (c["r"] + " " + c["n"]).lower()  # noqa: E731
    chosen = [c for c in controls if any(c["ms"] == str(p["ms"]) and c["u"] == p["uuid"] for p in parts)]
    rooms = [c for c in rec if c["t"] in ("IRoomControllerV2", "IRoomController")]
    inside = [c for c in chosen if c in rec] or [c for c in rooms if any(w in name(c) for w in ("zentral", "haus"))] or [c for c in rooms if c["r"] in [x["r"] for x in chosen]]
    out = [c for c in rec if c["t"] == "InfoOnlyAnalog" and c["e"].startswith("°") and any(w in name(c) for w in ("außen", "aussen", "nordwand")) and not any(w in name(c) for w in ("dach", "24h", "vorlauf", "süd"))]
    out.sort(key=lambda c: "nord" not in name(c))                # the north wall gets no sun
    return inside[0] if inside else None, out[0] if out else None


def suggest(controls, cfg):
    """obvious matches -> {key: {"ms","u","aus"}}; only a proposal for the settings page"""
    out = {}

    def put(key, aus, test):
        for c in controls:
            if key not in out and test(c):
                out[key] = {"ms": c["ms"], "u": c["u"], "aus": aus}

    def has(c, *words):
        return any(w in c["n"].lower() for w in words)
    efm = lambda c: c["t"] == "EFM"  # noqa: E731
    put("grid", "Gpwr", efm)
    put("grid", "Pf", lambda c: c["t"] == "Meter" and c["s"] == "bidirectional" and has(c, "netz", "zähler", "smartmeter"))
    put("pv", "Ppwr", efm)
    put("load", "Cpwr", efm)
    put("limit", "", lambda c: c["t"] in ("ValueSelector", "Slider", "UpDownAnalog", "InfoOnlyAnalog") and has(c, "bezugsleistung", "max. bezug", "anschlussleistung"))
    put("soc", "Slvl", lambda c: c["t"] == "Meter" and c["s"] == "storage")
    put("ww", "", lambda c: c["t"] == "InfoOnlyAnalog" and c["e"].startswith("°") and has(c, "warmwasser", "boiler", "brauchwasser"))
    put("wwpower", "Pf", lambda c: c["t"] == "Meter" and has(c, "warmwasser", "boiler", "brauchwasser"))
    put("wp1", "Pf", lambda c: c["t"] == "Meter" and has(c, "heizung", "wärmepumpe") and not has(c, "warmwasser"))
    warm = lambda c: c["t"] == "InfoOnlyAnalog" and c["e"].startswith("°") and not has(c, "warmwasser", "boiler", "brauchwasser", "soll", "solar", "wq", "quelle", "sole")  # noqa: E731
    for fbh in (True, False):                                            # the circuit of the floor first, then any other
        put("heizvl", "", lambda c: warm(c) and has(c, "vorlauf") and (not fbh or has(c, "fbh", "fußboden", "fussboden")))
        put("heizrl", "", lambda c: warm(c) and has(c, "rücklauf", "ruecklauf") and (not fbh or has(c, "fbh", "fußboden", "fussboden")))
    put("wwheat", "Pf", lambda c: c["t"] == "Meter" and c.get("z") and has(c, "wärmemenge", "wärmezähler") and has(c, "warmwasser", "heißwasser", "brauchwasser", "boiler"))
    put("wpheat", "Pf", lambda c: c["t"] == "Meter" and c.get("z") and has(c, "wärmemenge", "wärmezähler") and has(c, "heizung", "wärmepumpe", "fußboden", "fbh"))
    for wohn in (("wohnzimmer",), ("wohn", "küche", "esszimmer")):          # the room that counts most
        put("raum", "", lambda c: c["t"] == "InfoOnlyAnalog" and c["e"].startswith("°") and any(w in (c["r"] + " " + c["n"]).lower() for w in wohn) and has(c, "temperatur") and not has(c, "soll", "außen", "vorlauf", "boden"))
    wash = [{"ms": c["ms"], "u": c["u"], "aus": "Pf"} for c in controls if c["t"] == "Meter" and c["e"].startswith("kW") and has(c, "waschmaschine", "trockner", "geschirrspüler", "spülmaschine")][:12]
    if wash:                                                             # all of them together
        out["waschen"] = dict(wash[0], teile=wash)
    put("autos", "Cp", lambda c: c["t"] == "WallboxManager")
    put("presence", "P", lambda c: c["t"] == "CentralPresence")
    for i in ("1", "2"):
        car = str(cfg.get("car%s_name" % i) or "").lower()
        if not car or car.startswith("auto "):
            continue
        here = lambda c, car=car: car in c["n"].lower() or car in c["r"].lower()  # noqa: E731
        put("soc" + i, "", lambda c: c["t"] == "InfoOnlyAnalog" and c["e"] == "%" and here(c) and has(c, "ladezustand", "ladestand", "soc") and not has(c, "ziel"))
        for word in ("ziel-ladezustand", "ladeziel", "ziel-soc", "ladelimit"):
            put("ziel" + i, "", lambda c: c["t"] in ("InfoOnlyAnalog", "ValueSelector", "Slider", "UpDownAnalog") and c["e"] == "%" and here(c) and has(c, word))
        put("home" + i, "", lambda c: c["t"] in ("TextState", "InfoOnlyDigital", "Switch") and here(c) and has(c, "anwesen", "zuhause", "daheim"))
    return out
