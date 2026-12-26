#!/usr/bin/env python3
"""Strommanager for LoxBerry - command line used by cron and the web UI.

  solarweb.py cron            every 5 min: take over the values sent by Loxone, recompute, publish changes by MQTT
  solarweb.py refresh         the same, and load prices and temperatures now
  solarweb.py save            settings as JSON on stdin
  solarweb.py state           settings, values and status
  solarweb.py update-tarife   look for new grid tariffs
  solarweb.py sample          read the blocks chosen in Loxone (every minute)
  solarweb.py structure       blocks of the Miniserver to choose from (--refresh=1 reads them again)
  solarweb.py devices         devices found in the network (--scan=1 searches, --host= only one address)
  solarweb.py outputs         current outputs of one block (--ms= --uuid=)
  solarweb.py template --kind=http|mqtt|udp [--base=URL]   Loxone template
Every command prints one JSON line. (File name and MQTT topic are historic: the plugin started as a reader for Solar.web.)
"""
import datetime
import json
import logging
import logging.handlers
import os
import re
import secrets
import sys
import time
import urllib.parse

sys.dont_write_bytecode = True
BINDIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BINDIR)
import abgleich  # noqa: E402
import advisor  # noqa: E402
import charts  # noqa: E402
import consumption  # noqa: E402
import estrich  # noqa: E402
import effizienz  # noqa: E402
import einspeisung  # noqa: E402
import fahrplan  # noqa: E402
import anwesenheit  # noqa: E402
import absenktest  # noqa: E402
import absenkung  # noqa: E402
import haus  # noqa: E402
import heizbedarf  # noqa: E402
import heizung  # noqa: E402
import kosten  # noqa: E402
import lastmanager  # noqa: E402
import loxone  # noqa: E402
import meter  # noqa: E402
import page  # noqa: E402
import peak  # noqa: E402
import peakmonat  # noqa: E402
import prices  # noqa: E402
import projekt  # noqa: E402
import pv  # noqa: E402
import quellen  # noqa: E402
import rechnung  # noqa: E402
import recommend  # noqa: E402
import speicher  # noqa: E402
import steuerung  # noqa: E402
import suche  # noqa: E402
import temperature  # noqa: E402
import udp  # noqa: E402
import vehicles  # noqa: E402
import vergleich  # noqa: E402
import warmwasser  # noqa: E402
import wwtemp  # noqa: E402
import weather  # noqa: E402
import zonen  # noqa: E402

try:
    import fcntl  # type: ignore
except ImportError:                  # Windows (tests)
    fcntl = None

FOLDER = os.path.basename(BINDIR)
LBHOME = os.environ.get("LBHOMEDIR") or os.path.abspath(os.path.join(BINDIR, "..", "..", ".."))
CONFIG = os.path.join(LBHOME, "config", "plugins", FOLDER, "solarweb.json")
CONFIGDIR = os.path.dirname(CONFIG)
DATADIR = os.path.join(LBHOME, "data", "plugins", FOLDER)
UPGRADE = os.path.join(LBHOME, "data", "plugins", ".%s_upgrade" % FOLDER)
TARIFE_BUNDLED = os.path.join(CONFIGDIR, "netztarife.json")        # shipped with the plugin
TARIFE_DATA = os.path.join(DATADIR, "netztarife.json")            # updated online / overrides the bundled one
TARIFE_URL = "https://raw.githubusercontent.com/alealdata/LoxBerry-Plugin-Strommanager/main/config/netztarife.json"
LOGDIR = os.path.join(LBHOME, "log", "plugins", FOLDER)     # RAM disk
SESSION_OLD = os.path.join(DATADIR, "session.txt")          # login of the former Solar.web access, deleted on migration
LAST = os.path.join(DATADIR, "last.json")                   # prices, tariff and update checks
VALUES = os.path.join(LOGDIR, "values.json")
CONS_LIVE = os.path.join(LOGDIR, "consumption_in.json")     # latest presence/load from Loxone (api.php writes it)
SAMPLES = os.path.join(LOGDIR, "samples.txt")               # every grid/pv/load value from Loxone (api.php appends)
SOURCES = os.path.join(LOGDIR, "quellen.json")               # last values and errors of the MQTT and HTTP sources
BLOCKS = os.path.join(LOGDIR, "bausteine.json")              # last values and errors of the blocks read from the Miniserver
NOW = os.path.join(LOGDIR, "jetzt.json")                    # the same for the energy flow, while somebody is looking at the overview
BLOCK_SAMPLES = os.path.join(LOGDIR, "bausteine.txt")        # their grid/pv/load values, one line each
DEVICES = os.path.join(DATADIR, "geraete.json")              # result of the last search in the network
STRUCTURE = os.path.join(DATADIR, "struktur.json")           # blocks of the Miniserver to choose from
METER = os.path.join(LOGDIR, "meter.json")                  # today in progress (RAM), copied to the disk now and then
METER_KEEP = os.path.join(DATADIR, "meter.json")
TOTALS = os.path.join(DATADIR, "totals.json")               # sums per day, kept for years
TEMPERATURES = os.path.join(DATADIR, "temperatur.json")
HEATING = os.path.join(DATADIR, "heizung.json")             # electricity of the heat pumps per day and hour
SCREED = os.path.join(DATADIR, "estrich.json")              # hourly temperature of the screed
SETBACK = os.path.join(DATADIR, "absenktest.json")         # blocks of the setback test
HOUSE = os.path.join(DATADIR, "haus.json")                  # hourly temperatures and how fast the house cools down
METERS = os.path.join(DATADIR, "effizienz.json")            # electricity for hot water and heat of both, per day
HOUSEHOLD = os.path.join(DATADIR, "haushalt.json")            # washing machine, dryer, dishwasher: kWh per day
PEAKS = os.path.join(DATADIR, "peak.json")                     # monthly limit of the peak shaving and what was reached
VERSION_PEAK = 2                                              # a new way of computing the months
COMPARE = os.path.join(DATADIR, "fahrplan.json")            # the plan of every hour, to compare it with the measurement
WATER = os.path.join(DATADIR, "warmwasser.json")            # hourly temperature of the hot water
VOLL = os.path.join(DATADIR, "voll.json")                   # "Morgen voll": when it was pressed, per car
LIVE_KEEP = os.path.join(DATADIR, "live.json")              # last value of each Loxone input (survives a reboot)
HISTORY = os.path.join(DATADIR, "history.json")             # hourly consumption/production per day
PRESENCE = os.path.join(DATADIR, "presence.json")           # hourly presence of persons and cars
FORECASTS = os.path.join(DATADIR, "forecasts.json")         # first consumption forecast of each day
WEATHER_DIR = os.path.join(LBHOME, "data", "plugins", "weather4lox")
SOLCAST_DIR = os.path.join(LBHOME, "data", "plugins", "pvsolcast_ng")
STELLANTIS_STATE = os.path.join(LBHOME, "log", "plugins", "stellantis", "state.json")
STELLANTIS_TRIPS = os.path.join(LBHOME, "data", "plugins", "stellantis", "logbook.jsonl")
BILL = os.path.join(DATADIR, "rechnung.json")               # hourly import/export and prices per day, exchange prices per month
FEEDIN = os.path.join(DATADIR, "einspeisung.json")          # official monthly values fetched since the last table
BILL_RESULT = os.path.join(LOGDIR, "rechnung.json")         # last calculation, renewed every hour
PAGE = os.path.join(LOGDIR, "wetter.html")
PUBLISHED = os.path.join(LOGDIR, "published.json")
UDP_PORTS = os.path.join(DATADIR, "udp_ports.json")          # names and ports of the UDP inputs in the Loxone project
UDP_SENT = os.path.join(LOGDIR, "udp.json")                  # last values and error of the UDP output
GENERAL_JSON = os.path.join(LBHOME, "config", "system", "general.json")
GATEWAY_JSON = os.path.join(LBHOME, "config", "system", "mqttgateway.json")

