"""Zählerwerte aus Loxone -> Stundenwerte, Viertelstunden-Spitzen und Tagessummen.

Loxone schickt Leistungen in kW (api.php?ingest=grid|pv|load), api.php hängt jeden Wert an eine Datei an ("ts name wert").
Jeder Wert gilt bis zum nächsten, höchstens HOLD_S lang; danach gilt der Zeitraum als nicht gemessen.
Netz: + = Bezug, − = Lieferung.
"""
import datetime

DEVICES = ("wp1", "wp2", "wwpower", "autos", "waschen")
METRICS = ("grid", "pv", "load") + DEVICES
HOLD_S = 15 * 60
HOLD_NULL_S = 20 * 3600          # Loxone wiederholt 0 nicht: PV bleibt nachts einfach 0
HOLD_NULL_DEVICE_S = 72 * 3600     # Geräte stehen oft tagelang
QUARTER = 900
QUARTER_MIN_S = 600              # kürzer gemessene Viertelstunden zählen nicht als Spitze

STAT_VALUES = [
    ("produktion_heute", "Produktion heute bisher", "kWh", True),
    ("produktion_monat", "Produktion Monat", "kWh", True),
    ("produktion_jahr", "Produktion Jahr", "kWh", True),
    ("bezug_heute_kwh", "Netzbezug heute", "kWh", True),
    ("lieferung_heute_kwh", "Einspeisung heute", "kWh", True),
    ("autarkie_heute_proz", "Autarkie heute", "%", True),
    ("kosten_heute_eur", "Stromkosten heute", "€", True),
    ("erloes_heute", "Erlös heute", "€", True),
    ("bezug_monat_kwh", "Netzbezug Monat", "kWh", True),
    ("kosten_monat_eur", "Stromkosten Monat (ohne Fixkosten)", "€", True),
    ("erloes_monat_eur", "Erlös Monat", "€", True),
]
NAMES = {"wp1": "wp1", "wp2": "wp2", "wwpower": "ww_strom", "autos": "autos", "waschen": "waschen"}


def device_defs(names):
    """names = {device key: caption}"""
    out = []
    for k, n in names.items():
        if k != "wwpower":
            out.append((NAMES[k] + "_kw", n + " Leistung", "kW", True))
        out += [(NAMES[k] + "_heute_kwh", n + " Strom heute", "kWh", True), (NAMES[k] + "_monat_kwh", n + " Strom Monat", "kWh", True)]
    return out


LIVE_VALUES = [
    ("pv_w", "PV-Leistung", "W", True),
    ("verbrauch_w", "Hausverbrauch", "W", True),
    ("netz_w", "Netz (− = Einspeisung)", "W", True),
    ("einspeisung_w", "Einspeisung", "W", True),
    ("bezug_w", "Netzbezug", "W", True),
    ("batterie_w", "Batterie (− = Entladen)", "W", True),
    ("batterie_soc", "Batterie-Ladestand", "%", True),
    ("autark", "Autarkie", "%", True),
]


def parse(text):
    """'ts name value' lines -> [(ts, name, value)] sorted; junk is skipped"""
    out = []
    for line in (text or "").splitlines():
        p = line.split()
        if len(p) != 3 or p[1] not in METRICS:
            continue
        try:
            ts, v = float(p[0]), float(p[2])
        except ValueError:
            continue
        if v == v and abs(v) <= 1000:
            out.append((ts, p[1], v))
    return sorted(out, key=lambda x: x[0])


def new_day(seed=None):
    """Empty day; `seed` = what is already known of this day (values loaded before)"""
    s = seed or {}
    n = float(s.get("n") or 0)
    return {"load": list(s.get("load") or [0.0] * 24), "pv": list(s.get("pv") or [0.0] * 24), "bezug": list(s.get("bezug") or [0.0] * 24),
            "lieferung": list(s.get("lieferung") or [0.0] * 24), "n": n, "pv_n": float(s.get("pv_n", n)), "netz_n": float(s.get("netz_n") or 0), "spitze": s.get("spitze"),
            "geraete": {k: {"h": list(g["h"]), "n": g["n"]} for k, g in (s.get("geraete") or {}).items()}}


