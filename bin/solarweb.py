#!/usr/bin/env python3
"""Strommanager for LoxBerry - command line used by cron and the web UI.

  solarweb.py cron          every 5 min: fetch when due, recompute the values, publish changes by MQTT
  solarweb.py refresh       fetch now (also lifts a login stop)
  solarweb.py save          settings as JSON on stdin (never as an argument: the process list would show the password)
  solarweb.py state         settings (without password), values and status
  solarweb.py template --kind=http|mqtt [--base=URL]   Loxone template
  solarweb.py login-test    asks for the login on the terminal and tests it; saves nothing (also works on a PC)
Every command except login-test prints one JSON line.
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

sys.dont_write_bytecode = True
BINDIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BINDIR)
import advisor  # noqa: E402
import charts  # noqa: E402
import client as sw  # noqa: E402
import consumption  # noqa: E402
import page  # noqa: E402
import prices  # noqa: E402
import pv  # noqa: E402
import recommend  # noqa: E402
import vehicles  # noqa: E402
import weather  # noqa: E402

try:
    import fcntl  # type: ignore
except ImportError:                  # Windows (tests)
    fcntl = None

FOLDER = os.path.basename(BINDIR)
LBHOME = os.environ.get("LBHOMEDIR") or os.path.abspath(os.path.join(BINDIR, "..", "..", ".."))
CONFIG = os.path.join(LBHOME, "config", "plugins", FOLDER, "solarweb.json")
CONFIGDIR = os.path.dirname(CONFIG)
DATADIR = os.path.join(LBHOME, "data", "plugins", FOLDER)
TARIFE_BUNDLED = os.path.join(CONFIGDIR, "netztarife.json")        # shipped with the plugin
TARIFE_DATA = os.path.join(DATADIR, "netztarife.json")            # updated online / overrides the bundled one
TARIFE_URL = "https://raw.githubusercontent.com/alealdata/LoxBerry-Plugin-Strommanager/main/config/netztarife.json"
LOGDIR = os.path.join(LBHOME, "log", "plugins", FOLDER)     # RAM disk
COOKIES = os.path.join(DATADIR, "session.txt")
LAST = os.path.join(DATADIR, "last.json")                   # last answer of Solarweb + status of the login
VALUES = os.path.join(LOGDIR, "values.json")
CONS_LIVE = os.path.join(LOGDIR, "consumption_in.json")     # latest presence/load from Loxone (api.php writes it)
LIVE_KEEP = os.path.join(DATADIR, "live.json")              # last value of each Loxone input (survives a reboot)
HISTORY = os.path.join(DATADIR, "history.json")             # hourly consumption/production per day from Solarweb
PRESENCE = os.path.join(DATADIR, "presence.json")           # hourly presence of persons and cars
FORECASTS = os.path.join(DATADIR, "forecasts.json")         # first forecast of each day (consumption, Fronius PV)
SOLCAST_DIR = os.path.join(LBHOME, "data", "plugins", "pvsolcast_ng")
STELLANTIS_STATE = os.path.join(LBHOME, "log", "plugins", "stellantis", "state.json")
STELLANTIS_TRIPS = os.path.join(LBHOME, "data", "plugins", "stellantis", "logbook.jsonl")
PAGE = os.path.join(LOGDIR, "wetter.html")
PUBLISHED = os.path.join(LOGDIR, "published.json")
GENERAL_JSON = os.path.join(LBHOME, "config", "system", "general.json")
GATEWAY_JSON = os.path.join(LBHOME, "config", "system", "mqttgateway.json")

DEFAULTS = {"user": "", "password": "", "pv_id": "", "interval": 30, "mqtt_enabled": True, "topic": "solarweb", "key": ""}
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
SCHEMA = 2
HISTORY_DAYS = 60
HISTORY_PER_RUN = 20                 # days loaded from Solarweb in one run, so that the first start stays gentle
TARIFE_EVERY = 7 * 86400
PRICE_FLOATS = ("bezug_aufschlag_ct", "bezug_mwst_pct", "lieferung_faktor", "lieferung_aufschlag_ct")
GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
MAX_LOGIN_ERRORS = 3                 # unclear errors while logging in, then wait for the user
REPUBLISH_ALL = 6 * 3600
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


def load_config():
    raw = read_json(CONFIG, {})
    cfg = dict(DEFAULTS)
    if isinstance(raw, dict):
        cfg.update({k: raw[k] for k in DEFAULTS if k in raw})
    if cfg["schema"] < SCHEMA:           # 0.8: the forecast needs no learning phase any more and the advice builds on it
        cfg.update(schema=SCHEMA, consumption_enabled=True, recommend_enabled=True)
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


def car_names(cfg):
    return vehicles.compute({}, vehicles.read_stellantis(STELLANTIS_STATE, time.time()), cfg, 0)[1]


def extra_defs(cfg):
    """Everything appended to the weather/energy defs: prices, grid, forecasts, cars, advice."""
    names = car_names(cfg)
    out = price_defs(cfg) + list(pv.PV_VALUES)
    if cfg.get("solcast_enabled") and os.path.exists(os.path.join(SOLCAST_DIR, "state.json")):
        out += pv.SOLCAST_VALUES
    if cfg.get("consumption_enabled"):
        out += consumption.CONSUMPTION_VALUES
    out += vehicles.defs(names)
    if cfg.get("advisor_enabled"):
        out += advisor.defs(names)
    if cfg.get("recommend_enabled"):
        out += recommend.RECOMMEND_VALUES
    return out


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
    """cron and web UI must not log in at the same time"""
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
    old = dict(cfg)
    if "user" in new:
        cfg["user"] = str(new["user"]).strip()
    if new.get("password"):                                     # empty = keep the saved one
        cfg["password"] = str(new["password"])
    if "pv_id" in new:
        m = GUID.search(str(new["pv_id"]))
        if not m:
            raise ValueError("Anlage: bitte die Adresse der Solarweb-Übersicht einfügen (…pvSystemId=…)")
        cfg["pv_id"] = m.group(0).lower()
    if "interval" in new:
        try:
            cfg["interval"] = min(240, max(15, int(new["interval"])))
        except (TypeError, ValueError):
            raise ValueError("Abrufintervall: Zahl zwischen 15 und 240 Minuten") from None
    if "mqtt_enabled" in new:
        cfg["mqtt_enabled"] = bool(new["mqtt_enabled"])
    if "topic" in new:
        t = str(new["topic"]).strip().strip("/")
        if not re.match(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*$", t):
            raise ValueError("MQTT-Topic: nur Buchstaben, Ziffern, _ - und /")
        cfg["topic"] = t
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
    for k in ("recommend_enabled", "advisor_enabled", "solcast_enabled", "grid_snap", "battery_grid_charge"):
        if k in new:
            cfg[k] = bool(new[k])
    for k, (lo, hi) in dict(advisor.FLOATS, **{f: (0, 200) for f in vehicles.FLOATS}).items():
        if k in new:
            try:
                x = float(str(new[k]).replace(",", "."))
            except (TypeError, ValueError):
                raise ValueError("Feld „%s“: Zahl erwartet" % k) from None
            if not lo <= x <= hi:
                raise ValueError("Feld „%s“: %g bis %g" % (k, lo, hi))
            cfg[k] = round(x, 2)
    for k in ("car1_name", "car2_name"):
        if k in new:
            cfg[k] = str(new[k] or "").strip()[:30] or vehicles.DEFAULTS[k]
    if "car_ready" in new:
        if prices.parse_hm(new["car_ready"]) is None:
            raise ValueError("Autos fertig bis: Uhrzeit als HH:MM angeben")
        cfg["car_ready"] = str(new["car_ready"]).strip()
    for k in recommend.FLOATS:
        if k in new:
            try:
                cfg[k] = round(float(str(new[k]).replace(",", ".")), 2)
            except (TypeError, ValueError):
                raise ValueError("Ladeempfehlung-Feld „%s“: Zahl erwartet" % k) from None
    if not cfg["key"] or new.get("new_key"):
        cfg["key"] = secrets.token_urlsafe(18)
    write_json(CONFIG, cfg, 0o600)
    if (cfg["user"], cfg["password"]) != (old["user"], old["password"]):
        if os.path.exists(COOKIES):
            os.remove(COOKIES)                                  # session of the old account
        last = read_json(LAST, {}) or {}
        last.update(blocked="", login_errors=0, tried=0)
        if cfg["user"] != old["user"]:
            last.update(data=None, fetched=0)
        write_json(LAST, last)
    elif cfg["pv_id"] != old["pv_id"]:
        write_json(LAST, {})
    return cfg


# ------------------------------------------------------------------ fetch and publish

def day_start(now):
    return int(time.mktime(datetime.date.fromtimestamp(now).timetuple()))


def due(cfg, last, now):
    if not (cfg["user"] and cfg["password"] and cfg["pv_id"]) or last.get("blocked"):
        return False
    tried = last.get("tried") or 0
    return tried > now or now - tried >= cfg["interval"] * 60 - 30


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


def fetch(cfg, last, now, make=sw.Client):
    """changes and saves `last`"""
    if not (cfg["user"] and cfg["password"] and cfg["pv_id"]):
        last["error"] = "Bitte zuerst im Reiter Einstellungen Anlage, E-Mail und Passwort eintragen"
        return False
    last["tried"] = now
    c = make(COOKIES)
    try:
        data = c.fetch(cfg["pv_id"], cfg["user"], cfg["password"])
        last.update(data=data, fetched=now, error="", blocked="", login_errors=0)
        if c.logged_in_now:
            last["login"] = now
            LOG.info("Neu bei Solarweb angemeldet")
        LOG.info("Daten geladen")
        ok = True
    except sw.LoginRejected as e:
        last.update(error=str(e), blocked=str(e))
        LOG.error("%s Automatische Versuche sind angehalten.", e)
        ok = False
    except sw.SolarwebError as e:
        last["error"] = str(e)
        last["login_errors"] = (last.get("login_errors") or 0) + 1 if "nmelde" in str(e) else 0
        if last["login_errors"] >= MAX_LOGIN_ERRORS:
            last["blocked"] = str(e)
        LOG.warning("%s", e)
        ok = False
    write_json(LAST, last, 0o600)
    return ok


def load_day_history(cfg, now, make):
    """Hourly consumption/production from Solarweb: today again, missing days step by step (newest first)."""
    c = make(COOKIES)
    if not hasattr(c, "day_chart"):
        return
    days = (read_json(HISTORY, {}) or {}).get("days") or {}
    today = datetime.date.fromtimestamp(now)
    wanted, loaded = [today], 0
    for i in range(1, HISTORY_DAYS + 1):
        d = today - datetime.timedelta(days=i)
        e = days.get(d.isoformat())
        if e is None or (i <= 2 and not e.get("final")):
            wanted.append(d)
    try:
        for d in wanted[:HISTORY_PER_RUN]:
            e = c.day_chart(cfg["pv_id"], d)
            e["final"] = d < today - datetime.timedelta(days=1) or (d < today and e["n"] >= 280)
            days[d.isoformat()] = e
            loaded += 1
    except sw.SolarwebError as e:
        LOG.warning("Verbrauchshistorie: %s", e)
    if loaded:
        oldest = (today - datetime.timedelta(days=HISTORY_DAYS + 5)).isoformat()
        write_json(HISTORY, {"days": {k: v for k, v in sorted(days.items()) if k >= oldest}}, 0o600)
        if loaded > 1:
            LOG.info("Verbrauchshistorie: %d Tage geladen, %d fehlen noch", loaded, max(0, len(wanted) - loaded))


def battery_size(cfg, days):
    """Configured size, otherwise estimated from the discharges in the history (None while unknown)."""
    if cfg.get("battery_kwh"):
        return cfg["battery_kwh"]
    parts = [e["batt"] for e in days.values() if len(e.get("batt") or []) == 2]
    kwh, proz = sum(p[0] for p in parts), sum(p[1] for p in parts)
    return round(kwh / proz * 100, 1) if proz >= 50 and kwh > 0 else None


def live_values(now):
    """Newest value of each Loxone input; kept on disk because Loxone only sends changes."""
    keep = read_json(LIVE_KEEP, {}) or {}
    new = dict(keep)
    for k, e in consumption.read_json(CONS_LIVE).items():
        if isinstance(e, dict) and (e.get("ts") or 0) >= ((new.get(k) or {}).get("ts") or 0):
            new[k] = e
    if any(new[k].get("v") != (keep.get(k) or {}).get("v") or new[k].get("ts", 0) - (keep.get(k) or {}).get("ts", 0) > 86400 for k in new if k != "load"):
        write_json(LIVE_KEEP, new, 0o600)
    return new


def presence_history(days, state, now):
    """Remember the presence once per hour and add the car trips of the Stellantis plugin."""
    store = read_json(PRESENCE, {}) or {}
    dt = datetime.datetime.fromtimestamp(now)
    today = dt.date().isoformat()
    changed = False
    for f, s in state.items():
        if s is None:
            continue
        row = store.setdefault(today, {}).setdefault(f, [None] * 24)
        if row[dt.hour] is None:
            row[dt.hour], changed = int(bool(s)), True
    if changed:
        write_json(PRESENCE, {k: store[k] for k in sorted(store)[-HISTORY_DAYS:]}, 0o600)
    out = {d: dict(f) for d, f in store.items()}
    trips = vehicles.read_trips(STELLANTIS_TRIPS)
    if trips:
        for d in days:
            t0 = time.mktime(datetime.date.fromisoformat(d).timetuple())
            out.setdefault(d, {})["auto2"] = [vehicles.home_at(trips, t0 + h * 3600 + 1800) for h in range(24)]
    return out


def evaluate(cfg, last, values, now):
    """Forecasts, cars and advice. Extends `values`; -> (charts, advice, status)"""
    t0, today = day_start(now), datetime.date.fromtimestamp(now)
    days = (read_json(HISTORY, {}) or {}).get("days") or {}
    kept = read_json(FORECASTS, {}) or {}
    before = json.dumps(kept, sort_keys=True)
    # PV
    solcast = pv.read_solcast(SOLCAST_DIR, today) if cfg.get("solcast_enabled") else {}
    fronius = (values.get("ertrag_heute"), values.get("ertrag_morgen"))
    past = kept.setdefault("fronius", {})
    pv.remember(past, today, fronius[0])
    actual = {d: sum(e["pv"]) for d, e in days.items() if d < today.isoformat() and (e.get("n") or 0) >= consumption.MIN_POINTS}
    pvals, pv_hours = pv.compute(solcast, fronius, past, actual, now)
    values.update(pvals)
    # cars and consumption
    live = live_values(now)
    cars, names = vehicles.compute(live, vehicles.read_stellantis(STELLANTIS_STATE, now), cfg, now)
    values.update(cars)
    hours, status = None, None
    if cfg.get("consumption_enabled"):
        inp = {"load": vehicles.held(live, "load", now, consumption.FRESH_LOAD_S), "presence": vehicles.held(live, "presence", now),
               "persons": vehicles.held(live, "persons", now)}
        pres = inp["presence"] if inp["presence"] is not None else (None if inp["persons"] is None else inp["persons"] > 0)
        ph = presence_history(days, {"anwesend": pres, "auto1": cars.get("auto1_zuhause"), "auto2": cars.get("auto2_zuhause")}, now)
        cvals, hours, status = consumption.compute(days, ph, kept.setdefault("verbrauch", {}), inp, cars, now)
        values.update(cvals)
        if "pv_prognose_morgen_kwh" in values and "verbrauch_prognose_morgen_kwh" in values:
            values["bilanz_morgen_kwh"] = round(values["pv_prognose_morgen_kwh"] - values["verbrauch_prognose_morgen_kwh"], 1)
    if json.dumps(kept, sort_keys=True) != before:
        write_json(FORECASTS, kept)
    # prices, charts and advice
    pics, tips, tarife = {}, [], load_tarife()
    total = bool(prices.resolve_grid(tarife, cfg))
    rows = ((last.get("prices") or {}).get("rows") or []) if cfg.get("price_enabled") else []
    series = prices.series(rows, cfg, tarife, 0)
    if series:
        pics["preis"] = charts.price_chart([r for r in series if r["ts"] >= t0 - 86400], total, now)
        pics["preis_tage"] = charts.price_days_chart(series, total, now)
    done = (days.get(today.isoformat()) or {}).get("pv")
    if pv_hours and done:                                # hours that are over: what was really produced
        h = datetime.datetime.fromtimestamp(now).hour
        pv_hours = done[:h] + pv_hours[h:]
    if pv_hours or hours:
        pics["energie"] = charts.energy_chart(t0, pv_hours, hours and hours["load"], now)
    size = battery_size(cfg, days)
    if cfg.get("advisor_enabled") and series and hours:
        plan = advisor.build_hours([r for r in series if r["ts"] >= t0], pv_hours, hours["base"], t0, now)
        avals, tips = advisor.compute(plan, values.get("batterie_soc") if values.get("daten_ok") else None, size, cars, names, cfg, now)
        values.update(avals)
    if status is not None:
        status.update(batterie_kwh=size, namen=[names[1], names[2]], solcast=bool(solcast))
    return pics, tips, status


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
        cid = "solarweb-%d" % os.getpid()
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


def update(force=False, make=sw.Client, send=mqtt_send, now=None):
    now = int(now or time.time())
    with Lock():
        cfg, last = load_config(), read_json(LAST, {}) or {}
        ok = True
        if force or due(cfg, last, now):
            ok = fetch(cfg, last, now, make)
            if ok and cfg.get("consumption_enabled"):
                load_day_history(cfg, now, make)
        if force or prices_due(cfg, last, now):
            fetch_prices(last, now)
            write_json(LAST, last, 0o600)
        if cfg.get("grid_enabled") and not 0 <= now - (last.get("tarife_checked") or 0) < TARIFE_EVERY:
            check_tarife(last, now)
            write_json(LAST, last, 0o600)
        values = weather.compute(last.get("data"), last.get("fetched") or 0, now)
        if cfg.get("price_enabled"):
            grid = prices.resolve_grid(load_tarife(), cfg, datetime.datetime.fromtimestamp(now))
            values.update(prices.compute(((last.get("prices") or {}).get("rows")) or [], cfg, now, grid))
        pics, tips, cstatus = evaluate(cfg, last, values, now)
        if cfg.get("recommend_enabled"):
            values.update(recommend.compute(values, cfg))
        err = publish(cfg, values, now, send)
        write_json(VALUES, {"ts": now, "fetched": last.get("fetched") or 0, "values": values, "mqtt_error": err, "consumption": cstatus,
                            "charts": pics, "advice": tips})
        labels = {k: la for k, la, u, n in weather.value_defs(last.get("data"), extra_defs(cfg))}
        write_file(PAGE, page.render(values, last.get("fetched") or 0, now, last.get("error") or "", labels, pics, tips))
    return {"ok": ok, "error": "" if ok else last.get("error")}


def tarife_info():
    raw = load_tarife()
    t = prices.tarife_at(raw, datetime.date.today())
    g = t.get("gebiete") or {}
    coming = sorted(str(e.get("gueltig_ab")) for e in raw.get("ab") or [] if str(e.get("gueltig_ab")) > datetime.date.today().isoformat())
    return {"stand": t.get("stand", ""), "naechste": coming[0] if coming else "", "quelle": t.get("quelle", ""),
            "gebiete": [{"id": k, "name": (v or {}).get("name", k), "netznutzung_ct": (v or {}).get("netznutzung_ct")}
                        for k, v in sorted(g.items(), key=lambda kv: (kv[1] or {}).get("netznutzung_ct", 0))],
            "netzverlust_default_ct": t.get("netzverlust_default_ct"),
            "abgaben": t.get("abgaben") or {}, "fixkosten": t.get("fixkosten") or {}}


def state():
    cfg, last, st = load_config(), read_json(LAST, {}) or {}, read_json(VALUES, {}) or {}
    cfg["has_password"] = bool(cfg.pop("password"))
    return {"ok": True, "config": cfg, "values": st.get("values") or {}, "mqtt_error": st.get("mqtt_error") or "",
            "meta": [{"key": k, "label": la, "unit": u, "num": n} for k, la, u, n
                     in weather.value_defs(last.get("data"), extra_defs(cfg))],
            "prices_error": (last.get("prices_error") or "") if cfg.get("price_enabled") else "",
            "charts": st.get("charts") or {}, "advice": st.get("advice") or [],
            "tarife": dict(tarife_info(), geprueft=last.get("tarife_checked"), fehler=last.get("tarife_error") or ""), "grid": prices.resolve_grid(load_tarife(), cfg),
            "consumption": st.get("consumption") if cfg.get("consumption_enabled") else None,
            "status": {k: last.get(k) for k in ("tried", "fetched", "login", "error", "blocked")}, "now": int(time.time())}


# ------------------------------------------------------------------ Loxone templates

def xa(s):
    return '"%s"' % str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def template(kind, base=""):
    cfg = load_config()
    defs = weather.value_defs((read_json(LAST, {}) or {}).get("data"), extra_defs(cfg))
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
    else:
        raise ValueError("Unbekannte Vorlage")
    for key, label, unit, num in defs:
        if num:
            x.append(row % (xa("Strommanager " + label), xa(unit), xa(check % key), attrs))
    return {"ok": True, "name": name, "xml": "\r\n".join(['<?xml version="1.0" encoding="utf-8"?>'] + x + [end, ""])}


# ------------------------------------------------------------------ main

def login_test():
    import getpass
    print("Solarweb-Anmeldetest – es wird nichts gespeichert.\n")
    m = GUID.search(input("Adresse der Solarweb-Übersicht (…pvSystemId=…): "))
    if not m:
        print("Keine Anlagen-ID gefunden.")
        return 1
    user = input("Fronius E-Mail: ").strip()
    password = getpass.getpass("Passwort (Eingabe bleibt unsichtbar): ")
    now = int(time.time())
    try:
        data = sw.Client().fetch(m.group(0), user, password)
    except sw.SolarwebError as e:
        print("\nFEHLER: %s" % e)
        return 1
    v = weather.compute(data, now, now)
    for key, label, unit, _ in weather.value_defs(data):
        if key in v and not key.startswith("tag"):
            print("  %-45s %s %s" % (label, v[key], unit))
    print("\nERFOLG: Anmeldung und Abruf per Skript funktionieren.")
    return 0


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    args = dict(a[2:].split("=", 1) for a in sys.argv[2:] if a.startswith("--") and "=" in a)
    if action == "login-test":
        return login_test()
    setup_log()
    try:
        if action in ("cron", "refresh"):
            r = update(force=action == "refresh")
        elif action == "save":
            with Lock():
                save(sys.stdin.buffer.read().decode("utf-8"))
            r = {"ok": True}
        elif action == "state":
            r = state()
        elif action == "template":
            r = template(args.get("kind", ""), args.get("base", ""))
        elif action == "update-tarife":
            with Lock():
                last = read_json(LAST, {}) or {}
                r = check_tarife(last, int(time.time()))
                write_json(LAST, last, 0o600)
        else:
            r = {"ok": False, "error": "Unbekannter Befehl"}
    except ValueError as e:
        r = {"ok": False, "error": str(e)}
    except prices.PriceError as e:
        r = {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001
        LOG.exception("Unerwarteter Fehler")
        r = {"ok": False, "error": "Unerwarteter Fehler: %s (Details im Protokoll)" % type(e).__name__}
    sys.stdout.buffer.write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
