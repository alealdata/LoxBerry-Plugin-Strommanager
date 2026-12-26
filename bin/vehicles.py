"""Autos: Ladestand und Anwesenheit.

Auto 1 kommt aus Loxone (api.php?ingest=soc1 / home1), Auto 2 aus dem Plugin "Stellantis" (Elektroauto mit Batteriewert),
ersatzweise ebenfalls aus Loxone (soc2 / home2). Hier wird nur gelesen, nie geschaltet.
"""
import json
import os

import quellen

MAX_AGE = 7 * 86400            # Loxone sends on change only: a parked car keeps its value for days
DEFAULTS = {"car1_name": "Auto 1", "car1_kwh": 77.0, "car2_name": "Auto 2", "car2_kwh": 50.0}
FLOATS = ("car1_kwh", "car2_kwh")
LADEWIRKUNGSGRAD = 0.9


def defs(names):
    out = []
    for i in (1, 2):
        n = names.get(i) or "Auto %d" % i
        out += [("soc_auto%d_proz" % i, n + " Ladestand", "%", True), ("auto%d_akku_kwh" % i, n + " Akkugröße", "kWh", True), ("auto%d_zuhause" % i, n + " zuhause (1/0)", "", True),
                ("auto%d_ziel_proz" % i, n + " Ladeziel", "%", True), ("auto%d_bedarf_kwh" % i, n + " Ladebedarf bis Ziel", "kWh", True)]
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
        target = float(own if own is not None and own >= 20 else cfg.get("recommend_soc_target") or 80)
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