def _close_quarter(q, days):
    """finished quarter hour -> daily peak"""
    if q and q["sek"] >= QUARTER_MIN_S:
        dt = datetime.datetime.fromtimestamp(q["start"])
        d = days.get(dt.date().isoformat())
        kw = round(q["kwh"] / q["sek"] * 3600, 2)
        if d is not None and (not d.get("spitze") or kw > d["spitze"][0]):
            d["spitze"] = [kw, dt.strftime("%H:%M")]


def _add(state, days, seeds, name, v, a, b):
    """constant power v (kW) from a to b"""
    while a < b:
        e = min(b, (int(a) // QUARTER + 1) * QUARTER)
        dt = datetime.datetime.fromtimestamp(a)
        key = dt.date().isoformat()
        if key not in days:
            days[key] = new_day(seeds.get(key))
        d, kwh = days[key], v * (e - a) / 3600.0
        if name == "load":
            d["load"][dt.hour] += max(0.0, kwh)
            d["n"] += (e - a) / 300.0
        elif name == "pv":
            d["pv"][dt.hour] += max(0.0, kwh)
            d["pv_n"] += (e - a) / 300.0
        elif name in DEVICES:
            g = d.setdefault("geraete", {}).setdefault(name, {"h": [0.0] * 24, "n": 0.0})
            g["h"][dt.hour] += max(0.0, kwh)
            g["n"] += (e - a) / 300.0
        else:
            d["bezug" if v > 0 else "lieferung"][dt.hour] += abs(kwh)
            d["netz_n"] += (e - a) / 300.0
            start = int(a) // QUARTER * QUARTER
            q = state.get("q")
            if not q or q["start"] != start:
                _close_quarter(q, days)
                q = state["q"] = {"start": start, "kwh": 0.0, "sek": 0.0}
            q["kwh"] += max(0.0, kwh)
            q["sek"] += e - a
        a = e


def integrate(store, samples, now, seeds):
    """store = {"state": {...}, "days": {date: day}}; `seeds` = known days for the first contact with a date. Changes store."""
    state, days = store.setdefault("state", {}), store.setdefault("days", {})
    samples = [s for s in samples if s[0] <= now + 60]
    for name in METRICS:
        cur = state.get(name)
        for ts, v in [(t, v) for t, m, v in samples if m == name] + [(now, None)]:
            ts = min(ts, now)
            if cur:
                hold = HOLD_S if cur["v"] >= 0.02 or name in ("grid", "load") else HOLD_NULL_S if name == "pv" else HOLD_NULL_DEVICE_S
                end = min(ts, cur["ts"] + hold)
                if end > cur["upto"]:
                    _add(state, days, seeds, name, cur["v"], cur["upto"], end)
                cur["upto"] = max(cur["upto"], ts)
            if v is not None:
                cur = state[name] = {"v": v, "ts": ts, "upto": max(ts, cur["upto"] if cur else ts)}
    q = state.get("q")
    if q and q["start"] + QUARTER <= now:
        _close_quarter(q, days)
        state["q"] = None
    return store


def rounded(day):
    out = dict(day)
    for k in ("load", "pv", "bezug", "lieferung"):
        out[k] = [round(x, 3) for x in day.get(k) or [0.0] * 24]
    for k in ("n", "pv_n", "netz_n"):
        out[k] = round(day.get(k) or 0, 1)
    out["geraete"] = {k: {"h": [round(x, 3) for x in g["h"]], "n": round(g["n"], 1)} for k, g in (day.get("geraete") or {}).items()}
    return out


def totals(day, date, prices):
    """Sums of one day; prices = {hour start: (bezug ct, lieferung ct)}"""
    t = {"pv": round(sum(day.get("pv") or []), 2), "load": round(sum(day.get("load") or []), 2)}
    for k, g in (day.get("geraete") or {}).items():
        t[k] = round(sum(g["h"]), 2)
    if (day.get("netz_n") or 0) <= 0:
        return t
    t["bezug"], t["lieferung"] = round(sum(day["bezug"]), 2), round(sum(day["lieferung"]), 2)
    t["netz_anteil"] = round(min(1.0, day["netz_n"] / max(1.0, day.get("n") or 0)), 2)
    if day.get("spitze"):
        t["spitze"] = day["spitze"]
    cost, gain, known = 0.0, 0.0, False
    d = datetime.date.fromisoformat(date)
    for h in range(24):
        p = prices.get(int(datetime.datetime(d.year, d.month, d.day, h).timestamp()))
        if p:
            known = True
            cost += day["bezug"][h] * p[0] / 100
            gain += day["lieferung"][h] * p[1] / 100
    if known:
        t["kosten"], t["erloes"] = round(cost, 3), round(gain, 3)
        import kosten                                                    # kosten is loaded later than this module
        dev = kosten.measured(day, date, prices)
        if dev:
            t["geraete_eur"] = dev
    return t


def stats(all_totals, base, today):
    """base = {"d": date, "monat": kWh, "jahr": kWh}: production of month/year before the date the own counting starts"""
    v, key = {}, today.isoformat()
    t = all_totals.get(key) or {}
    if "pv" in t:
        v["produktion_heute"] = t["pv"]
    month = {d: x for d, x in all_totals.items() if d[:7] == key[:7] and d <= key}
    year = {d: x for d, x in all_totals.items() if d[:4] == key[:4] and d <= key}
    start = (base or {}).get("d") or min(all_totals or [key])
    for name, part, n in (("monat", month, 7), ("jahr", year, 4)):
        before = float((base or {}).get(name) or 0) if start[:n] == key[:n] else 0.0
        if part:
            v["produktion_" + name] = round(before + sum(x.get("pv") or 0 for d, x in part.items() if d >= start), 1)
    for k in DEVICES:
        if k in t:
            v[NAMES[k] + "_heute_kwh"] = t[k]
            v[NAMES[k] + "_monat_kwh"] = round(sum(x.get(k) or 0 for x in month.values()), 1)
    if "bezug" in t:
        v["bezug_heute_kwh"], v["lieferung_heute_kwh"] = t["bezug"], t["lieferung"]
        if t.get("load", 0) > 0.5 and t.get("netz_anteil", 0) >= 0.9:
            v["autarkie_heute_proz"] = round(max(0.0, 1 - t["bezug"] / t["load"]) * 100)
        v["bezug_monat_kwh"] = round(sum(x.get("bezug") or 0 for x in month.values()), 1)
    if "kosten" in t:
        v["kosten_heute_eur"], v["erloes_heute"] = round(t["kosten"], 2), round(t["erloes"], 2)
        v["kosten_monat_eur"] = round(sum(x.get("kosten") or 0 for x in month.values()), 2)
        v["erloes_monat_eur"] = round(sum(x.get("erloes") or 0 for x in month.values()), 2)
        saved = {d: sum(y["spart"] for y in x["geraete_eur"].values()) for d, x in month.items() if x.get("geraete_eur")}
        if saved:
            v["ersparnis_heute_eur"], v["ersparnis_monat_eur"] = round(saved.get(key, 0.0), 2), round(sum(saved.values()), 2)
    return v


def live(grid, pv, load, soc):
    """kW values (None = unknown or too old) -> values in W"""
    v = {}
    if pv is not None:
        v["pv_w"] = round(max(0.0, pv) * 1000)
    if load is not None:
        v["verbrauch_w"] = round(abs(load) * 1000)
    if grid is not None:
        v["netz_w"] = round(grid * 1000)
        v["bezug_w"], v["einspeisung_w"] = max(0, v["netz_w"]), max(0, -v["netz_w"])
    if None not in (pv, load, grid):
        v["batterie_w"] = round((pv + grid - abs(load)) * 1000)      # was übrig bleibt, geht in den Speicher
    if soc is not None:
        v["batterie_soc"] = round(soc)
    if None not in (load, grid) and abs(load) > 0.02:
        v["autark"] = max(0, min(100, round((1 - max(0.0, grid) / abs(load)) * 100)))
    return v
