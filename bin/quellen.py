"""Quellen der Messwerte: woher Netz, PV, Speicher, Warmwasser, Wärmepumpen, Autos und Anwesenheit kommen.

baustein    Baustein aus der Struktur des Miniservers, jede Minute gelesen (siehe loxone.py)
loxone      ein Virtueller Ausgang schickt den Wert an api.php?ingest=<key> (sofort bei Änderung, am genauesten)
mqtt        Topic am MQTT-Broker des LoxBerry, alle 5 Minuten gelesen (der Wert sollte "retained" sein)
http        Adresse im Heimnetz, die eine Zahl oder JSON liefert (z. B. Shelly), alle 5 Minuten gelesen
stellantis  Plugin Stellantis (nur Auto 2); ohne das Plugin gilt der Wert aus Loxone
aus         nicht verwenden
Es wird nur gelesen, nie geschaltet.
"""
import concurrent.futures
import json
import re
import time
import urllib.request

import loxone

TYPES = ("baustein", "loxone", "mqtt", "http", "stellantis", "aus")
# key, device, label, unit, smallest and largest plausible value
KEYS = [
    ("grid", "Netz", "Netzleistung (+ Bezug, − Lieferung)", "kW", -500, 500),
    ("limit", "Netz", "Max. Bezugsleistung", "kW", 0, 500),
    ("load", "Netz", "Hausverbrauch gesamt", "kW", 0, 500),
    ("pv", "PV", "PV-Leistung", "kW", -1, 500),
    ("soc", "Speicher", "Ladestand Hausspeicher", "%", 0, 100),
    ("ww", "Warmwasser", "Temperatur im Speicher", "°C", 0, 100),
    ("wwpower", "Warmwasser", "Leistung Warmwasserbereitung", "kW", 0, 50),
    ("wp1", "Wärmepumpen", "Leistung Wärmepumpe 1", "kW", 0, 100),
    ("wp2", "Wärmepumpen", "Leistung Wärmepumpe 2", "kW", 0, 100),
    ("soc1", "E-Autos", "Ladestand Auto 1", "%", 0, 100),
    ("home1", "E-Autos", "Auto 1 zuhause (1/0)", "", 0, 1),
    ("soc2", "E-Autos", "Ladestand Auto 2", "%", 0, 100),
    ("home2", "E-Autos", "Auto 2 zuhause (1/0)", "", 0, 1),
    ("autos", "E-Autos", "Ladeleistung aller Wallboxen", "kW", 0, 200),
    ("presence", "Anwesenheit", "Jemand zuhause (1/0)", "", 0, 1),
    ("persons", "Anwesenheit", "Anzahl Personen zuhause", "", 0, 50),
]
NAMES = [k[0] for k in KEYS]
STANDARD = {"soc2": "stellantis", "home2": "stellantis", "wp2": "aus"}
DEFAULTS = {"quellen": {}, "wp1_name": "Wärmepumpe", "wp2_name": "Wärmepumpe 2"}
HTTP_TIMEOUT = 4
MQTT_WAIT = 3.0
MAX_TEILE = 12
EINZELN = ("grid", "limit", "load", "soc", "ww", "soc1", "soc2", "home1", "home2", "presence")     # adding up makes no sense


def typ(cfg, key):
    t = ((cfg.get("quellen") or {}).get(key) or {}).get("typ")
    return t if t in TYPES else STANDARD.get(key, "loxone")


def from_loxone(cfg, key):
    return typ(cfg, key) in ("loxone", "stellantis")


def clean(raw):
    """settings from the web page -> only valid entries that differ from the standard"""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Quellen: ungültig")
    out = {}
    for key, dev, label, _, _, _ in KEYS:
        e = raw.get(key)
        if not isinstance(e, dict):
            continue
        t, adr, feld = str(e.get("typ") or ""), str(e.get("adresse") or "").strip(), str(e.get("feld") or "").strip()
        if t not in TYPES or (t == "stellantis" and key not in STANDARD):
            raise ValueError("%s, %s: unbekannte Quelle" % (dev, label))
        teile = []
        for p in (e.get("teile") or []) if t == "baustein" and isinstance(e.get("teile"), list) else []:
            if isinstance(p, dict) and p.get("uuid"):
                if not loxone.UUID.match(str(p["uuid"])) or not re.match(r"^\d{1,3}$", str(p.get("ms"))):
                    raise ValueError("%s, %s: Baustein ungültig" % (dev, label))
                teile.append({"ms": str(p["ms"]), "uuid": str(p["uuid"]), "aus": str(p.get("aus") or "")[:40], "name": str(p.get("name") or "")[:120]})
        if t == "baustein" and not teile:
            raise ValueError("%s, %s: bitte einen Loxone-Baustein auswählen" % (dev, label))
        if len(teile) > (1 if key in EINZELN else MAX_TEILE):
            raise ValueError("%s, %s: zu viele Bausteine" % (dev, label))
        try:
            faktor = float(str(e.get("faktor") if e.get("faktor") not in (None, "") else 1).replace(",", "."))
        except ValueError:
            raise ValueError("%s, %s: Faktor muss eine Zahl sein" % (dev, label)) from None
        if t == "http" and not re.match(r"^https?://[^\s@/]+(/\S*)?$", adr):
            raise ValueError("%s, %s: Adresse mit http:// beginnen, ohne Benutzer und Passwort" % (dev, label))
        if t == "mqtt" and (not adr or re.search(r"[#+\s]", adr)):
            raise ValueError("%s, %s: ein genaues MQTT-Topic angeben (ohne # und +)" % (dev, label))
        if t in ("http", "mqtt", "baustein"):
            if not faktor or abs(faktor) > 1e6:
                raise ValueError("%s, %s: Faktor ungültig" % (dev, label))
            if teile:
                out[key] = {"typ": t, "teile": teile, "faktor": faktor}
                continue
            out[key] = {"typ": t, "adresse": adr[:300], "feld": feld[:100], "faktor": faktor}
        elif t != STANDARD.get(key, "loxone"):
            out[key] = {"typ": t}
    return out