DEFAULTS = {"mqtt_enabled": True, "topic": "solarweb", "key": ""}
DEFAULTS.update(prices.DEFAULTS)
DEFAULTS["price_windows"] = []
DEFAULTS["grid_enabled"] = False
DEFAULTS["grid_area"] = ""
DEFAULTS["grid_override"] = {}
DEFAULTS["grid_snap"] = True
DEFAULTS["consumption_enabled"] = True
DEFAULTS["solcast_enabled"] = True
DEFAULTS["schema"] = 0
DEFAULTS.update(recommend.DEFAULTS)
DEFAULTS.update(vehicles.DEFAULTS)
DEFAULTS.update(advisor.DEFAULTS)
DEFAULTS.update(lastmanager.DEFAULTS)
DEFAULTS.update(steuerung.DEFAULTS)
DEFAULTS.update(peak.DEFAULTS)
DEFAULTS.update(warmwasser.DEFAULTS)
DEFAULTS.update(haus.DEFAULTS)
DEFAULTS.update(absenktest.DEFAULTS)
DEFAULTS.update(heizung.DEFAULTS)
DEFAULTS.update(quellen.DEFAULTS)
DEFAULTS.update(rechnung.DEFAULTS)
DEFAULTS.update(einspeisung.DEFAULTS)
DEFAULTS.update(zonen.DEFAULTS)
DEFAULTS.update(fahrplan.DEFAULTS)
DEFAULTS.update(udp.DEFAULTS)
SCHEMA = 3
HISTORY_DAYS = 60
TOTAL_DAYS = 1100
FRESH_S = 20 * 60                    # Loxone repeats its values; older = connection lost
METER_KEEP_EVERY = 1800
TEMP_EVERY = 6 * 3600
FAST = ("grid", "pv", "load", "soc", "ww", "wwpower", "wp1", "wp2", "heizvl", "heizrl", "wwheat", "wpheat", "raum", "autos", "waschen")     # change all the time: not worth a write to the disk
FLOW = ("grid", "pv", "load", "soc", "ww", "wwpower", "wp1", "wp2", "autos", "waschen")
LIVE_EVERY = 8
UDP_EVERY = 10
UDP_RUN = 50                         # the minute job looks for changes this long, then the next one takes over
TARIFE_EVERY = 7 * 86400
MONTHS_PER_RUN = 3                    # exchange prices of past months: a few per run until the last 13 are there
MONTHS_RETRY = 3600
PRICE_FLOATS = ("bezug_aufschlag_ct", "bezug_mwst_pct", "lieferung_faktor", "lieferung_aufschlag_ct", "lieferung_fix_ct")
FEEDIN_EVERY = 6 * 3600                # only while an official monthly value is missing
REPUBLISH_ALL = 6 * 3600
META_VALUES = [("daten_ok", "Daten aktuell (1/0)", "", True), ("alter_min", "Alter der Daten", "min", True)]
LOG = logging.getLogger("solarweb")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_file(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def write_json(path, data, mode=0o644):
    write_file(path, json.dumps(data, ensure_ascii=False, indent=1), mode)


def store_config(cfg):
    write_json(CONFIG, {k: x for k, x in cfg.items() if not k.startswith("_")}, 0o600)


def load_config():
    raw = read_json(CONFIG, {})
    cfg = dict(DEFAULTS)
    if isinstance(raw, dict):
        cfg.update({k: raw[k] for k in DEFAULTS if k in raw})
    if cfg["schema"] < 2:                # 0.8: the forecast needs no learning phase any more and the advice builds on it
        cfg.update(consumption_enabled=True, recommend_enabled=True)
    cfg["schema"] = SCHEMA
    cfg["_stellantis"] = quellen.typ(cfg, "soc2") == "stellantis"
    return cfg


def load_tarife():
    """The newer one of the shipped and the downloaded table (the downloaded one wins when equal)."""
    best = {}
    for p in (TARIFE_BUNDLED, TARIFE_DATA):
        t = read_json(p, None)
        if isinstance(t, dict) and isinstance(t.get("gebiete"), dict) and (t.get("version") or 0) >= (best.get("version") or 0):
            best = t
    return best


def price_defs(cfg):
    """Value definitions published for prices: base set, plus the grid/total set when an area is configured."""
    if not cfg.get("price_enabled"):
        return []
    defs = list(prices.PRICE_VALUES)
    if prices.resolve_grid(load_tarife(), cfg):
        defs += list(prices.GRID_VALUES)
    return defs


def label_ww(cfg):
    n = quellen.namen(cfg)["ww_name"]
    return "Warmwasserspeicher" if n == quellen.DEFAULTS["ww_name"] else n


def car_names(cfg):
    return vehicles.compute({}, vehicles.read_stellantis(STELLANTIS_STATE, time.time()), cfg, 0)[1]


def value_defs(cfg):
    """Everything the plugin can deliver with these settings: (key, label, unit, is a number?)"""
    names, n = car_names(cfg), quellen.namen(cfg)
    battery = n["speicher_name"] if n["speicher_name"] != quellen.DEFAULTS["speicher_name"] else "Batterie"
    out = [(k, la.replace("Batterie-Ladestand", "Batterie Ladestand").replace("Batterie", battery), u, x) for k, la, u, x in meter.LIVE_VALUES] + list(meter.STAT_VALUES) + price_defs(cfg)
    devices = {"wp1": n["wp1_name"], "wp2": n["wp2_name"], "wwpower": "Warmwasser", "autos": "Autoladen", "waschen": "Haushaltsgeräte"}
    out += meter.device_defs({k: n for k, n in devices.items() if quellen.typ(cfg, k) != "aus"})
    if quellen.typ(cfg, "waschen") != "aus":
        out.append(("waschen_schnitt_kwh", "Haushaltsgeräte Schnitt je Tag", "kWh", True))
    if os.path.isdir(WEATHER_DIR):
        out += weather.WEATHER_VALUES
    if cfg.get("solcast_enabled") and os.path.exists(os.path.join(SOLCAST_DIR, "state.json")):
        out += list(pv.PV_VALUES) + pv.SOLCAST_VALUES
    if cfg.get("consumption_enabled"):
        out += consumption.CONSUMPTION_VALUES + temperature.TEMP_VALUES
    if cfg.get("price_enabled") and cfg.get("consumption_enabled"):
        out += rechnung.VALUES
    if cfg.get("price_enabled"):
        out += zonen.defs()
    out += vehicles.defs(names) + speicher.VALUES + lastmanager.VALUES + [("betriebsmodus", "Betriebsmodus (0 Kosten/1 Autarkie)", "", True)]
    if cfg.get("ww_enabled"):
        out += warmwasser.VALUES
    if cfg.get("heiz_enabled"):
        out += heizung.VALUES + haus.VALUES + absenkung.VALUES + (absenktest.VALUES if cfg.get("absenktest_enabled") else []) + estrich.VALUES + heizbedarf.VALUES + vergleich.VALUES
    if cfg.get("ww_enabled") or cfg.get("heiz_enabled"):
        out += effizienz.VALUES
    if cfg.get("advisor_enabled"):
        out += advisor.defs(names) + steuerung.VALUES + (peak.VALUES + peakmonat.VALUES if cfg.get("peak_enabled") else []) + (kosten.VALUES if cfg.get("price_enabled") and cfg.get("consumption_enabled") else [])
    if cfg.get("recommend_enabled"):
        out += recommend.RECOMMEND_VALUES
    return out + META_VALUES


def update_tarife():
    data = prices.fetch_tarife(TARIFE_URL)
    before = load_tarife()
    if (data.get("version") or 0) < (before.get("version") or 0):
        LOG.info("Netztarife geprüft: die vorhandene Tabelle ist neuer")
        data = before
    elif data != before:
        write_json(TARIFE_DATA, data)
        LOG.info("Netztarife aktualisiert (Tabelle %s)", data.get("version", "?"))
    return {"ok": True, "neu": data != before, "stand": prices.tarife_at(data, datetime.date.today()).get("stand", ""), "gebiete": len(data.get("gebiete") or {})}


def check_tarife(last, now):
    """Weekly look for a new tariff table; remembers when and with which result."""
    last["tarife_checked"] = now
    try:
        r = update_tarife()
        last["tarife_error"] = ""
        return r
    except prices.PriceError as e:
        last["tarife_error"] = str(e)
        LOG.warning("%s", e)
        return {"ok": False, "error": str(e)}


def setup_log():
    os.makedirs(LOGDIR, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(os.path.join(LOGDIR, "solarweb.log"), maxBytes=200 * 1024, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    LOG.addHandler(h)
    LOG.setLevel(logging.INFO)


class Lock:
    """cron and web UI must not write at the same time"""
    def __enter__(self):
        os.makedirs(DATADIR, exist_ok=True)
        self.f = open(os.path.join(DATADIR, "lock"), "w")
        if fcntl:
            fcntl.flock(self.f, fcntl.LOCK_EX)

    def __exit__(self, *_):
        self.f.close()


# ------------------------------------------------------------------ settings

def clean_windows(raw):
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ValueError("Zeitfenster: Liste erwartet")
    if len(raw) > prices.MAX_WINDOWS:
        raise ValueError("Höchstens %d Zeitfenster" % prices.MAX_WINDOWS)
    out = []
    for i, w in enumerate(raw, 1):
        if not isinstance(w, dict):
            raise ValueError("Zeitfenster %d ungültig" % i)
        if prices.parse_hm(w.get("from")) is None or prices.parse_hm(w.get("to")) is None:
            raise ValueError("Zeitfenster %d: Von und Bis als HH:MM angeben" % i)
        entry = {"from": str(w["from"]), "to": str(w["to"])}
        name = str(w.get("name") or "").strip()[:30]
        if name:
            entry["name"] = name
        for k in PRICE_FLOATS:
            if k in w and w[k] not in (None, ""):
                try:
                    val = round(float(str(w[k]).replace(",", ".")), 4)
                except (TypeError, ValueError):
                    raise ValueError("Zeitfenster %d, Feld „%s“: Zahl erwartet" % (i, k)) from None
                if k == "bezug_mwst_pct" and (val < 0 or val > 100):
                    raise ValueError("Zeitfenster %d: MwSt. 0 bis 100 %%" % i)
                entry[k] = val
        out.append(entry)
    return out


def clean_grid_override(raw):
    if not raw:                       # None, "", {} or [] (PHP turns an empty object into [])
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Netztarif-Werte: ungültig")
    out = {}
    for k in prices.GRID_CT_FIELDS + prices.GRID_FIX_FIELDS:
        if k in raw and raw[k] not in (None, ""):
            try:
                out[k] = round(float(str(raw[k]).replace(",", ".")), 4)
            except (TypeError, ValueError):
                raise ValueError("Netztarif-Feld „%s“: Zahl erwartet" % k) from None
    return out


def save(text):
    new = json.loads(text)
    if not isinstance(new, dict):
        raise ValueError("Keine Daten")
    cfg = load_config()
    if "mqtt_enabled" in new:
        cfg["mqtt_enabled"] = bool(new["mqtt_enabled"])
    if "topic" in new:
        t = str(new["topic"]).strip().strip("/")
        if not re.match(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*$", t):
            raise ValueError("MQTT-Topic: nur Buchstaben, Ziffern, _ - und /")
        cfg["topic"] = t
    udp.clean(cfg, new)
    if "price_enabled" in new:
        cfg["price_enabled"] = bool(new["price_enabled"])
    for k in PRICE_FLOATS:
        if k in new:
            try:
                cfg[k] = round(float(str(new[k]).replace(",", ".")), 4)
            except (TypeError, ValueError):
                raise ValueError("Preisfeld „%s“: Zahl erwartet" % k) from None
    if cfg.get("bezug_mwst_pct", 0) < 0 or cfg.get("bezug_mwst_pct", 0) > 100:
        raise ValueError("MwSt.: 0 bis 100 %")
    if "einspeisetarif" in new:
        tid = str(new["einspeisetarif"] or "")
        if tid not in einspeisung.OWN and tid not in [t.get("id") for t in (load_tarife().get("einspeisung") or {}).get("tarife") or []]:
            raise ValueError("Unbekannter Einspeisetarif")
        cfg["einspeisetarif"] = tid
    if cfg.get("einspeisetarif") == "fix" and not 0 < cfg.get("lieferung_fix_ct", 0) < 100:
        raise ValueError("Einspeisung: Fixpreis in ct/kWh eintragen")
    cfg.update(zonen.clean(cfg, new))
    if "price_windows" in new:
        cfg["price_windows"] = clean_windows(new["price_windows"])
    if "grid_enabled" in new:
        cfg["grid_enabled"] = bool(new["grid_enabled"])
    if "grid_area" in new:
        area = str(new["grid_area"] or "").strip()
        if area and area not in (load_tarife().get("gebiete") or {}):
            raise ValueError("Unbekanntes Netzgebiet")
        cfg["grid_area"] = area
    if "grid_override" in new:
        cfg["grid_override"] = clean_grid_override(new["grid_override"])
    if "consumption_enabled" in new:
        cfg["consumption_enabled"] = bool(new["consumption_enabled"])
    for k in ("recommend_enabled", "advisor_enabled", "solcast_enabled", "grid_snap", "battery_grid_charge", "power_tariff", "spitze_planen", "peak_enabled", "ww_enabled", "heiz_enabled", "heiz_luft", "heiz_gelernt", "absenktest_enabled"):
        if k in new:
            cfg[k] = bool(new[k])
    for k, (lo, hi) in dict(advisor.FLOATS, **fahrplan.FLOATS, **lastmanager.FLOATS, **steuerung.FLOATS, **peak.FLOATS, **warmwasser.FLOATS, **heizung.FLOATS, **haus.FLOATS, **rechnung.FLOATS, **{f: (0, 200) for f in vehicles.FLOATS}).items():
        if k in new:
            try:
                x = float(str(new[k]).replace(",", "."))
            except (TypeError, ValueError):
                raise ValueError("Feld „%s“: Zahl erwartet" % k) from None
            if not lo <= x <= hi:
                raise ValueError("Feld „%s“: %g bis %g" % (k, lo, hi))
            cfg[k] = round(x, 2)
    if cfg["ww_max"] < cfg["ww_min"] + 2:
        raise ValueError("Warmwasser: die Höchsttemperatur muss mindestens 2 °C über der Mindesttemperatur liegen")
    for k in ("car1_name", "car2_name"):
        if k in new:
            cfg[k] = str(new[k] or "").strip()[:30] or vehicles.DEFAULTS[k]
    if "car_ready" in new:
        if prices.parse_hm(new["car_ready"]) is None:
            raise ValueError("Autos fertig bis: Uhrzeit als HH:MM angeben")
        cfg["car_ready"] = str(new["car_ready"]).strip()
    for k in ("car1_ready", "car2_ready", "car_ready_we", "car1_ready_we", "car2_ready_we"):
        if k in new:
            x = str(new[k] or "").strip()
            if x and prices.parse_hm(x) is None:
                raise ValueError("%s, Abfahrt%s: Uhrzeit als HH:MM angeben" % (cfg.get(k[:4] + "_name") or "Autos", " am Wochenende" if k.endswith("_we") else ""))
            cfg[k] = x
    for i in (1, 2):
        if "car%d_min_soc" % i in new:
            try:
                x = float(str(new["car%d_min_soc" % i] or 0).replace(",", "."))
            except ValueError:
                raise ValueError("%s, Mindestladestand: Zahl erwartet" % cfg["car%d_name" % i]) from None
            if not 0 <= x <= 100:
                raise ValueError("%s, Mindestladestand: 0 bis 100 %%" % cfg["car%d_name" % i])
            cfg["car%d_min_soc" % i] = round(x)
    if "betriebsmodus" in new:
        if new["betriebsmodus"] not in ("kosten", "autarkie"):
            raise ValueError("Betriebsmodus: Auswahl ungültig")
        cfg["betriebsmodus"] = new["betriebsmodus"]
    if "anbieter" in new:
        a = str(new["anbieter"] or "")
        if a and a not in [x.get("id") for x in load_tarife().get("anbieter") or []]:
            raise ValueError("Unbekannter Anbieter")
        cfg["anbieter"] = a
    if "rechnung_monat_start" in new:
        if str(new["rechnung_monat_start"]) not in [str(i) for i in range(1, 13)]:
            raise ValueError("Abrechnungsjahr: Monat 1 bis 12")
        cfg["rechnung_monat_start"] = int(new["rechnung_monat_start"])
    if "recommend_price_mode" in new:
        if new["recommend_price_mode"] not in ("plan", "fix"):
            raise ValueError("Netzstrom laden: Auswahl ungültig")
        cfg["recommend_price_mode"] = new["recommend_price_mode"]
    for k in recommend.FLOATS:
        if k in new:
            try:
                cfg[k] = round(float(str(new[k]).replace(",", ".")), 2)
            except (TypeError, ValueError):
                raise ValueError("Ladeempfehlung-Feld „%s“: Zahl erwartet" % k) from None
    if not cfg["key"] or new.get("new_key"):
        cfg["key"] = secrets.token_urlsafe(18)
    if "quellen" in new:
        old, cfg["quellen"] = cfg["quellen"], quellen.clean(new["quellen"])
        changed = [k for k in quellen.NAMES if old.get(k) != cfg["quellen"].get(k)]
        if changed:                                              # never mix values of the old and the new source
            write_json(LIVE_KEEP, {k: x for k, x in (read_json(LIVE_KEEP, {}) or {}).items() if k not in changed}, 0o600)
            write_json(SOURCES, {"values": {k: x for k, x in ((read_json(SOURCES, {}) or {}).get("values") or {}).items() if k not in changed}, "errors": {}})
    for k in ("wp1_name", "wp2_name", "speicher_name", "ww_name"):
        if k in new:
            cfg[k] = str(new[k] or "").strip()[:30] or quellen.DEFAULTS[k]
    store_config(cfg)
    return cfg


# ------------------------------------------------------------------ fetch and publish

def day_start(now):
    return int(time.mktime(datetime.date.fromtimestamp(now).timetuple()))


def prices_due(cfg, last, now):
    if not cfg.get("price_enabled"):
        return False
    tried = last.get("prices_tried") or 0
    return tried > now or now - tried >= 3600 - 30     # the day-ahead list changes about once a day


def fetch_prices(last, now):
    last["prices_tried"] = now
    try:
        old = (last.get("prices") or {}).get("rows") or []
        midnight = day_start(now)
        full = not old or old[0]["start"] > now - (prices.HISTORY_DAYS - 3) * 86400
        new = prices.fetch(midnight - (prices.HISTORY_DAYS - 1 if full else 1) * 86400, midnight + 3 * 86400)
        last["prices"] = {"rows": prices.merge(old, new, now)}
        last["prices_fetched"], last["prices_error"] = now, ""
        LOG.info("Börsenpreise geladen")
    except prices.PriceError as e:
        last["prices_error"] = str(e)
        LOG.warning("%s", e)


def feed_in(cfg, last, now=None, book=None):
    """Feed-in tariff with the official values and the exchange prices for the estimate"""
    today = datetime.date.fromtimestamp(now or time.time())
    rows = (last.get("prices") or {}).get("rows") or []
    book = (read_json(BILL, {}) or {}) if book is None else book
    month = [r for r in rows if datetime.date.fromtimestamp(r["start"]).strftime("%Y-%m") == today.strftime("%Y-%m")]
    recent = rechnung.month_profile(month if len(month) >= 5 * 24 else rows[-14 * 24:])
    return einspeisung.Feed(cfg, einspeisung.merged(load_tarife(), read_json(FEEDIN, {})), lambda y, m: rechnung.spot_profile(book, recent, y, m, today))


def fetch_feed_in(last, now):
    """OeMAG and E-Control publish the value of a month at the beginning of the next one"""
    if 0 <= now - (last.get("einspeisung_checked") or 0) < FEEDIN_EVERY:
        return
    today, data = datetime.date.fromtimestamp(now), read_json(FEEDIN, {}) or {}
    markt = einspeisung.merged(load_tarife(), data)
    if not einspeisung.wanted(markt, today):
        return
    last["einspeisung_checked"] = now
    new, last["einspeisung_error"] = einspeisung.update(data, markt, today)
    if new != data:
        write_json(FEEDIN, new)
    if last["einspeisung_error"]:
        LOG.warning("Einspeisepreise: %s", last["einspeisung_error"])


def fetch_months(last, now):
    """Exchange prices of the last 13 complete months as hourly means, for the yearly bill"""
    book = read_json(BILL, {}) or {}
    todo = rechnung.months_wanted(book, datetime.date.fromtimestamp(now))
    if not todo or 0 <= now - (last.get("months_failed") or 0) < MONTHS_RETRY:
        return
    for k in todo[:MONTHS_PER_RUN]:
        y, m = int(k[:4]), int(k[5:])
        a, b = (int(datetime.datetime(p, q, 1).timestamp()) for p, q in ((y, m), rechnung.shift(y, m, 1)))
        try:
            prof = rechnung.month_profile([r for r in prices.fetch(a, b) if a <= r["start"] < b])
        except prices.PriceError as e:
            prof = None
            LOG.warning("Preise für %s: %s", k, e)
        if not prof:
            last["months_failed"] = now
            break
        book.setdefault("boerse", {})[k] = prof
    for k in sorted(book.get("boerse") or {})[:-36]:
        book["boerse"].pop(k)
    write_json(BILL, book, 0o600)


def storage(cfg, values, size):
    """battery, cars, hot water and screed for the overview"""
    cars = car_names(cfg)
    return speicher.rows(cfg, values, size or cfg.get("battery_kwh") or None, {"batterie": quellen.namen(cfg)["speicher_name"], "auto1": cars[1], "auto2": cars[2], "ww": label_ww(cfg)})


def bill(cfg, days, totals, basis, temps, size, peaks, limit, values, now):
    """-> (values, details); calculated once an hour or when the settings change"""
    today, rows = datetime.date.fromtimestamp(now), ((read_json(LAST, {}) or {}).get("prices") or {}).get("rows") or []
    if not cfg.get("price_enabled") or not cfg.get("consumption_enabled"):
        return {}, None
    book, tarife = read_json(BILL, {}) or {}, load_tarife()
    kept, feed = read_json(BILL_RESULT, {}) or {}, feed_in(cfg, read_json(LAST, {}) or {}, now, book)
    sig = json.dumps([now // 3600, {k: x for k, x in cfg.items() if k != "quellen"}, tarife.get("version"), sorted(book.get("boerse") or {}), len(rows), size, limit, feed.markt], sort_keys=True)
    if kept.get("sig") == sig:
        return kept["werte"], kept["details"]
    battery = (size * (100 - float(cfg["battery_min_soc"])) / 100, float(cfg["battery_kw"])) if size else (0.0, 0.0)
    recent = rechnung.month_profile([r for r in rows if r["start"] >= now - 14 * 86400])
    if rechnung.remember(book, days, rows, recent, battery, today):
        write_json(BILL, book, 0o600)
    done = {d: e for d, e in days.items() if d < today.isoformat()}
    year = rechnung.pv_year({d: t["pv"] for d, t in totals.items() if d < today.isoformat() and "pv" in t}, basis, today)
    model = rechnung.build(done, temps, values.get("heiz_je_grad_kwh") or values.get("verbrauch_je_grad_kwh"), year or 0.0, battery, values.get("heiz_grenze_gelernt") or rechnung.HEIZGRENZE)
    month = {}
    for d, t in totals.items():
        if t.get("spitze"):
            month[d[:7]] = max(month.get(d[:7], 0.0), t["spitze"][0])
    top = max([kw for _, kw, _ in peaks] or [values.get("spitze_prognose_morgen_kw") or 4.0])
    v, details = rechnung.compute(cfg, book, tarife, done, days.get(today.isoformat()), rows, model,
                                  {"monate": month, "typisch": min(top, limit) if limit else top}, now, lastmanager.power_cost, feed)
    write_json(BILL_RESULT, {"sig": sig, "werte": v, "details": details})
    return v, details


def migrate(now):
    """0.9: no Solar.web any more. Forget the login, keep the history and the yearly production as starting point."""
    raw = read_json(CONFIG, {}) or {}
    if not raw or (raw.get("schema") or 0) >= 3:
        return
    cfg, last = load_config(), read_json(LAST, {}) or {}
    days = (read_json(HISTORY, {}) or {}).get("days") or {}
    if not cfg.get("battery_kwh"):
        cfg["battery_kwh"] = battery_size(cfg, days) or 0.0
    store = read_json(TOTALS, None) or {"tage": {}}
    for d, e in days.items():
        if (e.get("n") or 0) >= consumption.MIN_POINTS:
            store["tage"].setdefault(d, {"pv": round(sum(e.get("pv") or []), 2), "load": round(sum(e.get("load") or []), 2)})

    def kwh(p, name):
        t = re.sub(r"[^\d,.]", "", str(p.get(name) or ""))
        i = max(t.rfind(","), t.rfind("."))
        t = re.sub(r"[,.]", "", t[:i]) + "." + t[i + 1:] if i >= 0 else t
        f = {"wh": 0.001, "kwh": 1, "mwh": 1000}.get(str(p.get(name + "Unit") or "").lower())
        return float(t) * f if t.strip(".") and f else None
    p = ((last.get("data") or {}).get("production") or {}).get("Productions") or {}
    today, month, year = kwh(p, "Today"), kwh(p, "Month"), kwh(p, "Year")
    if None not in (today, month, year) and last.get("fetched") and "basis" not in store:
        store["basis"] = {"d": datetime.date.fromtimestamp(last["fetched"]).isoformat(), "monat": round(max(0.0, month - today), 1), "jahr": round(max(0.0, year - today), 1)}
    write_json(TOTALS, store, 0o600)
    write_json(LAST, {k: x for k, x in last.items() if k.startswith(("prices", "tarife"))}, 0o600)
    store_config(cfg)
    if os.path.exists(SESSION_OLD):
        os.remove(SESSION_OLD)
    LOG.info("Umgestellt: Zählerwerte kommen jetzt aus Loxone, der Solar.web-Zugang wurde gelöscht")


def take_file(path):
    """Move the file away first, so that api.php and the minute job can go on writing. -> text"""
    work = path + ".work"
    try:
        if not os.path.exists(work):                    # a left-over of an interrupted run comes first
            os.replace(path, work)
        with open(work, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def take_samples(cfg):
    return ([x for x in meter.parse(take_file(SAMPLES)) if quellen.from_loxone(cfg, x[1])]
            + [x for x in meter.parse(take_file(BLOCK_SAMPLES)) if quellen.typ(cfg, x[1]) == "baustein"])


def read_meter(cfg, last, now, extra=()):
    """Take over the new samples -> (state, all days incl. today, totals per day, basis)"""
    history = (read_json(HISTORY, {}) or {}).get("days") or {}
    book = read_json(TOTALS, None) or {"tage": {}}
    a, b = read_json(METER, None) or {}, read_json(METER_KEEP, None) or {}
    store = a if (a.get("ts") or 0) >= (b.get("ts") or 0) else b
    today = datetime.date.fromtimestamp(now).isoformat()
    meter.integrate(store, sorted(take_samples(cfg) + list(extra)), now, history)
    cost = {r["ts"]: (r["bezug"], r["lieferung"]) for r in price_series(cfg, last)}
    tot = book["tage"]
    over = [d for d in store["days"] if d < today]
    for d in over:
        e = dict(meter.rounded(store["days"].pop(d)), final=True)
        history[d], tot[d] = e, meter.totals(e, d, cost)
    if over:
        oldest = (datetime.date.fromtimestamp(now) - datetime.timedelta(days=HISTORY_DAYS + 5)).isoformat()
        write_json(HISTORY, {"days": {k: x for k, x in sorted(history.items()) if k >= oldest}}, 0o600)
        for k in sorted(tot)[:-TOTAL_DAYS]:
            tot.pop(k)
        write_json(TOTALS, book, 0o600)
    store["ts"] = now
    write_json(METER, store)
    if over or now - (b.get("ts") or 0) >= METER_KEEP_EVERY:
        write_json(METER_KEEP, store, 0o600)
    for path in (SAMPLES + ".work", BLOCK_SAMPLES + ".work"):
        if os.path.exists(path):
            os.remove(path)
    if today in store["days"]:
        history[today] = meter.rounded(store["days"][today])
        tot = dict(tot, **{today: meter.totals(history[today], today, cost)})
    return store["state"], history, tot, book.get("basis")


def price_series(cfg, last):
    rows = ((last.get("prices") or {}).get("rows") or []) if cfg.get("price_enabled") else []
    return prices.series(rows, cfg, load_tarife(), 0, feed_in(cfg, last)) if rows else []


def read_temperatures(cfg, last, hourly, minmax, now, force=False, since=None):
    """since = first day that is needed (heating record). -> ({date: daily mean}, values)"""
    store = read_json(TEMPERATURES, None) or {}
    before = json.dumps(store, sort_keys=True)
    temperature.remember(store, hourly, now)
    number = temperature.STATIONS.get(cfg.get("grid_area") or "")
    if number and store.get("nummer") != number:
        store.update(nummer=number, station={})
        last["temp_tried"] = 0
    today = datetime.date.fromtimestamp(now)
    yesterday = (today - datetime.timedelta(days=1)).isoformat()
    if number and yesterday not in store["station"] and (force or not 0 <= now - (last.get("temp_tried") or 0) < TEMP_EVERY):
        last["temp_tried"] = now
        known = sorted(store["station"])
        start = datetime.date.fromisoformat(known[-1]) if known else today - datetime.timedelta(days=HISTORY_DAYS + 10)
        try:
            store["station"].update(temperature.fetch(number, start, today - datetime.timedelta(days=1)))
            last["temp_error"] = ""
        except temperature.TemperatureError as e:
            last["temp_error"] = str(e)
            LOG.warning("%s", e)
    first = min(store["station"]) if number and store["station"] else None
    if first and since and since < first and store.get("ab", first) > since:
        try:
            store["station"].update(temperature.fetch(number, datetime.date.fromisoformat(since), datetime.date.fromisoformat(first) - datetime.timedelta(days=1)))
            store["ab"] = since
        except temperature.TemperatureError as e:
            LOG.warning("%s", e)
    if number and len(store.get("klima") or {}) < 12 and (force or now - (store.get("klima_tag") or 0) > 86400):       # usual temperatures of every month, once
        store["klima_tag"] = int(now)
        try:
            store["klima"] = peakmonat.climate(temperature.fetch(number, today - datetime.timedelta(days=3 * 365 + 2), today - datetime.timedelta(days=2)))
        except temperature.TemperatureError as e:
            LOG.warning("%s", e)
    if json.dumps(store, sort_keys=True) != before:
        write_json(TEMPERATURES, store)
    return temperature.days(store, minmax, now)


def heat_history(cfg, days, now, fetch=None):
    """Electricity of the heat pumps per day: record of the meter in Loxone (asked once a day), otherwise the own measurement"""
    store = read_json(HEATING, {}) or {}
    before = json.dumps(store, sort_keys=True)
    store = counter_days(cfg, store, heizbedarf.PUMPS, days, now, fetch)
    if json.dumps(store, sort_keys=True) != before:
        write_json(HEATING, store)
    return store


def hourly_record(store, nr, uuid, now, what, fetch=None):
    """hourly analog values from the record in Loxone, asked once a day -> store {"h": {date: [24]}}"""
    today = datetime.date.fromtimestamp(now)
    if store.get("quelle") != uuid:
        store = {"quelle": uuid, "h": {}}
    if store.get("tag") == today.isoformat() or ((read_json(BLOCKS, {}) or {}).get("pause") or 0) > now:
        return store
    store["tag"] = today.isoformat()                         # also after an error: one try a day
    first = datetime.date.fromisoformat(max(store["h"])) if store["h"] else today - datetime.timedelta(days=60)
    months = sorted({(first + datetime.timedelta(days=i)).strftime("%Y%m") for i in range((today - first).days + 1)})
    for m in months:
        try:
            ms = servers().get(nr)
            if not ms and not fetch:
                break
            store["h"].update(wwtemp.parse((fetch or loxone.record)(ms, uuid, m)))
        except loxone.Denied as e:                           # wait, otherwise the Miniserver locks out the LoxBerry
            book = read_json(BLOCKS, {}) or {}
            write_json(BLOCKS, dict(book, refused=(book.get("refused") or 0) + 1, pause=now + loxone.PAUSE_S[1]))
            LOG.warning("Aufzeichnung %s: %s", what, e)
            break
        except loxone.LoxoneError as e:                      # not recorded: the own hourly values have to do
            LOG.info("Aufzeichnung %s %s: %s", what, m, e)
    for d in sorted(store["h"])[:-heizbedarf.KEEP_H]:
        store["h"].pop(d)
    return store


def tank_record(cfg, store, now, fetch=None):
    """hourly temperature of the tank"""
    part = ((cfg.get("quellen") or {}).get("ww") or {}).get("teile") or []
    if quellen.typ(cfg, "ww") != "baustein" or len(part) != 1:
        return {}
    return hourly_record(store, str(part[0]["ms"]), part[0]["uuid"], now, "Speichertemperatur", fetch)


def house(cfg, warm, curve, days, raum, forecast, now, fetch=None, heating=None):
    """learned once a day: how fast the house cools down -> {"modell", "innen" (last recorded °C), "aussen": {date: [24]}, "von": name, "buch"}; heating = (kW, °C flow) while the house is heated"""
    book = read_json(HOUSE, {}) or {}
    before, today = json.dumps(book, sort_keys=True), datetime.date.fromtimestamp(now).isoformat()
    if raum is not None:                                     # own values, for houses without a record in Loxone
        row, h = book.setdefault("eigen", {}).setdefault(today, [None] * 24), datetime.datetime.fromtimestamp(now).hour
        if row[h] is None:
            row[h] = round(raum, 2)
        for d in sorted(book["eigen"])[:-haus.KEEP]:
            book["eigen"].pop(d)
    if heating:
        absenkung.remember(book, heating[0], heating[1], raum)
    if book.get("tag") != today and curve and ((read_json(BLOCKS, {}) or {}).get("pause") or 0) <= now:
        controls = (read_json(STRUCTURE, {}) or {}).get("controls") or []
        if controls and "a" not in controls[0]:              # list from an older version
            try:
                controls = structure(True)["controls"]
            except loxone.LoxoneError as e:
                LOG.info("Struktur: %s", e)
        blocks = loxone.climate(controls, ((cfg.get("quellen") or {}).get("raum") or {}).get("teile") or [])
        for name, c in zip(("innen", "aussen"), blocks):
            if c:
                book[name] = dict(hourly_record(book.get(name) or {}, c["ms"], c["u"], now, c["n"], fetch), name=c["n"])
            else:
                book.pop(name, None)
        room = (book.get("innen") or {}).get("h") or book.get("eigen") or {}
        out = (book.get("aussen") or {}).get("h") or {}
        past = {d: r for d, r in forecast.items() if d < today}
        pv = {d: e["pv"] for d, e in days.items() if d < today and len(e.get("pv") or []) == 24}
        model = haus.learn(room, out or past, warm.get("h") or {}, pv, curve)
        book.update(tag=today, modell=model, erfahrung=absenkung.experience(room, out or past, warm.get("h") or {}, model, curve), versatz=round(haus.shift(out, past), 2) if out else 0.0)
    if json.dumps(book, sort_keys=True) != before:
        write_json(HOUSE, book)
    rec = (book.get("innen") or {}).get("h") or {}
    last = [x for d in sorted(rec)[-2:] for x in rec[d] if x is not None]
    return {"modell": book.get("modell"), "innen": last[-1] if last else None, "versatz": book.get("versatz") or 0.0, "von": (book.get("innen") or {}).get("name") or "", "buch": book}


def efficiency_days(cfg, days, now, fetch=None, record=None):
    """the meters for the efficiency -> {"ww_strom", "ww_waerme", "heiz_waerme": {date: kWh}, "ww_strom_h", "ww_temp_h": {date: [24]}}"""
    book = read_json(METERS, {}) or {}
    tank = book.pop("ww_temp", None) or {}
    before = json.dumps(dict(book, ww_temp=tank), sort_keys=True)
    if (book.get("ww_strom") or {}).get("tage") and not book["ww_strom"].get("h"):
        book.pop("ww_strom")                                 # from 0.20 or older, without the hours
    for name, key in (("ww_strom", "wwpower"), ("ww_waerme", "wwheat"), ("heiz_waerme", "wpheat")):
        if quellen.typ(cfg, key) == "aus":
            book.pop(name, None)
        else:
            book[name] = counter_days(cfg, book.get(name) or {}, (key,), days, now, fetch)
            if name != "ww_strom":
                book[name]["h"] = {}
    book["ww_temp"] = tank_record(cfg, tank, now, record) if book.get("ww_strom") else {}
    if json.dumps(book, sort_keys=True) != before:
        write_json(METERS, book)
    own = {d: r for d, r in (read_json(WATER, {}) or {}).items() if isinstance(r, list) and len(r) == 24}
    out = {k: x.get("tage") or {} for k, x in book.items() if k != "ww_temp"}
    return dict(out, ww_strom_h=(book.get("ww_strom") or {}).get("h") or {}, ww_temp_h=dict(own, **(book["ww_temp"].get("h") or {})))


def usual_water(hourly, today, n=14):
    """measured electricity of the hot water per hour of the day, mean of the last complete days; None while unknown"""
    rows = [r for d, r in sorted((hourly or {}).items()) if d < today.isoformat() and len(r) == 24 and sum(x is not None for x in r) >= 22][-n:]
    return [sum(r[h] or 0.0 for r in rows) / len(rows) for h in range(24)] if len(rows) >= 3 else None


def household(cfg, days, now, fetch=None):
    """usual electricity of washing machine, dryer and dishwasher per day (last 4 weeks), None while unknown. Many meters are read once a day only: the hour says nothing."""
    if quellen.typ(cfg, "waschen") == "aus":
        return None
    store = read_json(HOUSEHOLD, {}) or {}
    before = json.dumps(store, sort_keys=True)
    store = dict(counter_days(cfg, store, ("waschen",), days, now, fetch), h={})
    if json.dumps(store, sort_keys=True) != before:
        write_json(HOUSEHOLD, store)
    first = (datetime.date.fromtimestamp(now) - datetime.timedelta(days=28)).isoformat()
    last = [x for d, x in (store.get("tage") or {}).items() if d >= first]
    return sum(last) / len(last) if len(last) >= 7 else None


def counter_days(cfg, store, keys, days, now, fetch=None):
    """store with the days of these meters brought up to date"""
    today = datetime.date.fromtimestamp(now)
    jobs = [(k, (cfg.get("quellen") or {}).get(k) or {}) for k in keys if quellen.typ(cfg, k) == "baustein"]
    parts = [(str(p["ms"]), p["uuid"]) for _, j in jobs for p in j.get("teile") or []]
    source = ",".join(sorted(u for _, u in parts))
    if store.get("quelle", source) != source:
        store = {}
    store["quelle"] = source
    yesterday = (today - datetime.timedelta(days=1)).isoformat()
    paused = ((read_json(BLOCKS, {}) or {}).get("pause") or 0) > now
    if parts and (store.get("bis") or "") < yesterday and not 0 <= now - (store.get("versucht") or 0) < heizbedarf.EVERY and not paused:
        store["versucht"] = int(now)
        try:
            known = datetime.date.fromisoformat(store["bis"]) if store.get("bis") else today - datetime.timedelta(days=heizbedarf.BACK_DAYS)
            span = [int(time.mktime(d.timetuple())) for d in (known, today)]
            total = {}
            for nr, uuid in parts:
                for d, row in (fetch or read_counter)(nr, uuid, *span).items():
                    total[d] = [a + b for a, b in zip(total.get(d) or [0.0] * 24, row)]
            heizbedarf.add(store, total, today.isoformat())
            store["bis"], store["fehler"] = yesterday, ""
        except loxone.Denied as e:                           # wait, otherwise the Miniserver locks out the LoxBerry
            book = read_json(BLOCKS, {}) or {}
            write_json(BLOCKS, dict(book, refused=(book.get("refused") or 0) + 1, pause=now + loxone.PAUSE_S[1]))
            store["fehler"] = str(e)
            LOG.warning("Zähler %s: %s", "/".join(keys), e)
        except (loxone.LoxoneError, ValueError) as e:
            store["fehler"] = str(e)
            LOG.info("Zähler %s: %s", "/".join(keys), e)
    heizbedarf.add(store, {d: x for d, x in heizbedarf.own(days, keys).items() if d not in (store.get("tage") or {})}, today.isoformat())
    return store


def read_counter(nr, uuid, since, until):
    ms = servers().get(nr)
    if not ms:
        raise loxone.LoxoneError("Miniserver nicht gefunden")

    def find(book):
        return next((c for c in book["controls"] if c["ms"] == nr and c["u"] == uuid), {})
    c = find(structure())
    if "z" not in c:                                         # list from an older version
        c = find(structure(True))
    if not c.get("z"):
        raise ValueError("Der Zähler hat in Loxone keine Aufzeichnung")
    return heizbedarf.parse_statistic(loxone.statistic(ms, uuid, c["z"][0], since, until), c["z"][1])


def battery_size(cfg, days):
    """Configured size, otherwise estimated from the discharges in the history (None while unknown)."""
    if cfg.get("battery_kwh"):
        return cfg["battery_kwh"]
    parts = [e["batt"] for e in days.values() if len(e.get("batt") or []) == 2]
    kwh, proz = sum(p[0] for p in parts), sum(p[1] for p in parts)
    return round(kwh / proz * 100, 1) if proz >= 50 and kwh > 0 else None


def servers():
    return loxone.miniservers(read_json(GENERAL_JSON, {}))


def sample(cfg, now, force=False):
    """Read the chosen blocks, at most once a minute. After a refused login wait, otherwise the Miniserver locks out the LoxBerry."""
    if not any(e.get("typ") == "baustein" for e in (cfg.get("quellen") or {}).values()):
        return
    old = read_json(BLOCKS, {}) or {}
    if not force and (0 <= now - (old.get("ts") or 0) < 45 or (old.get("pause") or 0) > now):
        return
    vals, errs, denied = quellen.read_blocks(cfg, servers())
    store = dict(old.get("values") or {}, **{k: {"v": round(x, 4), "ts": now} for k, x in vals.items()})
    refused = (old.get("refused") or 0) + 1 if denied else 0
    write_json(BLOCKS, {"ts": now, "values": store, "errors": errs, "refused": refused, "pause": now + loxone.PAUSE_S[min(refused, 2) - 1] if denied else 0})
    if errs != (old.get("errors") or {}):
        for k, e in errs.items():
            LOG.warning("Loxone-Baustein %s: %s", k, e)
    lines = "".join("%d %s %s\n" % (now, k, round(x, 4)) for k, x in vals.items() if k in meter.METRICS)
    if lines and not (os.path.exists(BLOCK_SAMPLES) and os.path.getsize(BLOCK_SAMPLES) > 2 * 1024 * 1024):
        with open(BLOCK_SAMPLES, "a", encoding="utf-8") as f:
            f.write(lines)


def structure(refresh=False):
    """Blocks to choose from, with proposals. Kept on disk; read again on request."""
    book = read_json(STRUCTURE, {}) or {}
    if refresh or not book.get("controls"):
        found, ms = [], servers()
        if not ms:
            raise loxone.LoxoneError("In LoxBerry ist kein Miniserver eingetragen")
        for nr, m in ms.items():
            found += loxone.parse_structure(loxone.get(m, "/data/LoxAPP3.json", 25), nr)
        book = {"ts": int(time.time()), "controls": found, "ms": {nr: m["name"] for nr, m in ms.items()}}
        write_json(STRUCTURE, book, 0o600)
    return {"ok": True, "ts": book["ts"], "ms": book["ms"], "controls": book["controls"], "vorschlag": loxone.suggest(book["controls"], load_config())}


def hints():
    """Settings the Miniserver knows better: proposals for the settings page. Reads only."""
    cfg, ms = load_config(), servers()
    if ((read_json(BLOCKS, {}) or {}).get("pause") or 0) > time.time():
        raise loxone.LoxoneError("Der Miniserver hat die Anmeldung abgelehnt; der nächste Versuch folgt automatisch")
    return {"ok": True, "werte": abgleich.suggest(structure()["controls"], cfg, lambda c: loxone.outputs(ms[c["ms"]], c["u"]) if c["ms"] in ms else [], time.time())}


def devices(search=False, host=""):
    """Devices of the last search; the Miniservers are left out (their login must not be tried)"""
    book = read_json(DEVICES, {}) or {}
    if search:
        skip = [str(m.get("Ipaddress")) for m in ((read_json(GENERAL_JSON, {}) or {}).get("Miniserver") or {}).values() if isinstance(m, dict)]
        found = suche.scan(host, skip)
        if host:
            if not found:
                raise ValueError("Unter %s antwortet kein bekanntes Gerät" % host)
            found += [d for d in book.get("geraete") or [] if d["ip"] != host]
        found.sort(key=lambda d: [int(x) for x in d["ip"].split(".")])
        book = {"ts": int(time.time()), "geraete": found}
        write_json(DEVICES, book, 0o600)
    return {"ok": True, "ts": book.get("ts") or 0, "geraete": book.get("geraete") or []}


def block_outputs(nr, uuid):
    ms = servers().get(nr)
    if not ms:
        raise loxone.LoxoneError("Miniserver nicht gefunden")
    return {"ok": True, "ausgaenge": [{"n": n, "v": x} for n, x in loxone.outputs(ms, uuid)]}


def read_sources(cfg, now):
    """MQTT and HTTP sources: remember the values like those sent by Loxone. -> samples for the meter"""
    vals, errs = quellen.read(cfg, mqtt_details)
    store = (read_json(SOURCES, {}) or {}).get("values") or {}
    store.update({k: {"v": round(x, 4), "ts": now} for k, x in vals.items()})
    write_json(SOURCES, {"values": store, "errors": errs})
    for k, e in errs.items():
        LOG.warning("Quelle %s: %s", k, e)
    return [(float(now), k, x) for k, x in vals.items() if k in meter.METRICS]


def live_values(cfg, now, keep_it=True):
    """Newest value of each input; kept on disk because Loxone only sends changes."""
    keep = read_json(LIVE_KEEP, {}) or {}
    new = dict(keep)
    sent = {k: e for k, e in consumption.read_json(CONS_LIVE).items() if quellen.from_loxone(cfg, k)}
    sent.update((read_json(SOURCES, {}) or {}).get("values") or {})
    sent = {k: e for k, e in sent.items() if quellen.typ(cfg, k) != "baustein"}
    sent.update({k: e for k, e in ((read_json(BLOCKS, {}) or {}).get("values") or {}).items() if quellen.typ(cfg, k) == "baustein"})
    for k, e in sent.items():
        if isinstance(e, dict) and (e.get("ts") or 0) >= ((new.get(k) or {}).get("ts") or 0):
            new[k] = e
    if keep_it and any(new[k].get("v") != (keep.get(k) or {}).get("v") or new[k].get("ts", 0) - (keep.get(k) or {}).get("ts", 0) > 86400 for k in new if k not in FAST):
        write_json(LIVE_KEEP, new, 0o600)
    return {k: e for k, e in new.items() if k in quellen.NAMES and quellen.typ(cfg, k) != "aus"}


def measured(cfg, live, now):
    """What is measured right now -> (values, held, slow)"""
    values = {}
    held = lambda k, age=FRESH_S: vehicles.held(live, k, now, age)  # noqa: E731
    grid_now = held("grid")
    pv_now = held("pv")
    # Loxone sends on change only: an empty or full battery keeps its level for days. Valid while other values arrive.
    slow = lambda k: held(k, 3 * 86400 if grid_now is not None and quellen.typ(cfg, k) in ("loxone", "stellantis") else 3600)  # noqa: E731
    if pv_now is None and vehicles.held(live, "pv", now, meter.HOLD_NULL_S) == 0:
        pv_now = 0.0                                     # Loxone does not repeat a zero
    values.update(meter.live(grid_now, pv_now, held("load"), slow("soc")))
    seen = max([(live.get(k) or {}).get("ts") or 0 for k in ("grid", "load")])
    values["daten_ok"] = int(grid_now is not None and "verbrauch_w" in values)
    if seen:
        values["alter_min"] = int(max(0, now - seen) // 60)
    for k in ("wp1", "wp2", "autos", "waschen"):
        x = held(k)
        if x is None and vehicles.held(live, k, now, meter.HOLD_NULL_DEVICE_S) == 0:
            x = 0.0
        if x is not None:
            values[k + "_kw"] = round(x, 2)
    return values, held, slow


def live_read(cfg, now, getter=loxone.outputs):
    """Energy flow right now -> (values, time of the measurement, error, stored result): reads only these blocks, for all viewers and the UDP output together at most every LIVE_EVERY seconds."""
    book, paused = read_json(NOW, {}) or {}, (read_json(BLOCKS, {}) or {}).get("pause") or 0
    if paused <= now and not 0 <= now - (book.get("ts") or 0) < LIVE_EVERY:
        vals, errs, denied = quellen.read_blocks(cfg, servers(), getter, FLOW)
        book = {"ts": now, "values": dict(book.get("values") or {}, **{k: {"v": round(x, 4), "ts": now} for k, x in vals.items()}), "errors": errs}
        write_json(NOW, book)
        if denied:                                       # otherwise the Miniserver locks out the LoxBerry
            b = read_json(BLOCKS, {}) or {}
            refused = (b.get("refused") or 0) + 1
            write_json(BLOCKS, dict(b, refused=refused, pause=now + loxone.PAUSE_S[min(refused, 2) - 1]))
    live = live_values(cfg, now, False)
    for k, e in (book.get("values") or {}).items():
        if quellen.typ(cfg, k) == "baustein" and (e.get("ts") or 0) >= ((live.get(k) or {}).get("ts") or 0):
            live[k] = e
    values, held, slow = measured(cfg, live, now)
    stored = read_json(VALUES, {}) or {}
    for key, x in (("ww_temp", slow("ww")), ("ww_leistung_kw", held("wwpower"))):
        if key in (stored.get("values") or {}) and x is not None:
            values[key] = round(x, 1 if key == "ww_temp" else 2)
    return values, max([(live.get(k) or {}).get("ts") or 0 for k in ("grid", "load")]), next(iter((book.get("errors") or {}).values()), ""), stored


def live_now(now, getter=loxone.outputs):
    """The same for the open overview and app page. Plans and MQTT keep their pace."""
    cfg = load_config()
    values, seen, error, stored = live_read(cfg, now, getter)
    flow, both, names = charts.flow_chart(values, cfg), dict(stored.get("values") or {}, **values), dict(quellen.namen(cfg), ww_name=label_ww(cfg))
    return {"ok": True, "now": now, "app": page.live_part(both, flow, names), "kacheln": page.tiles(both, names), "speicher": speicher.html(storage(cfg, both, (stored.get("consumption") or {}).get("batterie_kwh"))), "ts": stored.get("ts") or 0, "gesehen": seen, "values": values,
            "fluss": flow, "fehler": error}


def presence_history(days, state, now):
    """Remember the presence once per hour and add the car trips of the Stellantis plugin."""
    store = read_json(PRESENCE, {}) or {}
    dt = datetime.datetime.fromtimestamp(now)
    today = dt.date().isoformat()
    changed = False
    for f, s in state.items():
        if s is None or f == "viele":
            continue
        row = store.setdefault(today, {}).setdefault(f, [None] * 24)
        if row[dt.hour] is None:
            row[dt.hour], changed = int(s) if f == "zahl" else int(bool(s)), True
    if changed:
        write_json(PRESENCE, {k: store[k] for k in sorted(store)[-HISTORY_DAYS:]}, 0o600)
    out = {d: dict(f) for d, f in store.items()}
    trips = vehicles.read_trips(STELLANTIS_TRIPS)
    if trips:
        for d in days:
            t0 = time.mktime(datetime.date.fromisoformat(d).timetuple())
            out.setdefault(d, {})["auto2"] = [vehicles.home_at(trips, t0 + h * 3600 + 1800) for h in range(24)]
    return out


def peak_months(cfg, days, heat_h, temps, curve, offset, ahead, pv48, size, totals, limit, tarife, grid, now):
    """how low the quarter-hour peak can get this month and the next ones, computed once a day -> rows for the page with "ziel", "eur" """
    today = datetime.date.fromtimestamp(now)
    book, store = read_json(PEAKS, {}) or {}, read_json(TEMPERATURES, {}) or {}
    clima = {k: [x + offset for x in v] for k, v in (store.get("klima") or {}).items()}
    usable, kw = size * (100 - float(cfg["battery_min_soc"])) / 100, float(cfg["battery_kw"])
    cfg = dict(cfg, _voll={})                                      # one trip says nothing about the month
    target = float(cfg.get("recommend_soc_target") or 80)
    spare = round(sum(float(cfg.get("car%d_kwh" % i) or 0) * max(0.0, target - vehicles.min_soc(cfg, i)) / 100 for i in (1, 2)), 1)
    bis = [min(peakmonat.ABENDS, *(vehicles.ready_at(cfg, i, free)[0] for i in (1, 2))) for free in (False, True)]
    sign = [today.isoformat(), VERSION_PEAK, round(usable, 1), kw, cfg["betriebsmodus"], bool(cfg["battery_grid_charge"]), bool(clima), bool(ahead), bool(pv48), bool(curve), len(days) // 5, spare, bis]
    if book.get("stand") != sign:
        power = heizbedarf.power({"h": heat_h})
        book.update(stand=sign, prognose=peakmonat.compute(days, heat_h, temps, curve, clima, ahead, pv48, usable, kw, lastmanager.quarter_factor(days, totals), power, today, limit,
                                                           cfg["betriebsmodus"] != "autarkie", bool(cfg["battery_grid_charge"]), spare, bis))
        write_json(PEAKS, book)
    out = []
    for i, m in enumerate(book.get("prognose") or []):
        first = datetime.datetime.strptime(m["monat"] + "-01", "%Y-%m-%d")
        g = prices.resolve_grid(tarife, cfg, datetime.datetime.fromtimestamp(now) if i == 0 else first)
        g = g if g and g["leistung_eur_kw"] > 0 else None
        m = dict(m, ziel=m["kw"], ohne=max(m["ohne"], m["kw"]) if m["grund"].startswith("das Laden") else m["ohne"])
        done = [t["spitze"][0] for d, t in totals.items() if d[:7] == m["monat"] and t.get("spitze")]
        if done:
            m["erreicht"] = max(done)
            if g and m["erreicht"] > m["ziel"]:                    # already paid for: lower brings nothing this month
                m["ziel"] = round(m["erreicht"], 1)
        mwst = float(cfg.get("bezug_mwst_pct") or 0)
        m["eur"] = round(peak.saving(m["ohne"], m["ziel"], g, mwst), 2)
        m["eur_andere"] = round(peak.saving(m["ohne"], max(m["andere"], m["ziel"] if done and g else 0), g, mwst), 2)
        out.append(m)
    return out


def missing_fees(cfg):
    """the all-in price is too low as long as the supplier's own charges are not entered"""
    gone = [n for k, n in (("bezug_aufschlag_ct", "Aufschlag"), ("grundgebuehr_eur", "Grundgebühr")) if not float(cfg.get(k) or 0)]
    return "%s deines Lieferanten: noch nicht eingetragen, siehe Einstellungen, Strompreis." % " und ".join(gone) if gone else ""


def planning_price(tarife, cfg, grid, now):
    """Price of the quarter-hour peak for the plans -> (grid prices or None, valid from ("" = already billed)).
    Without a power price on today's bill the next known one keeps the peak small."""
    if grid and grid["leistung_eur_kw"] > 0:
        return grid, ""
    if grid and cfg.get("spitze_planen"):
        today = datetime.date.fromtimestamp(now).isoformat()
        for day in sorted(str(e.get("gueltig_ab")) for e in tarife.get("ab") or [] if isinstance(e, dict) and str(e.get("gueltig_ab", "")) > today):
            g = prices.resolve_grid(tarife, cfg, datetime.datetime.strptime(day, "%Y-%m-%d"))
            if g and g["leistung_eur_kw"] > 0:
                return g, day
    return None, ""


def evaluate(cfg, last, values, now, force=False):
    """Everything from the measured values to the advice. Extends `values`; -> (charts, advice, status)"""
    t0, today = day_start(now), datetime.date.fromtimestamp(now)
    state, days, totals, basis = read_meter(cfg, last, now, read_sources(cfg, now))
    live = live_values(cfg, now)
    cfg["_voll"] = vehicles.full(read_json(VOLL, {}), cfg, now)
    screed_state = house_state = None
    mvals, held, slow = measured(cfg, live, now)
    values.update(mvals)
    grid_now = held("grid")
    seen = max([(live.get(k) or {}).get("ts") or 0 for k in ("grid", "load")])
    values.update(meter.stats(totals, basis, today))
    # weather and temperature
    wvals, hourly, minmax = weather.read(WEATHER_DIR, now)
    values.update(wvals)
    heat_on = bool(cfg.get("heiz_enabled"))
    warm = heat_history(cfg, days, now) if heat_on else {}
    temps, tvals = read_temperatures(cfg, last, hourly, minmax, now, force, min(warm["tage"]) if warm.get("tage") else None) if cfg.get("consumption_enabled") else ({}, {})
    values.update(tvals)
    # heating: electricity per day against the outside temperature
    mean = values.get("temperatur_heute_mittel")
    offset = mean - temps[today.isoformat()] if mean is not None and today.isoformat() in temps else 0.0
    here = {d: t + offset for d, t in temps.items()}
    curve = heizbedarf.learn(warm.get("tage") or {}, here, float(cfg["heiz_grenze"])) if heat_on else None
    heat = None
    if heat_on:
        values.update(heizbedarf.compute(warm, curve, here, today))
    if curve:
        comes = heizbedarf.hourly(curve, heizung.temperatures(hourly, values.get("temperatur"), now), [mean, values.get("temperatur_morgen_mittel")], t0)
        heat = {"h": warm.get("h") or {}, "kommt": comes, "soll": {d: heizbedarf.expected(curve, t) for d, t in here.items()}, "k": curve["k"]}
    limit = lastmanager.limit_of(cfg, held("limit", 90 * 86400))
    kept = read_json(FORECASTS, {}) or {}
    before = json.dumps(kept, sort_keys=True)
    kept.pop("fronius", None)
    # PV
    solcast = pv.read_solcast(SOLCAST_DIR, today) if cfg.get("solcast_enabled") else {}
    actual = {d: sum(e["pv"]) for d, e in days.items() if d < today.isoformat() and (e.get("pv_n", e.get("n")) or 0) >= consumption.MIN_POINTS}
    pvals, pv_hours = pv.compute(solcast, actual, now)
    values.update(pvals)
    # cars and consumption
    cars, names = vehicles.compute(live, vehicles.read_stellantis(STELLANTIS_STATE, now), cfg, now)
    values.update(cars)
    hours, status, falls = None, None, None
    eff = efficiency_days(cfg, days, now) if cfg.get("ww_enabled") or cfg.get("heiz_enabled") else {}
    if cfg.get("consumption_enabled"):
        inp = {"load": held("load"), "presence": vehicles.held(live, "presence", now), "persons": vehicles.held(live, "persons", now)}
        pres = inp["presence"] if inp["presence"] is not None else (None if inp["persons"] is None else inp["persons"] > 0)
        ph = presence_history(days, {"anwesend": pres, "zahl": inp["persons"], "auto1": cars.get("auto1_zuhause"), "auto2": cars.get("auto2_zuhause")}, now)
        usual = anwesenheit.persons(ph)
        if usual and inp["persons"]:
            inp["viele"] = int(inp["persons"] > usual)
        less = None
        if cfg.get("ww_enabled"):
            per_k = wwtemp.per_degree(eff.get("ww_temp_h"), eff.get("ww_strom_h"), today)
            taps = anwesenheit.learn(eff.get("ww_temp_h"), eff.get("ww_strom_h"), per_k, ph, today)
            if taps:
                args = (taps, today, datetime.datetime.fromtimestamp(now).hour)
                falls = anwesenheit.expected(*args, pres, anwesenheit.dauer(ph, pres, now), (inp["persons"] or 0) / usual if usual and inp["persons"] else 1.0)
                if pres is not None and not pres:
                    less = [max(0.0, a - b) * per_k for a, b in zip(anwesenheit.expected(*args, None, 0), falls)]
                hr = args[2]
                values["ww_prognose_24h_kwh"] = round(sum(falls[hr:hr + 24]) * per_k, 1)
                values["ww_prognose_morgen_kwh"] = round(sum(falls[24:]) * per_k, 1)
        cvals, hours, status = consumption.compute(days, ph, kept.setdefault("verbrauch", {}), inp, cars, now, temps, limit, pv_hours, heat, less)
        values.update(cvals)
        if "pv_prognose_morgen_kwh" in values and "verbrauch_prognose_morgen_kwh" in values:
            values["bilanz_morgen_kwh"] = round(values["pv_prognose_morgen_kwh"] - values["verbrauch_prognose_morgen_kwh"], 1)
    # prices and charts
    pics, tips, tarife, water_ct, weighed, planned, pgrid, pfrom = {}, [], load_tarife(), None, None, None, None, ""
    grid = prices.resolve_grid(tarife, cfg)
    series = price_series(cfg, last)
    if series:
        pics["preis"] = charts.price_chart([r for r in series if r["ts"] >= t0 - 86400], bool(grid), now)
        pics["preis_tage"] = charts.newest(charts.price_days_chart(series, bool(grid), now))
    pv_plan = pv_hours
    done = (days.get(today.isoformat()) or {}).get("pv")
    if pv_hours and done:                                # hours that are over: what was really produced
        h = datetime.datetime.fromtimestamp(now).hour
        pv_hours = done[:h] + pv_hours[h:]
    if pv_hours or hours:
        pics["energie"] = charts.energy_chart(t0, pv_hours, hours and hours["load"], now)
    if hours and len(hours.get("rueckblick") or []) > 1:
        pics["prognose"] = charts.review_chart(hours["rueckblick"])
    # plan for battery and cars within the power limit
    size, plan, rows = battery_size(cfg, days), {}, []
    lauf, course = kept.setdefault("lauf", {}), []
    months, shave = [], None
    if size and cfg.get("consumption_enabled"):
        local = {d: t for d, t in here.items()}
        ahead = {d: sum(x) / 2 for d, x in minmax.items() if d >= today.isoformat()}
        months = peak_months(cfg, days, warm.get("h") or {}, local, curve, offset, ahead, pv_hours, size, totals, limit, tarife, grid, now)
    if cfg.get("advisor_enabled") and series and hours:
        rows = advisor.build_hours([r for r in series if r["ts"] >= t0], pv_plan, hours["base"], t0, now)
        lift = (hours.get("spitzen") or 1.0) * lastmanager.quarter_factor(days, totals)      # mean of the hour -> highest quarter
        rows = [dict(r, spitze=r["load"] * lift) for r in rows]
        if cfg["betriebsmodus"] == "autarkie":
            rows = advisor.autark(rows)
        month = [t["spitze"][0] for d, t in totals.items() if d[:7] == today.isoformat()[:7] and t.get("spitze")]
        pgrid, pfrom = planning_price(tarife, cfg, grid, now)
        if cfg.get("peak_enabled") and (cfg.get("peak_kw") or months):
            shave = {"kw": float(cfg.get("peak_kw") or 0) or months[0]["ziel"], "fest": bool(cfg.get("peak_kw"))}
        peak_ct = (lambda kw: lastmanager.power_cost(kw, pgrid, float(cfg.get("bezug_mwst_pct") or 0)) * 100) if pgrid else 0.0
        avals, tips, plan = advisor.compute(rows, values.get("batterie_soc") if values["daten_ok"] else None, size, cars, names, cfg, now,
                                            limit, peak_ct, max(month) if month else None, not pfrom, lauf, shave)
        values.update(avals)
        if plan.get("platz"):
            rows = [dict(r, platz=plan["platz"][r["ts"]]) for r in rows]
    times = plan.setdefault("zeiten", [])
    lvals, ltips, peaks = lastmanager.compute(cfg, limit, state, grid_now, days, totals, hours, pv_plan, plan.get("auto_kw") or {},
                                              (hours or {}).get("spitzen", 1.0), grid, now)
    values.update(lvals)
    if peaks:
        pics["spitzen"] = charts.newest(charts.peaks_chart(peaks, limit, today, now))
    if cfg.get("ww_enabled"):
        wrows = [dict(r, ww_k=falls[int((r["ts"] - t0) // 3600)]) if falls and 0 <= r["ts"] - t0 < 48 * 3600 else r for r in rows]
        cfg = dict(cfg, ww_je_grad=wwtemp.per_degree(eff.get("ww_temp_h"), eff.get("ww_strom_h"), today))
        book = read_json(WATER, {}) or {}
        temp = slow("ww")
        if warmwasser.remember(book, temp, now):
            write_json(WATER, book)
        water, wtips = warmwasser.compute(cfg, temp, held("wwpower"), book, wrows, values, now, times, lauf, course)
        values.update(water)
        for ts in next((x[1] for x in times if x[0] == "Warmwasser heizen"), []):
            plan.setdefault("last_kw", {})[ts] = (plan.get("last_kw") or {}).get(ts, 0.0) + float(cfg["ww_kw"])
        water_ct = warmwasser.later_ct(cfg, temp, book, wrows)
        tips = tips + (wtips if cfg.get("advisor_enabled") else [])
    if cfg.get("heiz_enabled"):
        hot = {ts for x in times if x[0] == "Warmwasser heizen" for ts in x[1]}
        warmth = plan.setdefault("heizung", {})
        level = None
        if quellen.typ(cfg, "heizrl") != "aus":
            book, vl, rl, out_now = read_json(SCREED, {}) or {}, slow("heizvl"), slow("heizrl"), values.get("temperatur")
            before_e, stored = json.dumps(book, sort_keys=True), kept.get("heizung") or {}
            grenze = curve["g"] if curve else float(cfg["heiz_grenze"])
            estrich.remember(book, estrich.screed(vl, rl) if quellen.typ(cfg, "heizvl") == "aus" or vl is not None else None, out_now, (stored.get("rate") or 0) > 0, now)
            if json.dumps(book, sort_keys=True) != before_e:
                write_json(SCREED, book)
            evals, level, learned = estrich.compute(book, vl, rl, out_now, grenze, cfg["heiz_hub_k"], now)
            values.update(evals, estrich_gemessen=int(level is not None))
            screed_state = {"stunden": learned, "von": estrich.MIN_H}
        raum, local = slow("raum") if quellen.typ(cfg, "raum") != "aus" else None, (read_json(TEMPERATURES, {}) or {}).get("lokal") or {}
        heating = (slow("wp1"), slow("heizvl")) if quellen.typ(cfg, "heizvl") != "aus" and (held("wwpower") or 0) < 0.1 else None
        home = house(cfg, warm, curve, days, raum, local, now, heating=heating)
        learned_h = {"tau": home["modell"]["tau"], "vorlauf": absenkung.slope(home["buch"], curve["k"] / 24.0)[0]} if home["modell"] and curve else None
        hvals, htips = heizung.compute(cfg, hourly, values.get("temperatur"), curve,
                                      kept.setdefault("heizung", {}), [dict(r, platz=r["platz"] - float(cfg["ww_kw"])) if r["ts"] in hot and "platz" in r else r for r in rows], values, now, times, lauf, warmth, heizbedarf.power(warm), level, raum, learned_h)
        values.update(hvals)
        if curve:
            pics["heizung"] = charts.heat_chart(curve, [("heute", mean), ("morgen", values.get("temperatur_morgen_mittel"))])
        for ts, kw in (warmth.get("mehr") or {}).items():
            if ts in (plan.get("last_kw") or {}):
                plan["last_kw"][ts] += kw
        ahead, first = heizung.temperatures(hourly, values.get("temperatur"), now), int(now // 3600) * 3600
        coming = []
        while first + len(coming) * 3600 in ahead and len(coming) < haus.STUNDEN:
            coming.append(ahead[first + len(coming) * 3600] + home["versatz"])
        gone = haus.last_day(local, now)
        nvals, ntips, line = haus.compute(cfg, home["modell"], curve, raum, home["innen"], coming, [x or 0.0 for x in (pv_plan or [])[datetime.datetime.fromtimestamp(now).hour:]], [t + home["versatz"] for t in gone], now)
        svals, sitems, snote = absenkung.compute(cfg, home["modell"], curve, coming, [x or 0.0 for x in (pv_plan or [])[datetime.datetime.fromtimestamp(now).hour:]], {r["ts"]: advisor.real(r) for r in rows}, home["buch"], heizbedarf.power(warm), now)
        trial = read_json(SETBACK, {}) or {}
        before_t, b = json.dumps(trial, sort_keys=True), home["buch"]
        data = [haus._line(x) for x in ((b.get("innen") or {}).get("h") or b.get("eigen") or {}, (b.get("aussen") or {}).get("h") or {d: r for d, r in local.items() if d < today.isoformat()},
                                        warm.get("h") or {}, {d: e["pv"] for d, e in days.items() if len(e.get("pv") or []) == 24})]
        svals.update(absenktest.step(cfg, trial, home["modell"], curve, raum, coming, data, now))
        if json.dumps(trial, sort_keys=True) != before_t:
            write_json(SETBACK, trial)
        if svals.get("absenktest_text"):
            snote += " Absenktest: " + svals["absenktest_text"]
        values.update(nvals, **svals)
        pics["absenkung"] = absenkung.html(sitems, svals.get("absenkung_text", ""), snote)
        if line:
            pics["haus"] = charts.house_chart(line, first)
        house_state = {"modell": home["modell"], "von": home["von"], "kennlinie": bool(curve)}
        tips = tips + (htips + ntips if cfg.get("advisor_enabled") else [])
    if cfg.get("ww_enabled") or cfg.get("heiz_enabled"):
        evals, etips = effizienz.compute(cfg, dict(eff, heiz_strom=warm.get("tage") or {}), values.get("heiz_woche_abw_proz"), today,
                                         {"ww": label_ww(cfg), "heiz": quellen.namen(cfg)["wp1_name"]})
        values.update(evals)
        tips = tips + (etips if cfg.get("advisor_enabled") else [])
    if json.dumps(kept, sort_keys=True) != before:
        write_json(FORECASTS, kept)
    zones = None
    if series:
        zvals, zones = zonen.compute(series, cfg, pv_hours, hours and hours["load"], t0, times, now)
        values.update(zvals)
    if rows:
        book = read_json(COMPARE, {}) or {}
        if vergleich.remember(book, rows, plan, cfg, now):
            write_json(COMPARE, book)
    done, battery = None, quellen.namen(cfg)["speicher_name"]
    if len(rows) >= 3:
        # surplus as measured, before the loads that are there to use it
        extra = None if not values["daten_ok"] or "pv_w" not in values else values["pv_w"] - values["verbrauch_w"] + 1000 * ((values.get("autos_kw") or 0) + (values.get("ww_leistung_kw") or 0)) > 200
        wvals, weighed = advisor.weigh(rows, plan, names, water_ct, cfg, extra)
        planned = advisor.timetable(rows, plan, now)
        planned.update(preis=pgrid and round(pgrid["leistung_eur_kw"], 2), ab=pfrom, monat=values.get("spitze_monat_kw"))
        wvals["spitze_plan_kw"] = planned["spitze"]
        warned, warning = advisor.charge_warning(values, names, rows, plan, now)
        wvals.update(warned)
        tips = [warning] + tips if warning else tips
        limits = plan.get("grenze") if pgrid else None
        done = vergleich.evaluate(read_json(COMPARE, {}) or {}, days, now, {"auto": "Autos", "ww": label_ww(cfg), "heiz": quellen.namen(cfg)["wp1_name"]})
        if done:
            wvals.update(done.pop("werte"))
            pics["vergleich"] = vergleich.chart(done.pop("stunden"), now)
        wash = household(cfg, days, now)
        if wash is not None:
            values["waschen_schnitt_kwh"] = round(wash, 1)
        lanes = fahrplan.build(rows, plan, values, cfg, dict(names, heizung=quellen.namen(cfg)["wp1_name"]), battery, plan.get("fertig"), course, now, wash, usual_water(eff.get("ww_strom_h"), today))
        money = kosten.per_hour(rows, lanes)
        wvals.update(kosten.expected(money, values, now))
        amounts = kosten.balance(money, values, now)
        if kosten.remember(kept.setdefault("kosten", {}), wvals, now, amounts):
            write_json(FORECASTS, kept)
        dearer, dtip = kosten.warning(kept["kosten"], amounts, dict(values, **wvals), money, now)
        wvals.update(dearer)
        tips = [dtip] + tips if dtip else tips
        saves = kosten.against_now([advisor.real(r) for r in rows], lanes, float(cfg.get("car_kw") or 11), limit)
        if saves:
            wvals["plan_ersparnis_eur"] = round(sum(saves.values()), 2)
        pics["fahrplan"] = fahrplan.overview(rows, plan, planned["zeilen"], lanes, zones, now, limit, saves,
                                            "Er hält die Viertelstundenspitze klein, bezahlt wird sie bei dir aber noch nicht. Abschalten: Einstellungen, Strompreis, Leistungspreis und Niedertarif." if cfg.get("spitze_planen") and not cfg.get("power_tariff") else "",
                                            12 * (values.get("fixkosten_monat_eur") or 0.0) / 365, missing_fees(cfg))
        pics["fahrplan_detail"] = fahrplan.chart(rows, lanes, plan, zones, now, limits)
        values.update(wvals)
        best = next(r for r in weighed["zeilen"] if r["beste"])
        for t in tips:
            if t.get("art") == "ueberschuss" and t["aktiv"] and weighed["ueberschuss"]:
                t["text"] += " Am meisten bringt er jetzt mit: %s (%s/kWh)%s." % (best["name"], advisor._ct(best["ct"]), "" if best["nr"] == 0 else ", Einspeisen bringt %s" % advisor._ct(weighed["lieferung"]))
    tips = [dict(t, titel=t["titel"].replace("Speicher", battery, 1)) if t.get("art") == "speicher" else t for t in tips]
    values["betriebsmodus"] = int(cfg["betriebsmodus"] == "autarkie")
    bvals, bdetails = bill(cfg, days, totals, basis, temps, size, peaks, limit, values, now)
    values.update(bvals)
    if bdetails and bdetails.get("jahr"):
        pics["rechnung"] = charts.bill_chart(bdetails["jahr"]["monate"], today.isoformat()[:7])
    if kosten.since(totals, today):
        values["kosten_monat_seit"] = kosten.since(totals, today)
    pics["kosten"] = charts.cost_chart(kosten.days(totals, kept.get("kosten") or {}, today))
    pics["fluss"] = charts.flow_chart(values, cfg)
    if cfg.get("advisor_enabled"):
        if cfg.get("peak_enabled"):
            values.update(peak.live(cfg, values, plan, size or 1))
            if months:
                m, book = months[0], read_json(PEAKS, {}) or {}
                before_p = json.dumps(book, sort_keys=True)
                kept_share = peakmonat.note(book, today, values.get("ps_grenze_kw"), totals)
                if json.dumps(book, sort_keys=True) != before_p:
                    write_json(PEAKS, book)
                values.update(ps_monat_kw=m["ziel"], ps_folgemonat_kw=months[1]["ziel"], ps_ohne_kw=m["ohne"], ps_monat_text=peakmonat.explain(months, cfg["betriebsmodus"]))
                if kept_share is not None:
                    values["ps_gehalten_proz"] = kept_share
                if m.get("eur"):
                    values["ps_ersparnis_monat_eur"] = m["eur"]
                pics["peak"] = peakmonat.table(months, values["ps_monat_text"])
        values.update(steuerung.compute(cfg, values, limit, plan, hours, pv_plan, now))
        # a car that is known but does not report its level must not be locked out
        blind = any("auto%d_bedarf_kwh" % i not in values and values.get("auto%d_zuhause" % i) != 0 and (live.get("soc%d" % i) or "auto%d_zuhause" % i in values) for i in (1, 2))
        values.update(steuerung.wallbox(cfg, values, limit, plan, rows, blind, now))
    values.update(speicher.compute(storage(cfg, values, size)))
    if status is not None:
        status.update(batterie_kwh=size, spitzen=months and months[:2], namen=[names[1], names[2]], solcast=bool(solcast), station=cfg.get("grid_area") in temperature.STATIONS)
    called = quellen.namen(cfg)
    pics["ersparnis"] = charts.saving_table(kosten.month(totals, today, {"autos": "Autos", "wwpower": label_ww(cfg), "wp1": called["wp1_name"], "wp2": called["wp2_name"]}))
    return pics, ltips + tips, dict(status or {}, rechnung=bdetails, abwaegung=weighed, planung=planned, vergleich=done, heizkurve={"fehler": warm.get("fehler") or "", "loxone": bool(warm.get("bis")), "estrich": screed_state, "haus": house_state} if heat_on else None, zonen=zones, gesehen=seen, eingaenge=live, ladeplan=sorted(t for t, kw in (plan.get("auto_kw") or {}).items() if kw > 0), quellenfehler=dict((read_json(SOURCES, {}) or {}).get("errors") or {}, **((read_json(BLOCKS, {}) or {}).get("errors") or {})), grenze_loxone=held("limit", 90 * 86400))


def mqtt_details():
    try:
        sys.path.insert(0, os.path.join(LBHOME, "libs", "pythonlib"))
        from loxberry import io as lbio  # type: ignore  # LoxBerry >= 4.0.1
        d = lbio.mqtt_connectiondetails()
        if d and d.get("brokerhost"):
            return {"host": d["brokerhost"], "port": int(d.get("brokerport") or 1883), "user": d.get("brokeruser") or None, "password": d.get("brokerpass") or None}
    except Exception:  # noqa: BLE001
        pass
    m = (read_json(GENERAL_JSON, {}) or {}).get("Mqtt") or {}
    return {"host": m.get("Brokerhost") or "localhost", "port": int(m.get("Brokerport") or 1883), "user": m.get("Brokeruser") or None, "password": m.get("Brokerpass") or None}


def mqtt_send(messages):
    """[(topic, payload)] retained -> error text or ''"""
    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        return "Python-Modul paho-mqtt fehlt (python3-paho-mqtt)"
    d = mqtt_details()
    c = None
    try:
        cid = "strommanager-%d" % os.getpid()
        try:
            c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
        except AttributeError:
            c = mqtt.Client(client_id=cid)
        if d["user"]:
            c.username_pw_set(d["user"], d["password"])
        c.connect(d["host"], d["port"], 30)
        c.loop_start()
        infos = [c.publish(t, p, qos=1, retain=True) for t, p in messages]
        end = time.time() + 10
        for i in infos:
            i.wait_for_publish(max(0.1, end - time.time()))
        if not all(i.is_published() for i in infos):
            return "MQTT-Broker %s:%s bestätigt die Werte nicht – Zugangsdaten des Gateways prüfen" % (d["host"], d["port"])
        return ""
    except Exception as e:  # noqa: BLE001
        return "MQTT %s:%s – %s" % (d["host"], d["port"], e)
    finally:
        if c is not None:
            c.loop_stop()
            c.disconnect()


def publish(cfg, values, now, send=mqtt_send):
    if not cfg["mqtt_enabled"]:
        return ""
    old = read_json(PUBLISHED, {}) or {}
    everything = old.get("topic") != cfg["topic"] or not 0 <= now - (old.get("full") or 0) < REPUBLISH_ALL
    before = {} if everything else old.get("values") or {}
    changed = [("%s/%s" % (cfg["topic"], k), str(v)) for k, v in values.items() if before.get(k) != v]
    err = send(changed) if changed else ""
    if err:
        LOG.warning("%s", err)
    else:
        write_json(PUBLISHED, {"topic": cfg["topic"], "full": now if everything else old["full"], "values": dict(before, **values)})
    return err


def udp_publish(cfg, values, now, live=False, force=False, send=udp.send):
    """-> error text; sends only what changed, everything every 10 minutes"""
    if not cfg["udp_enabled"] or not cfg["udp_port"]:
        return ""
    book = read_json(UDP_SENT, {}) or {}
    known = {k for k, la, u, n in value_defs(cfg) if n}
    out, new = udp.due(cfg, book, {k: v for k, v in values.items() if k in known}, now, live, force)
    err = ""
    if out:
        host = udp.target_host(LBHOME, cfg["udp_ms"])
        ok, err = send(host, cfg["udp_port"], ["%s%s" % (udp.pattern(cfg, k), v) for k, v in sorted(out.items())])
        if ok:
            new.update(sent=now, count=len(out))
        else:
            new = dict(book, target=new["target"])          # the same values again next time
            if err != book.get("error"):
                LOG.warning("%s", err)
    new["error"] = err if out else book.get("error") or ""
    write_json(UDP_SENT, new)
    return new["error"]


def udp_live(run=None, clock=time.time, sleep=time.sleep, send=udp.send, getter=loxone.outputs):
    """Started every minute in the background: looks every UDP_EVERY seconds for changed power values and sends them at once"""
    end = clock() + (UDP_RUN if run is None else run)
    os.makedirs(LOGDIR, exist_ok=True)
    with open(os.path.join(LOGDIR, "udp.lock"), "w") as lock:
        if fcntl:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:                                    # the previous one is still busy
                return 0
        n = 0
        while True:
            cfg, now = load_config(), int(clock())             # switched off meanwhile?
            if upgrading(now) or not (cfg["udp_enabled"] and cfg["udp_fast"] and cfg["udp_port"] and udp.chosen(cfg) & set(udp.FLOW_KEYS)):
                return n
            values, seen, error, stored = live_read(cfg, now, getter)
            udp_publish(cfg, values, now, True, send=send)
            n += 1
            if clock() + UDP_EVERY > end:
                return n
            sleep(UDP_EVERY)


def miniserver_ports(now, refresh=False, read=projekt.read):
    """UDP inputs of all Miniservers -> ({address: ports}, state for the page). Looks at most once a minute whether a newer project was saved; after a refusal only on request or a day later."""
    book, out, info = read_json(UDP_PORTS, {}) or {}, {}, []
    before, paused = json.dumps(book, sort_keys=True), ((read_json(BLOCKS, {}) or {}).get("pause") or 0) > now
    for nr, m in servers().items():
        e, host = book.get(nr) or {}, urllib.parse.urlsplit(m["base"]).hostname
        if e.get("host") != host:
            e = {"host": host}
        wait = 86400 if e.get("denied") else 60
        if not paused and (refresh or not 0 <= now - (e.get("ts") or 0) < wait):
            try:
                e = dict(read(m, e), host=host, ts=now, error="", denied=False)
            except loxone.Denied:
                e = dict(e, ts=now, denied=True, error="Der Miniserver-Benutzer des LoxBerry darf das Projekt nicht lesen (braucht Vollzugriff)")
            except loxone.LoxoneError as x:
                e = dict(e, ts=now, error=str(x))
        book[nr] = e
        if e.get("datei"):
            out[udp.resolve(host) or host] = e
        info.append({"name": m["name"], "datei": e.get("datei") or "", "ein": len(e.get("ein") or []), "error": e.get("error") or ("" if e.get("datei") or not paused else "Anmeldung am Miniserver pausiert gerade")})
    if json.dumps(book, sort_keys=True) != before:
        write_json(UDP_PORTS, book)
    return out, info


def udp_check(port=None, ms=None, refresh=False):
    """Ports in use on this LoxBerry and in the Miniserver, and a free one"""
    cfg = load_config()
    port, ms = udp._port(port if port is not None else cfg["udp_port"]), ms or cfg["udp_ms"]
    host = udp.target_host(LBHOME, ms)
    projects, info = miniserver_ports(int(time.time()), refresh)
    ip, known = udp.resolve(host), udp.with_projects(udp.known_ports(LBHOME, FOLDER), projects)
    return {"ok": True, "port": port, "host": host, "ip": ip, "conflicts": udp.conflicts(known, port, ip), "loxone_input": [k for k in known if udp.own_input(k) and k["port"] == port],
            "suggest": udp.suggest(known), "projekte": info, "known": sorted(known, key=lambda k: (k["port"], k["source"]))}


def udp_all():
    """Button: send every chosen value now"""
    cfg, st = load_config(), read_json(VALUES, {}) or {}
    if not cfg["udp_enabled"]:
        raise ValueError("Die UDP-Ausgabe ist ausgeschaltet. Bitte einschalten und speichern.")
    with Lock():
        err = udp_publish(cfg, st.get("values") or {}, int(time.time()), force=True)
    if err:
        raise ValueError(err)
    return {"ok": True, "count": (read_json(UDP_SENT, {}) or {}).get("count") or 0, "port": cfg["udp_port"], "host": udp.target_host(LBHOME, cfg["udp_ms"])}


def full_car(car, on):
    """Button "Morgen voll" on the pages or in Loxone: counts for the next departure of this car, then everything is as before"""
    if car not in ("1", "2"):
        raise ValueError("Auto 1 oder 2 erwartet")
    with Lock():
        book = read_json(VOLL, {}) or {}
        book.pop(car, None)
        if on:
            book[car] = int(time.time())
        write_json(VOLL, book)
    return update()


def update(force=False, send=mqtt_send, now=None):
    now = int(now or time.time())
    with Lock():
        migrate(now)
        cfg, last = load_config(), read_json(LAST, {}) or {}
        before = json.dumps(last, sort_keys=True)
        if prices_due(cfg, last, now) or (force and cfg.get("price_enabled")):
            fetch_prices(last, now)
        if cfg.get("grid_enabled") and not 0 <= now - (last.get("tarife_checked") or 0) < TARIFE_EVERY:
            check_tarife(last, now)
        if cfg.get("price_enabled") and cfg.get("consumption_enabled"):
            fetch_months(last, now)
        if cfg.get("price_enabled"):
            fetch_feed_in(last, now)
        sample(cfg, now, force)
        values = {}
        if cfg.get("price_enabled"):
            grid = prices.resolve_grid(load_tarife(), cfg, datetime.datetime.fromtimestamp(now))
            values.update(prices.compute(((last.get("prices") or {}).get("rows")) or [], cfg, now, grid, feed_in(cfg, last, now)))
        pics, tips, status = evaluate(cfg, last, values, now, force)
        if cfg.get("recommend_enabled"):
            values.update(recommend.compute(values, cfg))
        if json.dumps(last, sort_keys=True) != before:
            write_json(LAST, last, 0o600)
        err = publish(cfg, values, now, send)
        udp_publish(cfg, values, now)
        write_json(VALUES, {"ts": now, "values": values, "mqtt_error": err, "consumption": status, "charts": pics, "advice": tips})
        labels = {k: la for k, la, u, n in value_defs(cfg)}
        write_file(PAGE, page.render(values, status["gesehen"], now, "", labels, pics, tips, dict(quellen.namen(cfg), ww_name=label_ww(cfg), **{"car%d_name" % i: n for i, n in car_names(cfg).items()}), status.get("rechnung"), status.get("abwaegung"), status.get("zonen"), status.get("planung"), status.get("vergleich"), speicher.html(storage(cfg, values, status.get("batterie_kwh")))))
    return {"ok": True, "error": last.get("prices_error") or "" if force else ""}


def tarife_info():
    raw = load_tarife()
    t = prices.tarife_at(raw, datetime.date.today())
    g = t.get("gebiete") or {}
    coming = sorted(str(e.get("gueltig_ab")) for e in raw.get("ab") or [] if str(e.get("gueltig_ab")) > datetime.date.today().isoformat())
    return {"stand": t.get("stand", ""), "naechste": coming[0] if coming else "", "quelle": t.get("quelle", ""),
            "anbieter": raw.get("anbieter") or [], "anbieter_stand": raw.get("anbieter_stand") or "",
            "gebiete": [{"id": k, "name": (v or {}).get("name", k), "netznutzung_ct": (v or {}).get("netznutzung_ct")}
                        for k, v in sorted(g.items(), key=lambda kv: (kv[1] or {}).get("netznutzung_ct", 0))],
            "netzverlust_default_ct": t.get("netzverlust_default_ct"),
            "abgaben": t.get("abgaben") or {}, "fixkosten": t.get("fixkosten") or {}}


def feed_in_info(cfg, last):
    feed = feed_in(cfg, last)
    return {"tarife": [{"id": t["id"], "name": feed.name(t), "grund_eur": t.get("grund_eur") or 0, "hinweis": t.get("hinweis") or "", "art": t.get("art")} for t in feed.markt["tarife"]],
            "stand": feed.markt["stand"], "monate": einspeisung.overview(feed, datetime.date.today()), "fehler": last.get("einspeisung_error") or ""}


def state():
    cfg, last, st = load_config(), read_json(LAST, {}) or {}, read_json(VALUES, {}) or {}
    names, sent = car_names(cfg), read_json(UDP_SENT, {}) or {}
    return {"ok": True, "config": cfg, "values": st.get("values") or {}, "mqtt_error": st.get("mqtt_error") or "",
            "meta": [{"key": k, "label": la, "unit": u, "num": n} for k, la, u, n in value_defs(cfg)],
            "prices_error": (last.get("prices_error") or "") if cfg.get("price_enabled") else "", "temp_error": last.get("temp_error") or "",
            "charts": st.get("charts") or {}, "advice": st.get("advice") or [],
            "tarife": dict(tarife_info(), geprueft=last.get("tarife_checked"), fehler=last.get("tarife_error") or ""), "grid": prices.resolve_grid(load_tarife(), cfg),
            "einspeisung": feed_in_info(cfg, last),
            "consumption": st.get("consumption"),
            "preise": [{"ts": r["ts"], "ct": r["bezug"]} for r in price_series(cfg, last) or [] if r["ts"] > time.time() - 3600],
            "namen": dict(quellen.namen(cfg), ww_name=label_ww(cfg), car1_name=names[1], car2_name=names[2]),
            "quellen": [{"key": k, "geraet": d, "label": la, "unit": u, "typ": quellen.typ(cfg, k), "plugin": quellen.STANDARD.get(k) == "stellantis", "nur": k in quellen.NUR_BAUSTEIN, "summe": k not in quellen.EINZELN}
                        for k, d, la, u in quellen.labels(cfg, names)],
            "speicher": speicher.html(storage(cfg, st.get("values") or {}, (st.get("consumption") or {}).get("batterie_kwh"))),
            "abfahrten": page.departures(st.get("values") or {}, {"car%d_name" % i: n for i, n in names.items()}),
            "kacheln": page.tiles(st.get("values") or {}, dict(quellen.namen(cfg), ww_name=label_ww(cfg))),
            "udp": {"empfohlen": list(udp.RECOMMENDED), "schnell": list(udp.FLOW_KEYS), "ms": {n: m for n, m in udp.miniservers(LBHOME).items() if m["ip"]}, "sent": sent.get("sent") or 0, "error": (sent.get("error") or "") if cfg["udp_enabled"] else ""},
            "ts": st.get("ts") or 0, "now": int(time.time())}


# ------------------------------------------------------------------ Loxone templates

def xa(s):
    return '"%s"' % str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def template(kind, base=""):
    cfg = load_config()
    defs = value_defs(cfg)
    attrs = 'Signed="true" Analog="true" SourceValLow="0" DestValLow="0" SourceValHigh="100" DestValHigh="100" DefVal="0" MinVal="-2147483648" MaxVal="2147483647"'
    note = "LoxBerry Plugin Strommanager"
    if kind == "http":
        if not cfg["key"]:
            raise ValueError("Zuerst die Einstellungen speichern")
        x = ['<VirtualInHttp Title="Strommanager" Comment=%s Address=%s PollingTime="300">' % (xa(note), xa("%s?key=%s" % (base, cfg["key"])))]
        row, end, name = '\t<VirtualInHttpCmd Title=%s Comment=%s Check=%s %s/>', "</VirtualInHttp>", "VI_Strommanager.xml"
        check = "%s=\\v"
    elif kind == "mqtt":
        port = ((read_json(GATEWAY_JSON, {}) or {}).get("Main") or {}).get("udpport") or 11883
        x = ['<VirtualInUdp Title="Strommanager MQTT" Comment=%s Address="" Port=%s>' % (xa(note), xa(port))]
        row, end, name = '\t<VirtualInUdpCmd Title=%s Comment=%s Address="" Check=%s %s/>', "</VirtualInUdp>", "VIU_Strommanager_MQTT.xml"
        check = "MQTT:\\i" + cfg["topic"] + "/%s=\\i\\v"
    elif kind == "udp":
        if not cfg["udp_port"]:
            raise ValueError("Zuerst in den Einstellungen unter UDP einen Port wählen und speichern")
        x = ['<VirtualInUdp Title="Strommanager UDP" Comment=%s Address="" Port=%s>' % (xa(note), xa(cfg["udp_port"]))]
        row, end, name = '\t<VirtualInUdpCmd Title=%s Comment=%s Address="" Check=%s %s/>', "</VirtualInUdp>", "VIU_Strommanager_UDP.xml"
        check = cfg["udp_prefix"] + " %s=\\v"
        defs = [d for d in defs if d[0] in udp.chosen(cfg)]                        # only what is sent
    else:
        raise ValueError("Unbekannte Vorlage")
    for key, label, unit, num in defs:
        if num:
            x.append(row % (xa("Strommanager " + label), xa(unit), xa(check % key), attrs))
    return {"ok": True, "name": name, "xml": "\r\n".join(['<?xml version="1.0" encoding="utf-8"?>'] + x + [end, ""])}


# ------------------------------------------------------------------ main

def upgrading(now):
    """A plugin update is running: preupgrade.sh has saved the settings, postupgrade.sh has not put them back yet"""
    try:
        return 0 <= now - os.path.getmtime(UPGRADE) < 900          # an update that broke off must not stop the plugin for good
    except OSError:
        return False


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    args = dict(a[2:].split("=", 1) for a in sys.argv[2:] if a.startswith("--") and "=" in a)
    setup_log()
    try:
        if action in ("cron", "refresh", "sample", "live", "voll") and upgrading(time.time()):
            r = {"ok": False, "error": "Das Plugin wird gerade aktualisiert"}
        elif action in ("cron", "refresh"):
            r = update(force=action == "refresh")
        elif action == "save":
            with Lock():
                save(sys.stdin.buffer.read().decode("utf-8"))
            r = {"ok": True}
        elif action == "voll":
            r = full_car(args.get("car", ""), args.get("ein") == "1")
        elif action == "state":
            r = state()
        elif action == "live":
            r = live_now(int(time.time()))
        elif action == "template":
            r = template(args.get("kind", ""), args.get("base", ""))
        elif action == "update-tarife":
            with Lock():
                last = read_json(LAST, {}) or {}
                r = check_tarife(last, int(time.time()))
                write_json(LAST, last, 0o600)
        elif action == "sample":
            sample(load_config(), int(time.time()))
            r = {"ok": True}
        elif action == "udp-live":
            udp_live()
            r = {"ok": True}
        elif action == "udp-check":
            r = udp_check(args.get("port"), args.get("ms"), args.get("refresh") == "1")
        elif action == "udp-all":
            r = udp_all()
        elif action == "structure":
            r = structure(args.get("refresh") == "1")
        elif action == "devices":
            r = devices(args.get("scan") == "1", args.get("host", ""))
        elif action == "hints":
            r = hints()
        elif action == "outputs":
            r = block_outputs(args.get("ms", ""), args.get("uuid", ""))
        else:
            r = {"ok": False, "error": "Unbekannter Befehl"}
    except ValueError as e:
        r = {"ok": False, "error": str(e)}
    except (prices.PriceError, loxone.LoxoneError) as e:
        r = {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001
        LOG.exception("Unerwarteter Fehler")
        r = {"ok": False, "error": "Unerwarteter Fehler: %s (Details im Protokoll)" % type(e).__name__}
    sys.stdout.buffer.write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
