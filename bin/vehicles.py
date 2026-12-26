"""Autos: Ladestand und Anwesenheit.

Auto 1 kommt aus Loxone (api.php?ingest=soc1 / home1), Auto 2 aus dem Plugin "Stellantis" (Elektroauto mit Batteriewert),
ersatzweise ebenfalls aus Loxone (soc2 / home2). Hier wird nur gelesen, nie geschaltet.
"""
import datetime
import json
import os

import anwesenheit
import quellen

MAX_AGE = 7 * 86400            # Loxone sends on change only: a parked car keeps its value for days
DEFAULTS = {"car1_name": "Auto 1", "car1_kwh": 77.0, "car2_name": "Auto 2", "car2_kwh": 50.0,
            "car1_min_soc": 0.0, "car2_min_soc": 0.0, "car1_ready": "", "car2_ready": "",      # 0 and "" = as set for both cars
            "car_ready_we": "", "car1_ready_we": "", "car2_ready_we": ""}                             # weekend and public holidays, "" = as on workdays
TAGE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
FLOATS = ("car1_kwh", "car2_kwh")
LADEWIRKUNGSGRAD = 0.9



def min_soc(cfg, i):
    """up to this level the car is charged by its departure in any case, above it may wait"""
    return 100.0 if i in cfg.get("_voll", {}) else float(cfg.get("car%d_min_soc" % i) or cfg.get("autarkie_min_soc", 40))


def ready_at(cfg, i, free=False):
    """(hour, minute) of the departure on a workday or a free day"""
    keys = (["car%d_ready_we" % i, "car_ready_we"] if free else []) + ["car%d_ready" % i, "car_ready"]
    try:
        hh, mm = (int(x) for x in str(next((cfg[k] for k in keys if cfg.get(k)), "07:00")).split(":"))
    except ValueError:
        hh, mm = 7, 0
    return hh, mm


def departure(cfg, i, now):
    """next time the car has to be ready (timestamp), at least an hour ahead; "Morgen voll" keeps the time it was pressed for"""
    if cfg.get("_voll", {}).get(i, 0) > now:
        return cfg["_voll"][i]
    for n in range(3):
        day = datetime.datetime.fromtimestamp(now) + datetime.timedelta(days=n)
        hh, mm = ready_at(cfg, i, anwesenheit.frei(day.date()))
        t = day.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        if t > now + 3600:
            break
    return t


def full(pressed, cfg, now):
    """"Morgen voll": {"1": time pressed} -> {car: departure it is meant for}, over after that departure"""
    out = {}
    for i in (1, 2):
        ts = _num(pressed.get(str(i))) if isinstance(pressed, dict) else None
        if ts and ts <= now + 60:
            t = departure(dict(cfg, _voll={}), i, ts)
            if t > now:
                out[i] = t
    return out


def defs(names):
    out = []
    for i in (1, 2):
        n = names.get(i) or "Auto %d" % i
        out += [("soc_auto%d_proz" % i, n + " Ladestand", "%", True), ("auto%d_akku_kwh" % i, n + " Akkugröße", "kWh", True), ("auto%d_zuhause" % i, n + " zuhause (1/0)", "", True),
                ("auto%d_ziel_proz" % i, n + " Ladeziel", "%", True), ("auto%d_bedarf_kwh" % i, n + " Ladebedarf bis Ziel", "kWh", True),
                ("auto%d_abfahrt" % i, n + " Abfahrt um", "", False), ("auto%d_abfahrt_tag" % i, n + " Abfahrt am (Wochentag)", "", False), ("auto%d_voll" % i, n + " Morgen voll (1/0)", "", True)]
    return out + [("auto2_reichweite_km", (names.get(2) or "Auto 2") + " Reichweite", "km", True),
                  ("auto2_laedt", (names.get(2) or "Auto 2") + " lädt (1/0)", "", True)]


def held(live, key, now, max_age=MAX_AGE):
    e = live.get(key)
    try:
        return float(e["v"]) if 0 <= now - float(e["ts"]) + 60 <= max_age else None
    except (KeyError, TypeError, ValueError):
        return None


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def read_stellantis(path, now):
    """First car with a battery level -> {"name","soc","kwh","home","km","charging"} or {}"""
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
        cars = [(c, (st.get("values") or {}).get(c.get("vin")) or (st.get("values") or {}).get(c.get("id"))) for c in st.get("vehicles") or []]
    except (OSError, ValueError, AttributeError):
        return {}
    for c, v in cars:
        if not isinstance(v, dict) or _num(v.get("battery")) is None or now - (_num(v.get("updated")) or 0) > MAX_AGE:
            continue
        return {"name": str(c.get("label") or c.get("name") or "Auto 2")[:30], "soc": _num(v["battery"]), "kwh": _num(v.get("battery_capacity")),
                "home": None if v.get("at_home") is None else int(bool(v["at_home"])), "km": _num(v.get("autonomy")),
                "charging": None if v.get("charging") is None else int(bool(v["charging"]))}
    return {}


def read_trips(path):
    """Logbook of the Stellantis plugin -> [(start_ts, end_ts, home place at the end?)] sorted"""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    out.append((float(r["start_ts"]), float(r["end_ts"]), str(r.get("end_place") or "").strip().lower() == "zuhause"))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except OSError:
        return []
    return sorted(out)


def home_at(trips, ts):
    """1/0 or None (before the first trip); while driving = 0"""
    state = None
    for start, end, home in trips:
        if start > ts:
            break
        state = 1 if home and end <= ts else 0
    return state


def compute(live, stell, cfg, now):
    """-> (values, names)"""
    v, names = {}, {i: quellen.namen(cfg)["car%d_name" % i] for i in (1, 2)}
    if stell and cfg.get("_stellantis", True) and names[2] == DEFAULTS["car2_name"]:
        names[2] = stell["name"]
    cars = {1: {"soc": held(live, "soc1", now), "home": held(live, "home1", now), "kwh": cfg.get("car1_kwh")},
            2: stell if stell and cfg.get("_stellantis", True) else {"soc": held(live, "soc2", now), "home": held(live, "home2", now), "kwh": cfg.get("car2_kwh")}}
    for i, c in cars.items():
        if c.get("home") is not None:
            v["auto%d_zuhause" % i] = int(bool(c["home"]))
        if c.get("soc") is None:
            continue
        v["soc_auto%d_proz" % i] = round(c["soc"], 1)
        own = held(live, "ziel%d" % i, now, 3 * 86400)                 # the car's own target, 0 = unknown
        target = float(own if own is not None and own >= 20 else 100 if i in cfg.get("_voll", {}) else cfg.get("recommend_soc_target") or 80)
        leave = datetime.datetime.fromtimestamp(departure(cfg, i, now))
        v.update({"auto%d_abfahrt" % i: leave.strftime("%H:%M"), "auto%d_abfahrt_tag" % i: TAGE[leave.weekday()], "auto%d_voll" % i: int(i in cfg.get("_voll", {}))})
        v["auto%d_ziel_proz" % i] = round(target)
        kwh = c.get("kwh") or cfg.get("car%d_kwh" % i) or 0
        if kwh:
            v["auto%d_akku_kwh" % i] = round(float(kwh), 1)
        v["auto%d_bedarf_kwh" % i] = round(max(0.0, target - c["soc"]) / 100 * kwh / LADEWIRKUNGSGRAD, 1)
    if cars[2].get("km") is not None:
        v["auto2_reichweite_km"] = round(cars[2]["km"])
    if cars[2].get("charging") is not None:
        v["auto2_laedt"] = cars[2]["charging"]
    return v, names