def extract(text, feld=""):
    """number out of a payload: plain ("23,4"), or JSON with the path "emeters.0.power" """
    text = str(text).strip()
    try:
        x = json.loads(text)
    except ValueError:
        x = text.replace(",", ".")
    for part in [p for p in re.split(r"[./]", feld) if p] if feld else []:
        if isinstance(x, list) and re.match(r"^\d+$", part) and int(part) < len(x):
            x = x[int(part)]
        elif isinstance(x, dict) and part in x:
            x = x[part]
        else:
            raise ValueError("Feld „%s“ nicht gefunden" % feld)
    if x is None and feld.endswith("Site.P_PV"):          # Fronius at night
        return 0.0
    if isinstance(x, bool):
        return float(x)
    if isinstance(x, str):
        low = x.strip().lower()
        if low in ("on", "true", "ein"):
            return 1.0
        if low in ("off", "false", "aus"):
            return 0.0
    if isinstance(x, (dict, list)) or x is None:
        raise ValueError("Antwort ist keine einzelne Zahl – Feld angeben")
    try:
        x = float(x)
    except ValueError:
        raise ValueError("Antwort ist keine Zahl") from None
    if x != x or abs(x) > 1e9:
        raise ValueError("Antwort ist keine Zahl")
    return x


def http_get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "LoxBerry-Strommanager"}), timeout=HTTP_TIMEOUT) as r:
        return r.read(256 * 1024).decode("utf-8", "replace")


def mqtt_get(topics, d):
    """-> {topic: payload}; waits until every topic has answered, at most MQTT_WAIT"""
    import paho.mqtt.client as mqtt  # type: ignore
    got = {}
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except AttributeError:
        c = mqtt.Client()
    if d.get("user"):
        c.username_pw_set(d["user"], d["password"])
    c.on_connect = lambda cl, *_: cl.subscribe([(t, 0) for t in topics])
    c.on_message = lambda cl, u, m: got.__setitem__(m.topic, m.payload.decode("utf-8", "replace"))
    c.connect(d["host"], d["port"], 10)
    c.loop_start()
    end = time.time() + MQTT_WAIT
    while time.time() < end and len(got) < len(topics):
        time.sleep(0.05)
    c.loop_stop()
    c.disconnect()
    return got


def check(key, x):
    """plausible value or ValueError"""
    lo, hi = next(k[4:6] for k in KEYS if k[0] == key)
    if key in ("home1", "home2", "presence"):
        x = float(x > 0)
    if not lo <= x <= hi:
        raise ValueError("Wert %g ist nicht plausibel – Faktor prüfen (Watt: 0,001)" % x)
    return x


def read_blocks(cfg, servers, getter=loxone.outputs):
    """-> ({key: value}, {key: error text}, login refused?) for all sources of the type "baustein" """
    jobs = {k: e for k, e in (cfg.get("quellen") or {}).items() if k in NAMES and e.get("typ") == "baustein"}
    raw, errors, denied = loxone.read(servers, jobs, getter)
    values = {}
    for k, x in raw.items():
        try:
            values[k] = check(k, x)
        except ValueError as e:
            errors[k] = str(e)
    return values, errors, denied


def read(cfg, details, http=http_get, mqtt=mqtt_get):
    """-> ({key: value}, {key: error text}) for all mqtt/http sources"""
    jobs = {k: e for k, e in (cfg.get("quellen") or {}).items() if k in NAMES and e.get("typ") in ("http", "mqtt")}
    values, errors, texts = {}, {}, {}
    urls = sorted({e["adresse"] for e in jobs.values() if e["typ"] == "http"})
    topics = sorted({e["adresse"] for e in jobs.values() if e["typ"] == "mqtt"})
    if urls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            for url, f in [(u, pool.submit(http, u)) for u in urls]:
                try:
                    texts[("http", url)] = f.result()
                except Exception as e:  # noqa: BLE001
                    texts[("http", url)] = ConnectionError("nicht erreichbar (%s)" % type(getattr(e, "reason", e)).__name__)
    if topics:
        try:
            got = mqtt(topics, details())
            for t in topics:
                texts[("mqtt", t)] = got[t] if t in got else ConnectionError("kein Wert am Broker (retained eingeschaltet?)")
        except Exception as e:  # noqa: BLE001
            for t in topics:
                texts[("mqtt", t)] = ConnectionError("MQTT-Broker nicht erreichbar (%s)" % type(e).__name__)
    for k, e in jobs.items():
        raw = texts[(e["typ"], e["adresse"])]
        try:
            if isinstance(raw, Exception):
                raise raw
            x = extract(raw, e.get("feld") or "") * float(e.get("faktor") or 1)
            values[k] = check(k, x)
        except (ValueError, ConnectionError) as err:
            errors[k] = str(err)
    return values, errors
