#!/usr/bin/env python3
"""Baut docs/strommanager-demo.html: die echte Oberfläche des Plugins mit den Daten eines erfundenen Hauses.

    python demo/make_demo.py

Das Plugin läuft dafür in einem leeren temporären LoxBerry-Ordner. Miniserver, Börse und Wetter sind hier nachgebildet,
es gibt keine Netzwerkzugriffe und keine Daten einer echten Anlage.
"""
import datetime as dtm
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = tempfile.mkdtemp(prefix="lb_demo_")
os.environ["LBHOMEDIR"] = HOME
FOLDER = "bin"                                             # the plugin takes the name of its folder
for sub in ("config/plugins/bin", "data/plugins/bin", "log/plugins/bin", "config/system", "data/plugins/weather4lox", "data/plugins/pvsolcast_ng"):
    os.makedirs(os.path.join(HOME, sub), exist_ok=True)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "bin"))

DAY = dtm.date(2026, 3, 19)
FIRST = dtm.date(2025, 10, 27)                              # after the end of summer time: every day has 24 hours
SCENES = [("morgen", "Morgen", 7, 20, "Der Tag beginnt: Die Sonne ist noch schwach, der Strom gerade teuer. Der Fahrplan legt die Verbraucher in die Mittagsstunden."),
          ("mittag", "Mittag", 12, 40, "Viel Sonne: Überschuss geht in Speicher, Warmwasser und Autos statt für wenig Geld ins Netz."),
          ("abend", "Abend", 19, 10, "Teure Abendstunden: Der Speicher versorgt das Haus. Die Preise für morgen sind bekannt und der neue Plan steht.")]
FRAMES = 6

# ------------------------------------------------------------------ clock
CLOCK = [dtm.datetime(2026, 3, 19).timestamp()]
_date, _dt = dtm.date, dtm.datetime


class Date(_date):
    @classmethod
    def today(cls):
        return _date.fromtimestamp(CLOCK[0])


class DateTime(_dt):
    @classmethod
    def now(cls, tz=None):
        return _dt.fromtimestamp(CLOCK[0], tz)


time.time = lambda: CLOCK[0]

import einspeisung  # noqa: E402
import loxone  # noqa: E402
import page  # noqa: E402
import prices  # noqa: E402
import solarweb  # noqa: E402
import temperature  # noqa: E402

# ------------------------------------------------------------------ the invented house
rnd = random.Random(7)
N = ((DAY - FIRST).days + 3) * 24
START = _dt(FIRST.year, FIRST.month, FIRST.day)


def when(i):
    return START + dtm.timedelta(hours=i)


sky, warmth, mood, walk = [], [], [], 0.0
for d in range(N // 24):
    day = FIRST + dtm.timedelta(days=d)
    walk = 0.75 * walk + rnd.gauss(0, 1.7)
    warmth.append(8.5 - 8.5 * math.cos((day - dtm.date(2026, 1, 20)).days / 365 * 2 * math.pi) + walk)
    sky.append(rnd.choice((0.2, 0.35, 0.6, 0.8, 0.9, 0.95)))
    mood.append(rnd.gauss(0, 1.6))
T = (DAY - FIRST).days
sky[T - 1], sky[T], sky[T + 1] = 0.7, 0.88, 0.45
warmth[T - 1], warmth[T], warmth[T + 1] = 6.2, 6.8, 5.1
mood[T], mood[T + 1] = 0.5, 1.8


def sun(i, clear):
    t = when(i)
    x = (t - _dt(t.year, 6, 21)).days / 365.25 * 2 * math.pi
    half, top = 6 + 2.0 * math.cos(x), 7.0 + 1.6 * math.cos(x)
    h = t.hour + 0.5 - 12.2
    return top * max(0.0, math.cos(h / half * math.pi / 2)) ** 1.5 * clear if abs(h) < half else 0.0


out = [warmth[i // 24] - 3.4 * math.cos((when(i).hour - 3) / 24 * 2 * math.pi) + rnd.gauss(0, 0.2) for i in range(N)]
prog = [round(sun(i, sky[i // 24]), 3) for i in range(N)]
pv = [round(max(0.0, x * rnd.uniform(0.82, 1.1)), 3) for x in prog]


def price(i):
    h, we = when(i).hour, when(i).weekday() >= 5
    base = [9.2, 8.8, 8.5, 8.4, 8.7, 9.9, 12.6, 14.8, 14.1, 11.2, 8.1, 5.9, 4.4, 3.9, 4.8, 7.0, 10.2, 13.9, 16.8, 17.4, 14.6, 12.2, 10.8, 9.8][h]
    return round((base + mood[i // 24]) * (0.85 if we else 1.0) - (3.5 * sky[i // 24] - 2 if 10 <= h <= 15 else 0), 3)


free = lambda i: when(i).weekday() >= 5  # noqa: E731
home = [int(free(i) or not 8 <= when(i).hour < 15 or rnd.random() < 0.05) if when(i).weekday() != 5 or not 9 <= when(i).hour < 13 else 0 for i in range(N)]
heat, room, ww_t, ww_kw, base, car, wash = ([0.0] * N for _ in range(7))
soc, bat, ts, tw = [50.0] * N, [0.0] * N, 22.2, 52.0
TAU, K = 170.0, 1.15 / 24
for i in range(N):
    h = when(i).hour
    room[i], ww_t[i] = round(ts, 2), round(tw, 1)
    need = K * max(0.0, 17.5 + (ts - 22) - out[i])
    pause = (i // 24) % 5 in (1, 2) and (h >= 22 or h < 5)          # some nights with a setback
    heat[i] = 0.0 if pause else round(max(0.0, need * rnd.uniform(0.9, 1.1) + 0.12 * K * TAU * (22.2 - ts)), 3)
    ts += (heat[i] - need) / (K * TAU) + 0.02 * pv[i] - 0.004
    ts = min(23.6, ts)
    draw = 0.28 + {6: 2.2, 7: 1.6, 12: 0.5, 18: 0.8, 19: 1.4, 20: 1.1}.get(h, 0.1) * (1.4 if free(i) else 1.0) * (1 if home[i] or h < 8 else 0.1) * rnd.uniform(0.6, 1.4)
    if tw < 46.5 or (11 <= h <= 13 and tw < 52):
        ww_kw[i] = 0.62
    elif i and ww_kw[i - 1] > 0 and tw < 54:
        ww_kw[i] = 0.62
    tw += ww_kw[i] / 0.19 - draw
    wash[i] = round(rnd.uniform(0.5, 0.9), 2) if h in (10, 19) and rnd.random() < 0.55 else 0.0
    base[i] = round((0.32 + (0.28 if home[i] else 0) + {6: 0.3, 7: 0.4, 12: 0.5, 18: 0.9, 19: 0.8, 20: 0.4}.get(h, 0)) * rnd.uniform(0.85, 1.2) * (1.1 if free(i) else 1), 3)
    car[i] = 5.5 if (i // 24) % 3 == 0 and 18 <= h <= 20 and i // 24 != T else 0.0
load = [round(base[i] + heat[i] + ww_kw[i] + car[i] + wash[i], 3) for i in range(N)]
x = 40.0
for i in range(N):
    soc[i] = round(x, 1)
    bat[i] = max(-5.0, min(5.0, load[i] - pv[i]))                     # + discharging
    if bat[i] > 0:
        bat[i] = min(bat[i], max(0.0, (x - 12) / 10))
    else:
        bat[i] = -min(-bat[i], max(0.0, (100 - x) / 10))
    x -= bat[i] * 10                                                  # 10 kWh battery
grid = [round(load[i] - pv[i] - bat[i], 3) for i in range(N)]

# ------------------------------------------------------------------ Loxone structure with invented blocks
UID = lambda n: "1a0000%02x-0001-0001-ffffeeeeddddcccc" % n  # noqa: E731
rooms = {"r%d" % i: {"name": n} for i, n in enumerate(("Technik", "Wohnzimmer", "Garage", "Zentral", "Hauswirtschaft", "Außen"))}
cats = {"c0": {"name": "Energie"}, "c1": {"name": "Klima"}, "c2": {"name": "Fahrzeuge"}}
METER = {"statisticV2": {"groups": [{"id": 1, "accumulated": True, "dataPoints": [{"output": "total", "format": "%.1f kWh"}]}]}}
REC = {"statistic": {"outputs": [{"id": 0}]}}


def block(name, typ, r, c="c0", fmt="", kind="", **more):
    return dict({"name": name, "type": typ, "room": "r%d" % r, "cat": c, "details": {k: v for k, v in (("format", fmt), ("actualFormat", fmt), ("type", kind)) if v}}, **more)


BLOCKS = [block("Energiefluss", "EFM", 0), block("Speicher", "Meter", 0, fmt="%.2f kW", kind="storage"), block("Wärmepumpe", "Meter", 0, fmt="%.2f kW", **METER),
          block("Warmwasser Zähler", "Meter", 0, fmt="%.2f kW", **METER), block("Warmwasser", "InfoOnlyAnalog", 0, "c1", "%.1f°", **REC),
          block("Raumregler Zentral", "IRoomControllerV2", 3, "c1", **REC), block("Außentemperatur Nord", "InfoOnlyAnalog", 5, "c1", "%.1f°", **REC),
          block("Temperatur Wohnzimmer", "InfoOnlyAnalog", 1, "c1", "%.1f°", **REC), block("Vorlauf Fußbodenheizung", "InfoOnlyAnalog", 0, "c1", "%.1f°"),
          block("Rücklauf Fußbodenheizung", "InfoOnlyAnalog", 0, "c1", "%.1f°"), block("Wallbox-Manager", "WallboxManager", 2, "c2"), block("Anwesenheit Haus", "CentralPresence", 3),
          block("VW ID.4 Ladestand", "InfoOnlyAnalog", 2, "c2", "%.0f%%"), block("VW ID.4 zuhause", "InfoOnlyDigital", 2, "c2"), block("VW ID.4 Ladeziel", "InfoOnlyAnalog", 2, "c2", "%.0f%%"),
          block("Renault 5 Ladestand", "InfoOnlyAnalog", 2, "c2", "%.0f%%"), block("Renault 5 zuhause", "InfoOnlyDigital", 2, "c2"),
          block("Waschmaschine", "Meter", 4, fmt="%.2f kW", **METER), block("Trockner", "Meter", 4, fmt="%.2f kW", **METER), block("Geschirrspüler", "Meter", 1, fmt="%.2f kW", **METER)]
STRUCT = json.dumps({"rooms": rooms, "cats": cats, "controls": {UID(n): b for n, b in enumerate(BLOCKS)}})
JITTER = [0.0]


def at(row, t):
    """value at this moment, between the hours"""
    f = (t - START.timestamp()) / 3600
    i = max(0, min(N - 2, int(f)))
    return row[i] + (row[i + 1] - row[i]) * (f - i)


def now_values():
    t, i = CLOCK[0], int((CLOCK[0] - START.timestamp()) // 3600)
    h = when(i).hour
    p = max(0.0, at([0.0] + pv, t + 1800)) * (1 + JITTER[0])           # value in the middle of the hour
    wp, ww, w = heat[i], ww_kw[i], wash[i]
    if h in (12,):
        ww, w = 0.62, 0.55
    a = 3.7 if 12 <= h <= 13 else 0.0                                  # the car follows the plan at noon
    lo = base[i] * (1 + JITTER[0] / 2) + wp + ww + w + a
    s = {7: 21.0, 12: 74.0, 19: 82.0}.get(h, max(15.0, min(96.0, at(soc, t)))) + JITTER[0] * 2
    b = max(-3.0, min(3.0, lo - p)) if 13 < s < 99 else 0.0
    return {"p": p, "wp": wp, "ww": ww, "w": w, "a": a, "lo": lo, "s": s, "g": lo - p - b, "i": i, "t": t}


def outputs(_ms, uuid):
    v, n = now_values(), next(k for k in range(len(BLOCKS)) if UID(k) == uuid)
    name = BLOCKS[n]["name"]
    r = lambda x, d=2: round(x, d)  # noqa: E731
    simple = {"Warmwasser": r(at(ww_t, v["t"]), 1), "Außentemperatur Nord": r(at(out, v["t"]), 1), "Temperatur Wohnzimmer": r(at(room, v["t"]), 1),
              "Vorlauf Fußbodenheizung": 30.4 if v["wp"] > 0.05 else 24.6, "Rücklauf Fußbodenheizung": 26.1 if v["wp"] > 0.05 else 24.3,
              "VW ID.4 Ladestand": 48, "VW ID.4 zuhause": 1, "VW ID.4 Ladeziel": 80, "Renault 5 Ladestand": 63, "Renault 5 zuhause": int(not 8 <= when(v["i"]).hour < 12)}
    if name in simple:
        return [("", float(simple[name]))]
    return {"Energiefluss": [("", r(v["lo"])), ("Gpwr", r(v["g"])), ("Cpwr", r(v["lo"])), ("Ppwr", r(v["p"]))], "Speicher": [("", r(v["s"], 0)), ("Slvl", r(v["s"], 0))],
            "Wärmepumpe": [("Pf", r(v["wp"]))], "Warmwasser Zähler": [("Pf", r(v["ww"]))], "Wallbox-Manager": [("Cp", v["a"])],
            "Anwesenheit Haus": [("P", float(home[v["i"]] or when(v["i"]).hour >= 12))], "Raumregler Zentral": [("", r(at(room, v["t"]), 1))],
            "Waschmaschine": [("Pf", v["w"])]}.get(name, [("", 0.0), ("Pf", 0.0)])


def counter(_nr, uuid, since, until):
    name = next(b["name"] for k, b in enumerate(BLOCKS) if UID(k) == uuid)
    row = {"Wärmepumpe": heat, "Warmwasser Zähler": ww_kw, "Waschmaschine": wash}.get(name, [0.0] * N)
    a, b = _date.fromtimestamp(since), _date.fromtimestamp(until)
    return {when(d * 24).date().isoformat(): row[d * 24:d * 24 + 24] for d in range(N // 24) if a <= when(d * 24).date() < b}


def record(_ms, uuid, month):
    name = next(b["name"] for k, b in enumerate(BLOCKS) if UID(k) == uuid)
    row = {"Warmwasser": ww_t, "Raumregler Zentral": room, "Temperatur Wohnzimmer": room, "Außentemperatur Nord": out}[name]
    return "".join('<S T="%s" V="%.2f"/>' % (when(i).strftime("%Y-%m-%d %H:00:00"), row[i]) for i in range(N)
                   if when(i).strftime("%Y%m") == month and when(i).timestamp() <= CLOCK[0]).encode()


def fetch(start=None, end=None):
    last = _dt.combine(_date.fromtimestamp(CLOCK[0]), dtm.time()).timestamp() + (48 if _dt.fromtimestamp(CLOCK[0]).hour >= 14 else 24) * 3600
    first = int(START.timestamp())
    return [{"start": t, "end": t + 3600, "ct": price(((t - first) // 3600) % N if t >= first else (t // 3600) % 24)} for t in range(int(start), int(min(end or last, last)), 3600)]


def nothing(*_a, **_k):
    raise RuntimeError("Netzwerkzugriff in der Demo")


prices.fetch = fetch
prices.fetch_tarife = lambda url: json.load(open(os.path.join(ROOT, "config", "netztarife.json"), encoding="utf-8"))
temperature.fetch = lambda station, a, b, timeout=20: {(a + dtm.timedelta(days=i)).isoformat(): round(sum(out[k * 24:k * 24 + 24]) / 24, 1) for i in range((b - a).days + 1)
                                                       for k in [((a + dtm.timedelta(days=i)) - FIRST).days] if 0 <= k < N // 24}
loxone.get = lambda ms, path, timeout=8: STRUCT if "LoxAPP3" in path else nothing()
loxone.get_raw, loxone.outputs, loxone.record = nothing, outputs, record
solarweb.quellen.read_blocks.__defaults__ = (outputs, None)
solarweb.live_read.__defaults__ = solarweb.live_now.__defaults__ = (outputs,)
solarweb.read_counter = counter
solarweb.miniserver_ports = lambda now, refresh=False, read=None: ({}, [{"name": "Miniserver Demo", "datei": "", "ein": 0, "error": ""}])
einspeisung.update = lambda data, markt, today: (data, "")
dtm.date, dtm.datetime = Date, DateTime

# ------------------------------------------------------------------ what the plugin would have collected
S = solarweb
S.write_json(S.TARIFE_BUNDLED, prices.fetch_tarife(""))
S.write_json(S.GENERAL_JSON, {"Miniserver": {"1": {"Name": "Miniserver Demo", "Ipaddress": "192.168.1.10", "Port": "80", "Admin_raw": "demo", "Pass_raw": "demo"}}})
S.save(json.dumps({"price_enabled": True, "bezug_mwst_pct": 20, "bezug_aufschlag_ct": 1.5, "grid_enabled": True, "grid_area": "oberoesterreich", "limit_kw": 11, "battery_kwh": 10, "battery_kw": 5,
                   "battery_min_soc": 12, "peak_enabled": True, "car1_name": "VW ID.4", "car1_kwh": 77, "car2_name": "Renault 5", "car2_kwh": 52, "car2_ready": "06:15", "car_ready_we": "09:00", "car1_min_soc": 50, "car_kw": 5.5, "ww_liter": 300, "ww_kw": 0.62, "ww_cop": 2.6, "ww_min": 45, "ww_max": 55,
                   "estrich_m2": 140, "estrich_cm": 6, "heiz_hub_k": 2, "raum_min": 21, "spitze_planen": True, "speicher_name": "Speicher", "mqtt_enabled": False}))
S.write_json(S.CONFIG, dict(S.read_json(S.CONFIG), key="DEMO"), 0o600)      # a key that nobody takes for a real one
book = S.structure(True)
quellen_cfg = {}
for k, p in book["vorschlag"].items():
    name = {c["u"]: c["n"] for c in book["controls"]}
    quellen_cfg[k] = {"typ": "baustein", "teile": [{"ms": t["ms"], "uuid": t["u"], "aus": t["aus"], "name": name[t["u"]]} for t in p.get("teile") or [p]]}
S.save(json.dumps({"quellen": quellen_cfg}))
cfg = S.load_config()

rows = fetch(START.timestamp(), _dt(DAY.year, DAY.month, DAY.day).timestamp() + 86400)
cost = {r["ts"]: (r["bezug"], r["lieferung"]) for r in S.price_series(cfg, {"prices": {"rows": rows}})}
hist, totals, presence = {}, {}, {}
for d in range(T):
    k, a = when(d * 24).date().isoformat(), slice(d * 24, d * 24 + 24)
    dev = {n: {"h": r[a], "n": 288} for n, r in (("wp1", heat), ("wwpower", ww_kw), ("autos", car), ("waschen", wash))}
    e = {"load": load[a], "pv": pv[a], "bezug": [max(0.0, x) for x in grid[a]], "lieferung": [max(0.0, -x) for x in grid[a]], "n": 288, "pv_n": 288, "netz_n": 288, "geraete": dev,
         "spitze": [round(max(grid[a]) * 1.1, 2), "%02d:15" % max(range(24), key=lambda h: grid[a][h])], "final": True}
    totals[k] = S.meter.totals(e, k, cost)
    if d >= T - 65:
        hist[k], presence[k] = e, {"anwesend": home[a], "auto1": home[a], "auto2": home[a]}
S.write_json(S.HISTORY, {"days": hist})
S.write_json(S.TOTALS, {"tage": totals})
S.write_json(S.PRESENCE, presence)
S.write_json(S.TEMPERATURES, {"klima": {"%02d" % (m + 1): x for m, x in enumerate([[0, -7], [2, -5], [6, 0], [10, 4], [15, 9], [19, 13], [21, 15], [20, 14], [16, 10], [10, 5], [5, -1], [1, -6]])}, "station": {}, "lokal": {when(d * 24).date().isoformat(): [round(x, 1) for x in out[d * 24:d * 24 + 24]] for d in range(T - 65, T)}})
sol = lambda d: [round(x, 2) for x in prog[d * 24:d * 24 + 24]]  # noqa: E731
S.write_json(os.path.join(S.SOLCAST_DIR, "state.json"), {"day": DAY.isoformat(), "hourly_td_kw": sol(T), "hourly_tm_kw": sol(T + 1), "hourly_td_kw_p10": [x * 0.7 for x in sol(T)], "hourly_td_kw_p90": [x * 1.15 for x in sol(T)]})
S.write_json(os.path.join(S.SOLCAST_DIR, "history.json"), {"days": {when(d * 24).date().isoformat(): {"sum": {"forecast_kwh": round(sum(prog[d * 24:d * 24 + 24]), 1)}} for d in range(T - 14, T)}})


def weather():
    t, i = CLOCK[0], int((CLOCK[0] - START.timestamp()) // 3600)
    kind = lambda c: "clear_day" if c > 0.8 else "partlycloudy_day" if c > 0.5 else "cloudy"  # noqa: E731
    folder = lambda n: os.path.join(S.WEATHER_DIR, n + ".json")  # noqa: E731
    S.write_json(folder("current"), {"current": {"time": {"epoch": t}, "temperature": {"air": round(at(out, t), 1)}, "wind": {"speed": 9}, "precipitation": {"rain1hr": 0}, "solarRadiation": round(pv[i] * 95),
                                                 "weatherCode": {"weather4lox": kind(sky[T]), "description": "Heiter"}, "sunrise": "06:06", "sunset": "18:12"}})
    S.write_json(folder("hourlyforecast"), {"hourlyforecast": [{"time": {"epoch": int(START.timestamp()) + k * 3600}, "temperature": {"air": round(out[min(N - 1, k)], 1)}} for k in range(i, i + 48)]})
    days = []
    for d in range(9):
        lo = min(out[(T + d) * 24:(T + d) * 24 + 24] or [3 + d % 3])
        days.append({"time": {"epoch": _dt(DAY.year, DAY.month, DAY.day, 12).timestamp() + d * 86400}, "temperature": {"min": {"air": round(lo, 1)}, "max": {"air": round(lo + 7 + d % 3, 1)}},
                     "weatherCode": {"weather4lox": ("clear_day", "cloudy", "partlycloudy_day", "clear_day", "cloudy_rain", "partlycloudy_day")[d % 6]}})
    S.write_json(folder("dailyforecast"), {"dailyforecast": days})


# ------------------------------------------------------------------ the day
def run():
    scenes, midnight = {}, _dt(DAY.year, DAY.month, DAY.day).timestamp()
    stops = {midnight + h * 3600 + m * 60: key for key, _, h, m, _ in SCENES}
    t = midnight + 60
    while stops:
        nxt = min(stops)
        CLOCK[0] = min(t, nxt)
        S.sample(S.load_config(), int(CLOCK[0]))
        if CLOCK[0] == nxt or _dt.fromtimestamp(CLOCK[0]).minute < 5:
            weather()
            S.update(send=lambda m: "", now=int(CLOCK[0]))
        if CLOCK[0] == nxt:
            key, frames = stops.pop(nxt), []
            st = S.state()
            st["ts"] = st["now"] = int(nxt)
            with open(S.PAGE, encoding="utf-8") as f:
                app = f.read()
            for n in range(FRAMES):
                CLOCK[0], JITTER[0] = nxt + 10 + 10 * n, rnd.uniform(-0.05, 0.05)
                r = S.live_now(int(CLOCK[0]))
                r["ts"] = int(nxt)
                frames.append(r)
            JITTER[0], CLOCK[0] = 0.0, nxt
            scenes[key] = {"state": st, "live": frames, "app": app, "now": int(nxt)}
        t += 300
    return scenes


def main():
    scenes = run()
    first = scenes[SCENES[0][0]]["state"]
    shared = {k: first[k] for k in first if all(s["state"][k] == first[k] for s in scenes.values())}
    for s in scenes.values():
        for k in shared:
            s["state"].pop(k)
    st = S.structure()
    data = {"shared": shared, "scenes": scenes, "list": [{"key": k, "name": n, "zeit": "%d:%02d" % (h, m), "text": x} for k, n, h, m, x in SCENES],
            "structure": {"ms": st["ms"], "controls": st["controls"], "vorschlag": st["vorschlag"]}, "outs": {}, "hints": S.hints(), "udp": S.udp_check(),
            "templates": {k: S.template(k, "http://192.168.1.20/plugins/strommanager/api.php") for k in ("http", "mqtt")},
            "devices": [{"ip": "192.168.1.41", "art": "Shelly", "name": "Netzzähler", "modell": "Pro 3EM", "werte": [{"n": "Leistung gesamt", "v": 0.42, "e": "kW", "adresse": "http://192.168.1.41/rpc/EM.GetStatus?id=0", "feld": "total_act_power", "faktor": 0.001, "passt": ["grid"]}]},
                        {"ip": "192.168.1.42", "art": "go-e", "name": "Wallbox Garage", "modell": "Charger", "werte": [{"n": "Ladeleistung", "v": 3.7, "e": "kW", "adresse": "http://192.168.1.42/api/status?filter=nrg", "feld": "nrg.11", "faktor": 0.001, "passt": ["autos"]}]}]}
    for n, b in enumerate(BLOCKS):
        data["outs"]["1/" + UID(n)] = [{"n": a, "v": x} for a, x in outputs(None, UID(n))]
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\!--")
    read = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()  # noqa: E731
    version = [x.split("=")[1].strip() for x in read("plugin.cfg").splitlines() if x.startswith("VERSION=")][0]
    html = read("demo", "shell.html")
    for mark, text in (("/*UI_CSS*/", read("webfrontend", "htmlauth", "ui.css")), ("/*UI_JS*/", read("webfrontend", "htmlauth", "ui.js").replace("</script", "<\\/script")), ("/*DATA*/null", raw), ("{{VERSION}}", version)):
        assert html.count(mark) == 1, mark
        html = html.replace(mark, text)
    path = os.path.join(ROOT, "docs", "strommanager-demo.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("%s: %d kB" % (path, len(html.encode()) // 1024))
    for k, s in scenes.items():
        v = s["state"]["values"]
        print(k, {x: v.get(x) for x in ("pv_w", "verbrauch_w", "netz_w", "batterie_w", "batterie_soc", "ww_temp", "gesamt_ct", "pv_prognose_heute_kwh", "verbrauch_prognose_heute_kwh", "haus_haelt_h", "absenkung_text", "ww_prognose_24h_kwh", "ww_kwh_je_grad", "heiz_puffer_gelernt_h", "daten_ok")}, [t["titel"] for t in s["state"]["advice"]], sorted(s["state"]["charts"]))


try:
    main()
finally:
    dtm.date, dtm.datetime = _date, _dt
    for h in list(S.LOG.handlers):
        h.close()
        S.LOG.removeHandler(h)
    shutil.rmtree(HOME, ignore_errors=True)
