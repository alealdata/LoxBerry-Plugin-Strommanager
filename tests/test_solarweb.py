#!/usr/bin/env python3
"""Tests for the Strommanager plugin. Run:  python tests/test_solarweb.py   (no network)"""
import json
import os
import re
import sys
import tempfile
import time
from datetime import date, datetime, datetime as D, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")
# a self-contained LoxBerry home so solarweb.py's module paths point into a temp dir
LBHOME = tempfile.mkdtemp(prefix="lb_sw_")
os.environ["LBHOMEDIR"] = LBHOME
for sub in ("config/plugins/bin", "data/plugins/bin", "log/plugins/bin", "config/system"):
    os.makedirs(os.path.join(LBHOME, sub), exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "bin"))

import abgleich  # noqa: E402
import advisor  # noqa: E402
import charts  # noqa: E402
import effizienz  # noqa: E402
import einspeisung  # noqa: E402
import estrich  # noqa: E402
import fahrplan  # noqa: E402
import absenktest  # noqa: E402
import anwesenheit  # noqa: E402
import absenkung  # noqa: E402
import haus  # noqa: E402
import heizbedarf  # noqa: E402
import heizung  # noqa: E402
import kosten  # noqa: E402
import lastmanager  # noqa: E402
import loxone  # noqa: E402
import suche  # noqa: E402
import meter  # noqa: E402
import page  # noqa: E402
import peak  # noqa: E402
import peakmonat  # noqa: E402
import prices  # noqa: E402
import projekt  # noqa: E402
import pv  # noqa: E402
import quellen  # noqa: E402
import steuerung  # noqa: E402
import speicher  # noqa: E402
import temperature  # noqa: E402
import udp  # noqa: E402
import vehicles  # noqa: E402
import vergleich  # noqa: E402
import warmwasser  # noqa: E402
import wwtemp  # noqa: E402
import weather  # noqa: E402
import zonen  # noqa: E402
import solarweb  # noqa: E402

PASS = [0]
FAIL = []


def check(cond, msg):
    PASS[0] += 1
    if not cond:
        FAIL.append(msg)
        print("  FAIL:", msg)




# ---------------------------------------------------------------- save / template / state

AWATTAR = None


def _rows():
    global AWATTAR
    if AWATTAR is None:
        with open(os.path.join(FIX, "awattar.json"), "rb") as f:
            AWATTAR = prices.parse(f.read())
    return AWATTAR


def test_prices_parse():
    rows = _rows()
    check(len(rows) == 24, "awattar 24 rows")
    check(rows[0]["ct"] == round(218.29 / 10, 3), "EUR/MWh -> ct/kWh")
    check(all(rows[i]["start"] <= rows[i + 1]["start"] for i in range(len(rows) - 1)), "rows sorted")
    check(rows[0]["start"] == 1797775200 and rows[0]["end"] == 1797778800, "timestamps in seconds")
    try:
        prices.parse(b'{"data":[{"start_timestamp":1,"end_timestamp":2,"marketprice":1,"unit":"ct/kWh"}]}')
        check(False, "wrong unit should fail")
    except prices.PriceError:
        check(True, "wrong unit -> PriceError")


def test_prices_compute():
    rows = _rows()
    now = rows[0]["start"] + 1800
    cfg = {"bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": -2}
    v = prices.compute(rows, cfg, now)
    spot = rows[0]["ct"]
    check(v["boerse_ct"] == spot, "boerse = spot net")
    check(abs(v["bezug_ct"] - (spot + 10) * 1.2) < 0.01, "bezug formula")
    check(abs(v["lieferung_ct"] - (spot - 2)) < 0.01, "lieferung formula")
    check(v["boerse_min_ct"] <= spot <= v["boerse_max_ct"], "today min<=now<=max")
    check(v["boerse_min_ct"] <= v["boerse_avg_ct"] <= v["boerse_max_ct"], "avg within range")
    check(v["boerse_guenstig"] == int(spot <= v["boerse_avg_ct"]), "guenstig flag")
    check(len(v["boerse_min_zeit"]) == 5 and v["boerse_min_zeit"].endswith(":00"), "min time HH:00")
    check("boerse_naechste_ct" in v, "next hour present")
    check(prices.compute([], cfg, now) == {}, "no rows -> empty")
    old = rows[0]["start"] - 10 * 86400
    check(prices.compute(rows, cfg, old) == {}, "no current hour -> empty")


def test_window_helpers():
    check(prices.parse_hm("22:00") == 1320, "parse_hm 22:00")
    check(prices.parse_hm("6:5") == 365, "parse_hm single digit")
    check(prices.parse_hm("24:00") is None, "parse_hm rejects 24")
    check(prices.parse_hm("ab:cd") is None, "parse_hm rejects text")
    check(prices.in_window(1380, 1320, 360) and prices.in_window(120, 1320, 360), "wrap window covers 23:00 and 02:00")
    check(not prices.in_window(720, 1320, 360), "wrap window excludes noon")
    check(prices.in_window(600, 540, 1020), "normal window 09:00-17:00 covers 10:00")
    check(prices.in_window(100, 300, 300), "from==to means whole day")


def test_markups_for():
    import datetime as _dt
    cfg = {"bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": 0,
           "price_windows": [{"name": "Nacht", "from": "22:00", "to": "06:00", "bezug_aufschlag_ct": 4}]}
    m, name = prices.markups_for(cfg, _dt.datetime(2026, 12, 20, 2, 0))
    check(name == "Nacht" and m["bezug_aufschlag_ct"] == 4 and m["bezug_mwst_pct"] == 20, "window overrides only its given field")
    m2, name2 = prices.markups_for(cfg, _dt.datetime(2026, 12, 20, 12, 0))
    check(name2 == "Standard" and m2["bezug_aufschlag_ct"] == 10, "outside window uses base")


def test_prices_window_compute():
    rows = _rows()
    now = rows[0]["start"] + 1800     # 15:30 local (fixture starts 15:00)
    spot = rows[0]["ct"]
    cfg = {"bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": 0,
           "price_windows": [{"name": "Abend", "from": "15:00", "to": "16:00", "bezug_aufschlag_ct": 2}]}
    v = prices.compute(rows, cfg, now)
    check(v["tarif_fenster"] == "Abend", "compute reports active window name")
    check(abs(v["bezug_ct"] - (spot + 2) * 1.2) < 0.01, "window markup applied in compute")
    cfg["price_windows"] = [{"name": "Nacht", "from": "00:00", "to": "05:00", "bezug_aufschlag_ct": 2}]
    v2 = prices.compute(rows, cfg, now)
    check(v2["tarif_fenster"] == "Standard" and abs(v2["bezug_ct"] - (spot + 10) * 1.2) < 0.01, "outside window uses base in compute")


def test_clean_windows():
    w = solarweb.clean_windows([{"name": "Tag", "from": "06:00", "to": "22:00", "bezug_aufschlag_ct": "7,5", "lieferung_faktor": ""}])
    check(w[0]["from"] == "06:00" and w[0]["bezug_aufschlag_ct"] == 7.5 and "lieferung_faktor" not in w[0], "clean parses comma, drops empty field")
    check(w[0]["name"] == "Tag", "clean keeps name")
    check(solarweb.clean_windows(None) == [] and solarweb.clean_windows("") == [], "empty -> []")
    for bad, why in [([{"from": "6", "to": "22:00"}], "bad time"),
                     ([{"from": "06:00", "to": "22:00", "bezug_mwst_pct": 150}], "mwst out of range"),
                     ([{"from": "06:00", "to": "22:00", "bezug_aufschlag_ct": "x"}], "bad number"),
                     ([{"from": "06:00", "to": "22:00"}] * (prices.MAX_WINDOWS + 1), "too many"),
                     ("notalist", "not a list")]:
        try:
            solarweb.clean_windows(bad)
            check(False, "clean_windows should reject " + why)
        except ValueError:
            check(True, "clean_windows rejects " + why)


def _tarife():
    return {"stand": "2026", "netzverlust_default_ct": 0.5,
            "abgaben": {"elektrizitaetsabgabe_ct": 0.1, "oekostrom_foerderbeitrag_ct": 0.62, "gebrauchsabgabe_ct": 0.0},
            "fixkosten": {"messentgelt_monat_eur": 2.40, "grundpauschale_jahr_eur": 54.0, "oekostrompauschale_jahr_eur": 19.02},
            "gebiete": {"wien": {"name": "Wien", "netznutzung_ct": 6.98}}}


def test_bundled_tarife_valid():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "netztarife.json")
    t = json.load(open(p, encoding="utf-8"))
    check(isinstance(t.get("gebiete"), dict) and "wien" in t["gebiete"], "bundled netztarife.json valid")
    on = {"grid_enabled": True, "grid_area": "wien"}
    check(prices.resolve_grid(t, on, D(2026, 12, 31, 23))["netznutzung_ct"] == 6.98, "bundled resolves Wien 2026")
    ooe = dict(on, grid_area="oberoesterreich")
    g = prices.resolve_grid(t, ooe, D(2027, 1, 1))
    check((g["netznutzung_ct"], g["netzverlust_ct"], g["elektrizitaetsabgabe_ct"], g["messentgelt_monat_eur"], g["grundpauschale_jahr_eur"]) == (6.42, 0.559, 1.5, 0.0, 82.8), "2027 values start on 1 January")
    for when, low in ((D(2027, 3, 31, 12), 0), (D(2027, 4, 1, 10), 1), (D(2027, 4, 1, 16), 0), (D(2027, 9, 30, 15), 1), (D(2027, 2, 1, 2), 0),
                      (D(2027, 10, 1, 2), 1), (D(2027, 12, 31, 23), 1), (D(2027, 12, 31, 5), 0)):
        g = prices.resolve_grid(t, ooe, when)
        check(g["netznutzung_ct"] == (5.14 if low else 6.42) and bool(g["niedertarif"]) == bool(low), "low tariff at %s" % when)
    check(prices.resolve_grid(t, dict(ooe, grid_snap=False), D(2027, 5, 1, 12))["netznutzung_ct"] == 6.42, "low tariff can be switched off")
    check(prices.resolve_grid(t, dict(ooe, grid_override={"netznutzung_ct": 7}), D(2027, 5, 1, 12))["netznutzung_ct"] == 7, "own value beats low tariff")
    check(all(set(e["gebiete"]) == set(t["gebiete"]) for e in t["ab"]), "every area has the new values")


def test_resolve_grid():
    t = _tarife()
    check(prices.resolve_grid(t, {"grid_enabled": False, "grid_area": "wien"}) is None, "disabled -> None")
    check(prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "xx"}) is None, "unknown area -> None")
    g = prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "wien"})
    check(g["netznutzung_ct"] == 6.98 and g["netzverlust_ct"] == 0.5 and g["elektrizitaetsabgabe_ct"] == 0.1, "grid from tarife + defaults")
    g2 = prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "wien", "grid_override": {"netznutzung_ct": 7.5, "gebrauchsabgabe_ct": 1.0}})
    check(g2["netznutzung_ct"] == 7.5 and g2["gebrauchsabgabe_ct"] == 1.0 and g2["oekostrom_foerderbeitrag_ct"] == 0.62, "override replaces only given fields")


def test_grid_total_compute():
    rows = _rows()
    now = rows[0]["start"] + 1800
    spot = rows[0]["ct"]
    cfg = {"bezug_aufschlag_ct": 3.0, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": 0}
    g = prices.resolve_grid(_tarife(), {"grid_enabled": True, "grid_area": "wien"})
    v = prices.compute(rows, cfg, now, g)
    net = spot + 3.0 + 6.98 + 0.5 + 0.1 + 0.62 + 0.0
    check(abs(v["gesamt_ct"] - round(net * 1.2, 2)) < 0.01, "gesamt = (energie + netz + abgaben) * (1 + MwSt)")
    check(abs(v["netzkosten_ct"] - 7.48) < 0.001 and abs(v["abgaben_ct"] - 0.72) < 0.001, "netzkosten and abgaben sums")
    check(abs(v["fixkosten_monat_eur"] - round((2.40 + (54.0 + 19.02) / 12.0) * 1.2, 2)) < 0.01, "fixkosten per month incl USt")
    check("gesamt_ct" not in prices.compute(rows, cfg, now, None), "no grid -> no gesamt")


def test_clean_grid_override():
    o = solarweb.clean_grid_override({"netznutzung_ct": "7,5", "gebrauchsabgabe_ct": "", "foo": 1})
    check(o == {"netznutzung_ct": 7.5}, "clean_grid_override parses comma, drops empty and unknown")
    check(solarweb.clean_grid_override(None) == {}, "None -> {}")
    check(solarweb.clean_grid_override({}) == {}, "empty object -> {}")
    check(solarweb.clean_grid_override([]) == {}, "empty list (PHP empty object) -> {}")
    try:
        solarweb.clean_grid_override({"netznutzung_ct": "abc"})
        check(False, "should reject bad number")
    except ValueError:
        check(True, "rejects bad number")


import consumption  # noqa: E402
import rechnung  # noqa: E402
import recommend  # noqa: E402


def test_recommend():
    on = {"recommend_enabled": True, "recommend_price_ct": 20.0, "recommend_pv_surplus_w": 1400.0, "recommend_soc_target": 80.0}
    check(recommend.compute({"gesamt_ct": 10, "einspeisung_w": 3000}, {"recommend_enabled": False}) == {}, "recommend off -> no values")
    r = recommend.compute({"gesamt_ct": 30, "einspeisung_w": 3000, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 2 and r["laden_jetzt"] == 1 and r["laden_quelle"] == "PV", "PV surplus -> level 2")
    r = recommend.compute({"gesamt_ct": 12, "einspeisung_w": 200, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 1 and r["laden_quelle"] == "Netz", "cheap grid, no PV -> level 1")
    r = recommend.compute({"gesamt_ct": 30, "einspeisung_w": 200, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 0 and r["laden_jetzt"] == 0, "expensive, no PV -> wait")
    r = recommend.compute({"gesamt_ct": 12, "einspeisung_w": 3000, "soc_auto1_proz": 90, "soc_auto2_proz": 85}, on)
    check(r["laden_empfehlung"] == 0 and "Zielladung" in r["laden_grund"], "all cars at target -> no charge")
    r = recommend.compute({"gesamt_ct": 12, "einspeisung_w": 200}, on)
    check(r["laden_empfehlung"] == 1, "no SOC known -> assume need")
    r = recommend.compute({"gesamt_ct": 30, "einspeisung_w": 0, "bezug_w": 100, "autos_kw": 3.0, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 2, "a car charging with surplus keeps the signal")
    r = recommend.compute({"gesamt_ct": 30, "einspeisung_w": 0, "bezug_w": 11000, "autos_kw": 11.0, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 0, "a car charging from the grid is no surplus")
    planned = {"gesamt_ct": 12, "soc_auto1_proz": 40, "auto1_laden_jetzt": 0}
    check(recommend.compute(planned, on)["laden_jetzt"] == 0 and recommend.compute(planned, dict(on, recommend_price_mode="fix"))["laden_jetzt"] == 1, "fixed price instead of the plan")
    r = recommend.compute({"gesamt_ct": 25, "soc_auto1_proz": 40, "auto1_laden_jetzt": 1}, dict(on, recommend_price_mode="fix"))
    check(r["laden_jetzt"] == 0 and "teuer" in r["laden_grund"], "fixed price: too expensive although planned")


def _history(end, n, base=1.0, charge_every=0):
    """n complete days before `end`; charge_every=k: every k-th day 11 kWh at 13 h and 14 h"""
    out = {}
    for i in range(1, n + 1):
        load = [base * (2 if 17 <= h < 22 else 0.5) for h in range(24)]
        if charge_every and i % charge_every == 0:
            load[13] = load[14] = 11.0
        out[(end - timedelta(days=i)).isoformat()] = {"load": load, "pv": [0.0] * 10 + [1.0] * 4 + [0.0] * 10, "n": 288, "batt": [1.9, 10], "final": True}
    return out


DAY = date(2026, 12, 16)                                   # a Wednesday
AT = D(2026, 12, 16, 12, 0).timestamp()


def test_consumption_model():
    days = consumption.usable(_history(DAY, 28, charge_every=2), DAY.isoformat())
    m = consumption.build_model(days)
    check(m["days"] == 28 and abs(m["level"] - 21.0) < 2.2, "base level without charging: %s" % m["level"])
    check(abs(m["charge"] - 9.0) < 0.01, "charging split off: 2 x (11-2) every other day")
    check(abs(sum(m["charge_shape"][13:15]) - 1) < 1e-9, "charging happens at 13/14 h")
    rising = _history(DAY, 28)
    for i in range(1, 6):
        d = rising[(DAY - timedelta(days=i)).isoformat()]
        d["load"] = [x * 2 for x in d["load"]]
    check(consumption.build_model(consumption.usable(rising, DAY.isoformat()))["level"] > 27, "level follows the last days")
    check(len(consumption.usable(dict(_history(DAY, 3), **{"2026-12-01": {"load": [1] * 24, "n": 20}}), DAY.isoformat())) == 3, "incomplete days ignored")


def test_consumption_presence():
    hist, pres = _history(DAY, 28), {}
    for k, d in hist.items():
        away = date.fromisoformat(k).day % 2 == 0
        pres[k] = {"anwesend": [0 if away else 1] * 24}
        d["load"] = [x * (0.7 if away else 1.3) for x in d["load"]]
    m = consumption.build_model(consumption.usable(hist, DAY.isoformat()), pres)
    e = m["effects"]["anwesend"]["faktor"]
    check(e[1] > 1.15 and e[0] < 0.85, "presence effect learned: %s" % e)
    away, home = (sum(consumption.base_hours(m, DAY.isoformat(), {"anwesend": x}, 12)) for x in (False, True))
    check(home > away, "somebody at home -> higher forecast")
    check("auto1" not in m["effects"], "no effect without data")


def test_consumption_compute():
    hist, stored = _history(DAY, 28, charge_every=2), {}
    hist[DAY.isoformat()] = {"load": [0.5] * 12 + [0.0] * 12, "pv": [0.0] * 24, "n": 144}
    v, h, st = consumption.compute(hist, {}, stored, {"load": 1.5, "presence": 1.0, "persons": 3.0}, {}, AT)
    check(v["verbrauch_heute_kwh"] == 6.0 and len(h["load"]) == 48, "consumed so far from Solar.web: %s" % v["verbrauch_heute_kwh"])
    check(abs(v["verbrauch_prognose_heute_kwh"] - sum(h["load"][:24])) < 0.1, "chart and total agree")
    check(abs(v["verbrauch_prognose_heute_kwh"] - v["verbrauch_heute_kwh"] - v["verbrauch_prognose_rest_kwh"]) < 0.02, "so far + rest = total")
    check(abs(v["verbrauch_prognose_morgen_kwh"] - 30) < 2.5, "tomorrow = base + usual charging")
    check((v["anwesend"], v["personen"], v["verbrauch_jetzt_kw"], v["verbrauch_lernphase"]) == (1, 3, 1.5, 0), "live values passed on")
    check(stored[DAY.isoformat()] == v["verbrauch_prognose_heute_kwh"], "today's first forecast kept")
    full, _, _ = consumption.compute(hist, {}, {}, {}, {"auto1_bedarf_kwh": 0.0, "auto2_bedarf_kwh": 20.0, "auto2_zuhause": 0}, AT)
    check(full["verbrauch_prognose_morgen_kwh"] < v["verbrauch_prognose_morgen_kwh"] - 8, "cars full or away -> no charging expected")
    v, h, st = consumption.compute(_history(DAY, 2), {}, {}, {}, {}, AT)
    check(h is None and st["lernphase"] and "verbrauch_prognose_heute_kwh" not in v, "too little history -> no forecast")
    check(consumption.compute({}, {}, {}, {}, {}, AT)[1] is None, "empty history is fine")
    v, _, _ = consumption.compute(_history(DAY, 28), {}, {(DAY - timedelta(days=1)).isoformat(): 31.5}, {}, {}, AT)
    check(v["verbrauch_gestern_kwh"] == 19.5 and v["verbrauch_gestern_prognose_kwh"] == 31.5, "yesterday: real and forecast")
    check(v["verbrauch_prognose_treffer"] < 100, "stored forecast counts in the score")


def test_vehicles():
    d = tempfile.mkdtemp()
    f, t = os.path.join(d, "s.json"), os.path.join(d, "l.jsonl")
    car = {"battery": 60, "battery_capacity": 50, "autonomy": 180, "charging": False, "at_home": 1, "updated": AT - 3600}
    json.dump({"vehicles": [{"vin": "P", "name": "Benziner"}, {"vin": "V", "name": "OpelCombo", "label": None}], "values": {"P": {"battery": None}, "V": car}}, open(f, "w"))
    st = vehicles.read_stellantis(f, AT)
    check(st["name"] == "OpelCombo" and st["soc"] == 60, "electric car found")
    live = {"soc1": {"v": 71, "ts": AT - 2 * 86400}, "home1": {"v": 0, "ts": AT - 2 * 86400}}
    v, names = vehicles.compute(live, st, {"car1_name": "Enyaq", "car1_kwh": 77, "car2_name": "Auto 2", "recommend_soc_target": 80}, AT)
    check(names == {1: "Enyaq", 2: "OpelCombo"} and v["soc_auto1_proz"] == 71 and v["auto1_zuhause"] == 0, "values sent on change stay valid")
    check(v["auto2_bedarf_kwh"] == 11.1 and v["auto2_reichweite_km"] == 180 and v["auto2_laedt"] == 0, "need of car 2: %s" % v)
    check("soc_auto1_proz" not in vehicles.compute({"soc1": {"v": 71, "ts": AT - 9 * 86400}}, {}, {}, AT)[0], "a week old -> unknown")
    check(vehicles.read_stellantis(f, AT + 30 * 86400) == {} and vehicles.read_stellantis(f + "x", AT) == {}, "old or missing file")
    with open(t, "w") as o:
        o.write(json.dumps({"start_ts": 100, "end_ts": 200, "end_place": "Arbeit"}) + "\nkaputt\n" + json.dumps({"start_ts": 300, "end_ts": 400, "end_place": "Zuhause"}) + "\n")
    tr = vehicles.read_trips(t)
    check([vehicles.home_at(tr, x) for x in (50, 150, 250, 350, 450)] == [None, 0, 0, 0, 1], "presence from the logbook")


def _hours(prices_, pv_=0.0, load=1.0, feed=5.0):
    t0 = int(D(2026, 12, 16, 0).timestamp())
    return [{"ts": t0 + i * 3600, "part": 1.0, "bezug": float(p), "lieferung": feed, "pv": pv_[i] if isinstance(pv_, list) else pv_, "load": load} for i, p in enumerate(prices_)]


def test_advisor_battery():
    n = D(2026, 12, 16, 0).timestamp()
    cfg = dict(advisor.DEFAULTS)
    cheap_night = _hours([10] * 6 + [50] * 12)
    v, tips, _ = advisor.compute(_hours([10] * 3 + [50] * 12), 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 2 and v["speicher_netzladen_kwh"] > 9 and v["speicher_vorteil_ct"] > 200, "empty battery, cheap night -> charge from the grid: %s" % v)
    check(advisor.compute(cheap_night, 20, 12.5, {}, {}, dict(cfg, battery_grid_charge=False), n)[0]["speicher_modus"] == 0, "grid charging forbidden")
    v, _, _ = advisor.compute(_hours([20] * 5 + [60] * 10), 60, 12.5, {}, {}, dict(cfg, battery_grid_charge=False), n)
    check(v["speicher_modus"] == 1, "expensive hours to come -> hold: %s" % v)
    v, _, _ = advisor.compute(_hours([30] * 15), 60, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 0 and v["speicher_vorteil_ct"] == 0, "flat price -> normal operation")
    v, _, _ = advisor.compute(_hours([30, 31] * 8), 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 0, "tiny difference is not worth the wear")
    plan, gain = advisor.plan_battery(cheap_night, 0, 10, 5, 3)
    check(all(-1e-6 <= p["soc"] <= 10 + 1e-6 and p["charge"] <= 5 + 1e-6 and p["discharge"] <= 1 + 1e-6 for p in plan), "limits kept, no export from the battery")
    check(advisor.plan_battery(_hours([25, 40, 10, 60, 30, 20] * 4, [0, 2, 3, 0, 0, 0] * 4), 3, 10, 5, 3)[1] > 0, "plan beats normal operation")
    check("speicher_modus" not in advisor.compute(cheap_night, None, 12.5, {}, {}, cfg, n)[0], "no battery level -> no battery advice")
    check(advisor.compute(cheap_night[:2], 50, 12.5, {}, {}, cfg, n) == ({}, [], {}), "too few prices")


def test_advisor_cars():
    n = D(2026, 12, 16, 0).timestamp()
    cfg, names = dict(advisor.DEFAULTS), {1: "Enyaq", 2: "Combo"}
    h = _hours([30, 10, 12, 40, 40, 40, 40, 5, 5, 5])
    v, tips, _ = advisor.compute(h, None, None, {"auto1_bedarf_kwh": 20.0, "auto1_zuhause": 1, "auto2_bedarf_kwh": 20.0, "auto2_zuhause": 0, "soc_auto2_proz": 40}, names, cfg, n)
    check(v["auto1_laden_zeit"] == "01:00–03:00" and v["auto1_laden_jetzt"] == 0 and v["auto1_laden_ct"] == 10.9, "cheapest hours before 07:00: %s" % v)
    check(v["auto2_laden_zeit"] == "unterwegs" and v["auto2_laden_jetzt"] == 0, "car away")
    v, tips, _ = advisor.compute(_hours([10] * 4), None, None, {"auto1_bedarf_kwh": 80.0}, names, cfg, n)
    check(v["auto1_laden_jetzt"] == 1 and any("fehlen noch" in t["text"] for t in tips), "not enough time -> said so")
    sun = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 12, 12, 0]
    v, _, _ = advisor.compute(_hours([30] * 13, sun), None, None, {"auto1_bedarf_kwh": 20.0}, names, dict(cfg, car_ready="13:00"), n)
    check(v["auto1_laden_zeit"] == "10:00–12:00" and v["geraete_zeit"] == "10:00–12:00", "own solar surplus is cheapest: %s" % v)
    _, tips, _ = advisor.compute(_hours([30] * 13, sun, feed=-2.0), None, None, {}, names, cfg, n)
    check(any(t["art"] == "einspeisung" for t in tips), "negative feed-in price -> hint")
    r = recommend.compute({"gesamt_ct": 5, "auto1_laden_jetzt": 0, "soc_auto1_proz": 40}, dict(recommend.DEFAULTS, recommend_enabled=True))
    check(r["laden_jetzt"] == 0, "charging plan beats the fixed threshold")
    r = recommend.compute({"einspeisung_w": 5000, "soc_auto1_proz": 40, "auto1_zuhause": 0}, dict(recommend.DEFAULTS, recommend_enabled=True))
    check(r["laden_jetzt"] == 0 and "zuhause" in r["laden_grund"], "no car at home -> no signal")


def test_build_hours():
    t0 = int(D(2026, 12, 16, 0).timestamp())
    ser = [{"ts": t0 + i * 3600, "bezug": 1, "lieferung": 1} for i in range(48) if i != 30]
    h = advisor.build_hours(ser, None, [1.0] * 48, t0, t0 + 12.5 * 3600)
    check(h[0]["ts"] == t0 + 12 * 3600 and h[0]["part"] == 0.5 and len(h) == 18, "starts in the current hour, stops at a gap")


def test_charts():
    t0 = int(D(2026, 12, 16, 0).timestamp())
    ser = [{"ts": t0 + i * 3600, "bezug": 30 - i, "lieferung": 5 - i, "boerse": 1} for i in range(48)]
    c = charts.price_chart(ser, True, AT)
    check(c.count('class="hit"') == 48 and 'class="now"' in c and "NaN" not in c and "Bezug gesamt" in c, "price chart")
    check(charts.price_days_chart(ser, True, AT).count('class="hit"') == 2, "daily means")
    check(charts.price_chart([], True, AT) == "" and charts.energy_chart(t0, None, None, AT) == "", "no data -> no chart")
    check(charts.energy_chart(t0, [0.0] * 24 + [None] * 24, [1.0] * 48, AT).count('class="hit"') == 48, "gap in one line is fine")


def test_tarife_update():
    solarweb.write_json(solarweb.TARIFE_BUNDLED, json.load(open(os.path.join(ROOT, "config", "netztarife.json"), encoding="utf-8")))
    bundled = solarweb.load_tarife()
    orig = prices.fetch_tarife
    try:
        prices.fetch_tarife = lambda url: _tarife()
        r = solarweb.update_tarife()
        check(r["ok"] and not r["neu"] and solarweb.load_tarife() == bundled, "older online table never replaces the shipped one")
        newer = dict(bundled, version=99)
        prices.fetch_tarife = lambda url: newer
        r = solarweb.update_tarife()
        check(r["neu"] and solarweb.load_tarife()["version"] == 99, "newer online table is used")
        check(not solarweb.update_tarife()["neu"], "second time nothing new")

        def broken(url):
            raise prices.PriceError("kaputt")
        prices.fetch_tarife = broken
        last = {}
        check(not solarweb.check_tarife(last, 5)["ok"] and last == {"tarife_checked": 5, "tarife_error": "kaputt"}, "failed update is remembered, table stays")
        check(solarweb.load_tarife()["version"] == 99, "table survives a failed update")
    finally:
        prices.fetch_tarife = orig
        os.remove(solarweb.TARIFE_DATA)


def test_cron_folder():
    cron = open(os.path.join(ROOT, "cron", "cron.05min"), encoding="utf-8").read()
    folder = re.search(r"(?m)^FOLDER=(\S+)", open(os.path.join(ROOT, "plugin.cfg"), encoding="utf-8").read()).group(1)
    check(re.findall(r"/bin/plugins/([^/]+)/", cron) == [folder], "cron job calls the plugin's own folder")
    minute = open(os.path.join(ROOT, "cron", "cron.01min"), encoding="utf-8").read()
    check(set(re.findall(r"/bin/plugins/([^/]+)/", minute)) == {folder} and "solarweb.py\" sample" in minute and re.search(r"udp-live </dev/null >/dev/null 2>&1 &\n", minute), "minute job too, UDP in the background")


def test_pv():
    d = tempfile.mkdtemp()
    hours = [0] * 9 + [1, 2, 3, 2, 1, 1] + [0] * 9
    json.dump({"day": DAY.isoformat(), "hourly_td_kw": hours, "hourly_tm_kw": [x * 2 for x in hours], "hourly_td_kw_p10": hours, "hourly_td_kw_p90": hours},
              open(os.path.join(d, "state.json"), "w"))
    y, b = (DAY - timedelta(days=1)).isoformat(), (DAY - timedelta(days=2)).isoformat()
    json.dump({"days": {y: {"sum": {"forecast_kwh": 20}}, b: {"sum": {"forecast_kwh": 20}}, "x": {}}}, open(os.path.join(d, "history.json"), "w"))
    s = pv.read_solcast(d, DAY)
    check(sum(s["today"]) == 10 and s["past"] == {y: 20.0, b: 20.0}, "solcast read")
    v, h = pv.compute(s, {y: 2.0, b: 2.0}, AT)
    check(v["pv_korrektur_proz"] == 10 and v["pv_prognose_heute_kwh"] == 1.0 and v["pv_prognose_morgen_kwh"] == 2.0, "snow: corrected: %s" % v)
    check(v["solcast_heute_kwh"] == 10 and abs(sum(h[:24]) - 1) < 1e-9 and abs(v["pv_prognose_rest_kwh"] - 0.4) < 1e-9, "raw value kept, hours scaled, rest from noon")
    check(pv.compute({}, {}, AT) == ({}, None), "nothing known")
    n = pv.read_solcast(d, DAY + timedelta(days=1))
    check(sum(n["today"]) == 20 and n["tomorrow"] is None, "after midnight yesterday's 'tomorrow' is today")
    check(pv.compute(n, {}, AT + 86400)[1][24] is None, "tomorrow unknown -> gap, no crash")
    check(pv.read_solcast(d, DAY + timedelta(days=2)) == {} and pv.read_solcast(d + "/x", DAY) == {}, "outdated or missing -> nothing")


T0 = int(D(2026, 12, 16).timestamp())


def _flow(a, b, step=60, **kw):
    """constant values every `step` seconds"""
    return [(float(t), k, x) for t in range(a, b, step) for k, x in kw.items()]


def test_meter():
    check(meter.parse("1 grid 2\nx\n2 foo 3\n0 pv nan\n0 load 1.5") == [(0.0, "load", 1.5), (1.0, "grid", 2.0)], "samples parsed, junk skipped")
    st = {}
    meter.integrate(st, _flow(T0, T0 + 3600, grid=2.0, load=3.0), T0 + 3600, {})
    d = st["days"][DAY.isoformat()]
    check(abs(d["bezug"][0] - 2) < 1e-6 and abs(d["load"][0] - 3) < 1e-6 and abs(d["n"] - 12) < 1e-6, "one hour of 2/3 kW")
    check(d["spitze"][0] == 2.0, "quarter-hour peak: %s" % d["spitze"])
    meter.integrate(st, _flow(T0 + 3600, T0 + 4500, grid=9.0, load=1.0) + _flow(T0 + 4500, T0 + 5400, grid=-4.0, load=1.0), T0 + 5400, {})
    check(d["spitze"] == [9.0, "01:00"] and abs(d["lieferung"][1] - 1) < 1e-6 and abs(d["bezug"][1] - 2.25) < 1e-6, "peak with time, feed-in kept apart: %s" % d["spitze"])
    part = {}
    for i in range(0, 5400, 300):                       # the same in 5-minute runs of the cron job
        s = _flow(T0, T0 + 3600, grid=2.0, load=3.0) + _flow(T0 + 3600, T0 + 4500, grid=9.0, load=1.0) + _flow(T0 + 4500, T0 + 5400, grid=-4.0, load=1.0)
        meter.integrate(part, [x for x in s if T0 + i <= x[0] < T0 + i + 300], T0 + i + 300, {})
    check(abs(sum(part["days"][DAY.isoformat()]["bezug"]) - sum(d["bezug"])) < 1e-6 and part["days"][DAY.isoformat()]["spitze"] == d["spitze"], "result does not depend on the run interval")
    gap = {}
    meter.integrate(gap, [(T0, "load", 4.0), (T0, "pv", 0.0), (T0, "wp1", 0.0)], T0 + 7200, {})
    g = gap["days"][DAY.isoformat()]
    check(abs(sum(g["load"]) - 1) < 1e-6 and abs(g["n"] - 3) < 1e-6 and abs(g["pv_n"] - 24) < 1e-6, "a value holds 15 min, a zero of the PV longer")
    check(abs(g["geraete"]["wp1"]["n"] - 24) < 1e-6, "idle heat pump counts as measured")
    meter.integrate(gap, [(T0 + 7000, "load", 4.0)], T0 + 7200, {})
    check(abs(sum(g["load"]) - 1) < 1e-6, "late sample: time already closed is not counted twice")
    mid = {}
    meter.integrate(mid, _flow(T0 - 600, T0 + 600, grid=1.0), T0 + 600, {DAY.isoformat(): {"load": [1.0] * 24, "pv": [2.0] * 24, "n": 100}})
    check(len(mid["days"]) == 2 and mid["days"][DAY.isoformat()]["pv"][5] == 2.0, "split at midnight, known part of the day kept")
    # sums and statistics
    day = dict(meter.new_day(), load=[2.0] * 24, pv=[1.0] * 24, bezug=[1.0] * 24, lieferung=[0.5] * 24, n=288, netz_n=288, spitze=[3.0, "08:15"])
    day["geraete"] = {"wp1": {"h": [0.5] * 24, "n": 288}}
    t = meter.totals(day, "2026-12-16", {T0 + i * 3600: (30.0, 5.0) for i in range(24)})
    check((t["bezug"], t["kosten"], t["erloes"], t["wp1"]) == (24.0, 7.2, 0.6, 12.0), "daily totals: %s" % t)
    v = meter.stats({"2026-12-15": t, "2026-12-16": t, "2026-11-30": t}, {"d": "2026-12-15", "monat": 100, "jahr": 1000}, DAY)
    check(v["produktion_monat"] == 148 and v["produktion_jahr"] == 1048 and v["kosten_monat_eur"] == 14.4 and v["autarkie_heute_proz"] == 50, "basis + own days: %s" % v)
    check(meter.stats({"2027-01-01": t}, {"d": "2026-12-15", "monat": 100, "jahr": 1000}, date(2027, 1, 1))["produktion_jahr"] == 24, "new year starts at zero")
    check("autarkie_heute_proz" not in meter.stats({"2026-12-16": dict(t, netz_anteil=0.4)}, None, DAY), "half a day of grid data says nothing about autarky")
    x = meter.live(-1.0, 4.0, 2.0, 55)
    check((x["einspeisung_w"], x["bezug_w"], x["batterie_w"], x["autark"]) == (1000, 0, 1000, 100), "live flow: %s" % x)
    check(meter.live(None, None, None, None) == {}, "nothing known")


def test_lastmanager():
    q = {"q": {"start": T0, "kwh": 1.0, "sek": 450.0}}
    r = lastmanager.quarter(q, 4.0, T0 + 450)
    check(abs(r["mittel"] - 8) < 1e-6 and abs(r["erwartet"] - 6) < 1e-6 and abs(r["frei"](6.0)) < 1e-6 and abs(r["frei"](8.0) - 4) < 1e-6, "running quarter hour")
    check(lastmanager.quarter(q, None, T0) is None, "no grid value")
    tot = {"2026-12-10": {"spitze": [7.5, "18:15"]}, "2026-11-10": {"spitze": [20, "18:15"]}}
    grid = {"leistung_eur_kw": 5.0, "leistung_ueber10_eur_kw": None}
    v, tips, pk = lastmanager.compute({"bezug_mwst_pct": 20}, 6.0, q, 9.0, {}, tot, None, None, {}, 1.0, grid, T0 + 450)
    check(v["last_stufe"] == 2 and tips[0]["titel"].startswith("Jetzt Leistung") and v["leistung_frei_kw"] < 0, "over the limit")
    check(v["spitze_monat_kw"] == 7.5 and v["leistungskosten_monat_eur"] == 45.0, "power cost of this month only: %s" % v)
    check(lastmanager.power_cost(12, {"leistung_eur_kw": 2, "leistung_ueber10_eur_kw": 3}, 0) == 26, "two price steps")
    check(lastmanager.limit_of({"limit_kw": 0}, 11) == 11 and lastmanager.limit_of({"limit_kw": 8}, 11) == 8 and lastmanager.limit_of({}, None) is None, "own limit first")
    v, _, _ = lastmanager.compute({}, None, {}, 1.0, {}, {}, {"base": [1.0] * 48}, None, {T0 + 30 * 3600: 11.0}, 1.0, None, T0 + 60)
    check("last_stufe" not in v and v["spitze_prognose_morgen_kw"] > 12 and v["spitze_prognose_heute_kw"] < 2, "expected peaks: %s" % v)
    check(lastmanager.expected_peak([1.0], None, [11.0], 3.0, 1.0, 8.0) == 8.0 and lastmanager.expected_peak([1.0], None, [11.0], 9.0, 1.0, 8.0) == 9.0, "charging gives way at the limit, the house does not")
    # charging within the limit
    names, cfg = {1: "A", 2: "B"}, dict(advisor.DEFAULTS)
    need = {"auto1_bedarf_kwh": 20.0, "auto2_bedarf_kwh": 10.0}
    _, _, p = advisor.compute(_hours([10] * 7), None, None, need, names, cfg, T0, limit=6.0)
    check(max(p["auto_kw"].values()) <= 5.0 + 1e-6 and abs(sum(p["auto_kw"].values()) - 30) < 0.2, "both cars share the free power: %s" % p["auto_kw"])
    v, tips, p = advisor.compute(_hours([10] * 7), None, None, need, names, cfg, T0, limit=2.0)
    check(p["auto_kw"] == {} and v["auto1_laden_jetzt"] == 0 and "keine Leistung" in tips[0]["titel"], "too little power -> no charging")
    free = advisor.compute(_hours([10] + [12] * 6), None, None, {"auto1_bedarf_kwh": 20.0}, names, cfg, T0, limit=20.0)[2]
    dear = advisor.compute(_hours([10] + [12] * 6), None, None, {"auto1_bedarf_kwh": 20.0}, names, cfg, T0, limit=20.0, peak_ct=600.0, peak_now=4.0)[2]
    check(max(free["auto_kw"].values()) == 11 and max(dear["auto_kw"].values()) <= 4.01, "power price -> slower charging: %s" % dear["auto_kw"])
    b = advisor.plan_battery([dict(h, frei=1.0) for h in _hours([10] * 4 + [50] * 12)], 0, 10, 5, 3)[0]
    check(max(x["grid_charge"] for x in b) <= 1.0 + 1e-6, "battery charges within the limit")
    out, moved = consumption.cap_charging([1.0] * 4, [0, 10, 0, 0], None, 6.0)
    check(out == [0, 5.0, 5.0, 0.0] and moved == 5.0, "trend: charging spread over later hours")
    check(consumption.threshold(None) == 7.0 and consumption.threshold(4) == 4.5, "charging recognised with a low limit")


def test_temperature():
    raw = json.dumps({"timestamps": ["2026-12-14T00:00+00:00", "2026-12-15T00:00+00:00"], "features": [{"properties": {"parameters": {"tl_mittel": {"data": [4.0, None]}}}}]})
    check(temperature.parse(raw) == {"2026-12-14": 4.0}, "GeoSphere answer")
    try:
        temperature.parse("{}")
        check(False, "bad format")
    except temperature.TemperatureError:
        check(True, "bad format rejected")
    store = {"station": {"2026-12-%02d" % i: 5.0 for i in range(1, 15)}, "lokal": {"2026-12-%02d" % i: [3.0] * 24 for i in range(1, 16)}}
    temperature.remember(store, {T0 + i * 3600: 0.0 for i in range(48)}, T0)
    t, v = temperature.days(store, {}, T0)
    check(v == {"temperatur_heute_mittel": 0.0, "temperatur_morgen_mittel": 0.0} and t["2026-12-16"] == 2.0 and t["2026-12-15"] == 5.0, "local forecast in terms of the station: %s" % v)
    check(set(temperature.STATIONS) == set(prices.tarife_at(json.load(open(os.path.join(ROOT, "config", "netztarife.json"), encoding="utf-8")), date(2027, 1, 2))["gebiete"]), "a station for every grid area")
    hist, temps = _history(DAY, 50), {}
    for i, k in enumerate(sorted(hist)):
        temps[k] = float(i % 10)
        hist[k]["load"] = [x + (15 - temps[k]) * 2 / 24 for x in hist[k]["load"]]
    m = consumption.build_model(consumption.usable(hist, DAY.isoformat()), {}, temps)
    check(abs(m["heiz"][0] - 2) < 0.4, "2 kWh per degree learned: %s" % m["heiz"][0])
    check(consumption.level_for(m, -5) > consumption.level_for(m, 10) + 15 and consumption.level_for(m, None) == m["level"], "colder -> more")
    base = {k: dict(e, load=list(e["load"])) for k, e in hist.items()}
    a = consumption.compute(base, {}, {}, {}, {}, AT, dict(temps, **{"2026-12-17": -10.0}))[0]
    b = consumption.compute(base, {}, {}, {}, {}, AT, dict(temps, **{"2026-12-17": 12.0}))[0]
    check(a["verbrauch_prognose_morgen_kwh"] > b["verbrauch_prognose_morgen_kwh"] + 20 and a["verbrauch_je_grad_kwh"] > 1, "cold day tomorrow in the forecast")
    check(consumption.build_model(consumption.usable(hist, DAY.isoformat()))["heiz"] is None, "no temperatures -> as before")


def test_weather():
    d = tempfile.mkdtemp()
    now = AT
    check(weather.read(d, now) == ({}, {}, {}), "plugin missing -> nothing")
    json.dump({"current": {"time": {"epoch": now - 600}, "temperature": {"air": 3.2}, "wind": {"speed": 18}, "precipitation": {"rain1hr": 0.4}, "solarRadiation": 120, "sunrise": "07:52", "sunset": "16:14",
                           "weatherCode": {"weather4lox": "overcast_rain_2", "description": "Leichter  Regen"}}}, open(os.path.join(d, "current.json"), "w"))
    json.dump({"dailyforecast": [{"time": {"epoch": T0 + i * 86400}, "temperature": {"min": {"air": i}, "max": {"air": i + 5}}, "weatherCode": {"weather4lox": "cloudy_shower_2"}} for i in range(3)]}, open(os.path.join(d, "dailyforecast.json"), "w"))
    json.dump({"hourlyforecast": [{"time": {"epoch": T0 + i * 3600}, "temperature": {"air": 1.0}} for i in range(72)]}, open(os.path.join(d, "hourlyforecast.json"), "w"))
    v, h, m = weather.read(d, now)
    check((v["temperatur"], v["wind"], v["wetter_code"], v["wetter_text"], v["sonnenaufgang_min"]) == (3.2, 5.0, 5, "Leichter Regen", 472), "current weather: %s" % v)
    check(v["tag1_temp_max"] == 6 and v["tag0_code"] == 4 and m["2026-12-17"] == (1, 6) and len(h) >= 48, "forecast days by date")
    check("temperatur" not in weather.read(d, now + 86400)[0], "old weather is not shown as current")
    c = weather.code_of
    check((c("clear"), c("partlycloudy"), c("cloudy"), c("snow"), c("thunderstorm"), c("fog"), c("")) == (1, 2, 3, 6, 8, 9, 0), "weather codes")


def test_presence_and_water():
    f = anwesenheit.feiertage(2026)
    check({date(2026, 4, 6), date(2026, 5, 14), date(2026, 5, 25), date(2026, 6, 4), date(2026, 12, 8)} <= f and len(f) == 13, "Austrian holidays 2026: %s" % sorted(f))
    check(date(2027, 3, 29) in anwesenheit.feiertage(2027) and anwesenheit.frei("2026-12-08") and not anwesenheit.frei("2026-12-09"), "moving holidays, free days")
    noon = datetime(2026, 12, 9, 12).timestamp()
    gone = {"2026-12-0%d" % d: {"anwesend": [0] * 24} for d in (7, 8, 9)}
    check(anwesenheit.dauer({}, True, noon) == 3 and anwesenheit.dauer({}, False, noon) == 3, "short: the present state holds a few hours")
    check(anwesenheit.dauer(gone, False, noon) == 48, "days away -> two more days")
    work = {"2026-12-09": {"anwesend": [1] * 6 + [0] * 18}}
    check(anwesenheit.dauer(work, False, noon) == 3, "at work is no journey")
    # tank: 0.3 K/h idle, showers at 7 (3 K, on free days 6 K); 0.25 kWh per K, heating at 12
    temp, strom, day, t = {}, {}, date(2026, 11, 1), 55.0
    while day < date(2026, 12, 9):
        k, a, b = day.isoformat(), [], []
        for h in range(24):
            a.append(t)
            fall = 0.3 + ((6 if anwesenheit.frei(day) else 3) if h == 7 else 0)
            b.append(0.25 * (55 - t + fall) if h == 12 else 0.0)
            t += b[-1] / 0.25 - fall
        temp[k], strom[k], day = a, b, day + timedelta(days=1)
    p = anwesenheit.learn(temp, strom, 0.25, {}, date(2026, 12, 9))
    check(abs(p["leer"] - 0.3) < 0.01 and 2.5 < sum(p["zapfen"][False]) < 3.9 and 4.8 < sum(p["zapfen"][True]) < 6.5, "use learned per kind of day: %s" % {k: sum(v) for k, v in p["zapfen"].items()})
    usual, away, many = (anwesenheit.expected(p, date(2026, 12, 9), 0, s, h, r) for s, h, r in ((None, 0, 1), (False, 48, 1), (True, 48, 1.5)))
    check(all(abs(x - 0.3) < 0.01 for x in away) and sum(many) > sum(usual) > sum(away) and len(usual) == 48, "nobody at home: only the idle loss")
    check(anwesenheit.learn(temp, strom, None, {}, date(2026, 12, 9)) is None and anwesenheit.learn({}, {}, 0.25, {}, date(2026, 12, 9)) is None, "too little -> nothing")
    ph = {"2026-12-0%d" % d: {"zahl": [2] * 12 + [4] * 12} for d in (6, 7)}
    check(anwesenheit.persons(ph) == 3 and ph["2026-12-06"]["viele"] == [0] * 12 + [1] * 12 and anwesenheit.persons({}) is None, "more persons than usual")
    cfg = dict(warmwasser.DEFAULTS)
    hrs = _hours([30] * 20, load=0.5)
    slow, fast = ([dict(h, ww_k=x) for h in hrs] for x in (0.2, 1.0))
    check(all(abs(warmwasser.lasts(5, k, r) - x) < 0.01 for k, r, x in ((0.5, fast, 5), (0.2, slow, 25), (0.5, hrs, 10))), "how long the water lasts")
    check(sum(warmwasser.plan(slow, 48, 0.5, cfg)[0].values()) < sum(warmwasser.plan(fast, 48, 0.5, cfg)[0].values()), "less use -> less heating")
    check(warmwasser.per_degree(dict(cfg, ww_je_grad=0.15)) == 0.15 and warmwasser.per_degree(dict(cfg, ww_je_grad=9)) == warmwasser.per_degree(cfg), "measured warming, implausible value ignored")
    x = wwtemp.per_degree(temp, strom, date(2026, 12, 9))
    check(x is None or 0.2 < x < 0.3, "electricity per degree: %s" % x)


def test_day_kinds():
    hist = _history(DAY, 42)
    for k, d in hist.items():
        d["load"] = [x * (1.3 if anwesenheit.frei(k) else 1.0) for x in d["load"]]
    m = consumption.build_model(consumption.usable(hist, DAY.isoformat()))
    free, work = (next(d for d in (DAY + timedelta(days=i) for i in range(14)) if anwesenheit.frei(d) == f) for f in (True, False))
    a, b = (sum(consumption.base_hours(m, d.isoformat())) for d in (free, work))
    check(1.1 < a / b < 1.35, "free days need more: %.2f" % (a / b))
    ph = {(DAY - timedelta(days=i)).isoformat(): {"anwesend": [0] * 24} for i in range(4)}
    less = [0.1] * 48
    v, h, _ = consumption.compute(hist, ph, {}, {"presence": 0.0}, {}, AT, water=less)
    w, g, _ = consumption.compute(hist, ph, {}, {"presence": 0.0}, {}, AT)
    check(v["anwesend_gilt_h"] == 48 and abs(sum(g["base"]) - sum(h["base"]) - 4.8) < 0.5, "journey: less hot water in the forecast")


def test_review():
    days = [("2026-12-%02d" % d, [1.0] * 24, [0.0] * 24) for d in range(1, 11)]
    rows = consumption.review(days, {"2026-12-10": 30.0})
    check(rows[-1] == ("2026-12-10", 30.0, 24.0, True) and not rows[0][3] and abs(rows[0][1] - 24) < 0.1, "stored forecasts first, others worked out afterwards: %s" % rows)
    hit, dev = consumption.backtest(rows[-1:])
    check(hit == 75 and dev == 6 and consumption.backtest([]) == (None, None), "hit rate from the same rows")
    svg = charts.review_chart(rows)
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)
    check(svg.count('class="hit"') == len(rows) and "Do 10.12.\nPrognose 30,0 kWh\ngemessen 24,0 kWh\n6,0 kWh weniger als erwartet" in svg and "genau getroffen" in svg and "blass" in svg, "one entry per day: %s" % svg[-600:])
    check("blass" not in charts.review_chart(rows[-1:] * 2), "no hint about worked out days when all are stored")


def test_time_axis():
    hour = lambda ts: datetime.fromtimestamp(ts).hour  # noqa: E731
    t0 = datetime(2026, 12, 9, 12, 40).timestamp()
    for span, step in ((3, 1), (11.3, 2), (19, 3), (25, 4), (29, 6)):
        ax = fahrplan._axis(t0, t0 + span * 3600)
        check(ax and len(ax) <= 7 and all(hour(a) % step == 0 for a in ax) and all(b - a == step * 3600 for a, b in zip(ax, ax[1:])), "hours at the axis for %s h: %s" % (span, [hour(a) for a in ax]))
    lanes = [{"name": "B", "h": {}, "pegel": [], "info": "", "kurz": "70 %"}]
    for start in ((12, 40), (19, 10), (22, 50)):
        now = datetime(2026, 12, 9, *start).timestamp()
        hs, first = _hours([10] * 28, [1] * 28), int(now // 3600) * 3600
        for i, h in enumerate(hs):
            h["ts"] = first + i * 3600
        html = fahrplan.overview(hs, {"zeiten": []}, [], lanes, None, now)
        at = [float(x) for x in re.findall(r'<span(?: class="r")? style="left:([\d.]+)%">', html)]
        check("<b>%02d:%02d</b>" % start in html and html.count("<b>morgen</b>") >= 1 and len(at) >= 3 and at[0] >= 20 and all(b - a > (20 if b > 94 else 15) for a, b in zip(at, at[1:])), "labels keep their distance: %s %s" % (start, at))


def test_storage_room():
    cfg = dict(solarweb.DEFAULTS, ww_enabled=True, ww_liter=300, ww_min=45, ww_max=55, heiz_enabled=True, heiz_cop=4, estrich_m2=140)
    v = {"batterie_soc": 74, "soc_auto1_proz": 50, "auto1_akku_kwh": 60, "auto1_bedarf_kwh": 18.0, "auto1_ziel_proz": 80, "ww_temp": 50.0, "ww_kwh_je_grad": 0.2, "estrich_kwh": 4.0, "estrich_max_kwh": 12.0}
    names = {"batterie": "Akku", "auto1": "A", "auto2": "B", "ww": "Boiler"}
    items = speicher.rows(cfg, v, 10, names)
    check(any("Platz 1,7 kWh Wärme = 1,0 kWh Strom" in r["text"] for r in items) and any("Platz 8,0 kWh Wärme = 2,0 kWh Strom" in r["text"] for r in items), "room as heat and as electricity: %s" % [r["text"] for r in items])
    check(speicher.compute(items)["speicher_platz_kwh"] == 23.6, "the rows add up: 2.6 + 18 + 1 + 2")
    x, h = speicher.compute(items), speicher.html(items)
    check((x["speicher_platz_strom_kwh"], x["speicher_platz_waerme_kwh"]) == (20.6, 3.0) and "ergibt 9,7 kWh Wärme" in h and "Potential gesamt</span><b>23,6 kWh" in h, "electric and heat potential add up: %s" % x)
    check("Potential gesamt" not in speicher.html(items[:1]) and "Summe" not in speicher.html(items[:1]), "one kind only: no sum")
    check("Autos bis zum Ladeziel" in h and "Ladeziel" not in speicher.html(speicher.rows(cfg, {"batterie_soc": 74}, 10, names)), "charging target only with a car")


def test_setback_text():
    keep = absenkung.verdict
    model, curve = {"tau": 100.0, "pv": 0.0, "rest": 0.0, "ref": 22.0, "n": 99, "fehler": 0.2}, {"k": 1.2, "g": 18.0, "b": 0.0}
    try:
        for code in (1, -1):
            absenkung.verdict = lambda r, code=code: code
            v, _, _ = absenkung.compute(dict(solarweb.DEFAULTS), model, curve, [5.0] * 48, [0.0] * 48, {}, {}, 3.0, datetime(2026, 12, 9, 12).timestamp())
            check(v.get("absenkung_nacht") == code and ("ab etwa" in v["absenkung_text"] or "Ab wann" in v["absenkung_text"]) == (code != 1), "no contradiction in the text: %s" % v)
    finally:
        absenkung.verdict = keep


def test_setback_trial():
    model, curve = {"tau": 300.0, "pv": 0.0, "rest": 0.0, "ref": 22.0}, {"k": 24.0, "g": 18.0, "b": 0.0}
    start = 20000 * 24 + 22
    hrs = range(start - 3, start + 100)
    room, out = {h: 22.0 for h in hrs}, {h: 8.0 for h in hrs}
    even = {h: 10.0 for h in hrs}
    r = absenktest.evaluate(start, 0, room, out, even, {}, model, curve)
    check(r["ok"] and abs(r["proz"]) < 0.5, "needs exactly what the line says: %s" % r)
    pause = {h: 0.0 if (h - start) % 24 < 7 else 10 * 24 / 17 * 0.9 for h in hrs}
    r1 = absenktest.evaluate(start, 1, room, out, pause, {}, model, curve)
    check(r1["ok"] and r1["naechte"] == 4 and abs(r1["proz"] + 10) < 0.5, "setback that saves 10 %%: %s" % r1)
    check(not absenktest.evaluate(start, 1, room, out, even, {}, model, curve)["ok"], "no real pause -> does not count")
    check(absenktest.evaluate(start, 1, room, out, {h: 1 for h in range(start, start + 50)}, {}, model, curve) is None, "record not there yet")
    b = [dict(art=k, proz=x, ok=True) for k, x in ((1, -9), (1, -11), (1, -10), (1, -10), (0, 1), (0, -1), (0, 0), (0, 0))]
    res = absenktest.result(b)
    check(res["n"] == (4, 4) and res["proz"] == -10 and "gespart" in absenktest.verdict(res), "result: %s" % res)
    check("Kein sicherer" in absenktest.verdict({"proz": -3, "genau": 4}) and "mehr Strom" in absenktest.verdict({"proz": 9, "genau": 2}), "verdicts")
    cfg, book = dict(solarweb.DEFAULTS, absenktest_enabled=True, raum_min=21.0), {}
    at = lambda d, h: datetime(2026, 1, 10 + d, h, 2).timestamp()
    none = ({}, {}, {}, {})
    v = absenktest.step(cfg, book, model, curve, 22.5, [5.0] * 30, none, at(0, 12))
    check(v["absenktest_jetzt"] == 0 and v["absenktest_block"] == -1 and not book["bloecke"], "starts in the evening only")
    check(absenktest.step(cfg, {}, model, curve, 22.5, [16.0] * 30, none, at(0, 22))["absenktest_block"] == -1, "too mild")
    check(absenktest.step(cfg, {}, model, curve, 21.2, [5.0] * 30, none, at(0, 22))["absenktest_block"] == -1, "rooms too cool")
    v = absenktest.step(cfg, book, model, curve, 22.5, [5.0] * 30, none, at(0, 22))
    check((v["absenktest_jetzt"], v["absenktest_block"]) == (1, 1), "first block with setback: %s" % v)
    check(absenktest.step(cfg, book, model, curve, 22.5, [5.0] * 30, none, at(1, 4))["absenktest_jetzt"] == 1 and absenktest.step(cfg, book, model, curve, 22.5, [5.0] * 30, none, at(1, 9))["absenktest_jetzt"] == 0, "night only")
    check(absenktest.step(cfg, book, model, curve, 20.8, [5.0] * 30, none, at(1, 4))["absenktest_jetzt"] == 0, "minimum room temperature first")
    v = absenktest.step(cfg, book, model, curve, 22.5, [5.0] * 30, none, at(4, 22))
    check(v["absenktest_block"] == 0 and v["absenktest_jetzt"] == 0 and len(book["bloecke"]) == 2, "then a block without")
    check(absenktest.step(dict(cfg, absenktest_enabled=False), book, model, curve, 22.5, [], none, at(5, 1)) == {} and not book["bloecke"], "switched off: open blocks dropped")
    seq, book = [], {"bloecke": []}
    for i in range(12):
        v = absenktest.step(cfg, book, model, curve, 22.5, [5.0] * 30, none, datetime(2026, 1, 1, 22).timestamp() + i * 4 * 86400)
        if v["absenktest_block"] < 0:
            break
        book["bloecke"][-1].update(ok=True, proz=float(-5 if v["absenktest_block"] else 1) + i % 2)
        seq.append(v["absenktest_block"])
    check(seq == list(absenktest.FOLGE) and v["absenktest_fertig_proz"] == 100 and v["absenktest_text"].startswith("Fertig"), "four and four in changing order: %s %s" % (seq, v))


def test_warmwasser():
    cfg, store = dict(warmwasser.DEFAULTS, ww_patrone_kw=6), {}
    for i in range(5):
        for h in range(24):
            warmwasser.remember(store, 55 - (h % 12) * 0.8, T0 - (i + 1) * 86400 + h * 3600)
    r, n = warmwasser.rate(store)
    check(n == 5 and abs(r - 0.8) < 0.01, "use learned from the falling temperature: %s" % r)
    check(warmwasser.rate({}) == (warmwasser.RATE_DEFAULT, 0), "default while learning")
    hrs = _hours([30] * 4 + [10] * 2 + [30] * 12, load=0.5)
    run, ct = warmwasser.plan(hrs, 50, 0.8, cfg)
    check(run and set(run) <= {T0 + 4 * 3600, T0 + 5 * 3600} | {T0 + i * 3600 for i in range(14, 18)} and T0 + 4 * 3600 in run or T0 + 5 * 3600 in run, "heats in the cheap hours: %s" % sorted((k - T0) // 3600 for k in run))
    v, tips = warmwasser.compute(cfg, 50.0, 0.0, store, hrs, {}, T0)
    check((v["ww_heizen_jetzt"], v["ww_solltemp"], v["ww_fuellung_proz"]) == (0, 45.0, 50) and abs(v["ww_waerme_kwh"] - 1.7) < 0.01 and abs(v["ww_reicht_h"] - 6.25) < 0.1, "waits for the cheap hours: %s" % v)
    v, tips = warmwasser.compute(cfg, 44.0, None, store, hrs, {"last_stufe": 2}, T0)
    check(v["ww_heizen_jetzt"] == 1 and "Mindesttemperatur" in tips[0]["text"], "minimum temperature always wins")
    v, _ = warmwasser.compute(cfg, 50.0, None, store, _hours([5] + [40] * 12, load=0.5), {}, T0)
    check(v["ww_heizen_jetzt"] == 1 and v["ww_solltemp"] == 55, "cheap now -> heat up")
    v, _ = warmwasser.compute(cfg, 50.0, None, store, _hours([5] + [40] * 12, load=0.5), {"last_stufe": 2}, T0)
    check(v["ww_heizen_jetzt"] == 0, "power limit reached -> wait")
    v, _ = warmwasser.compute(cfg, 50.0, None, store, _hours([30] * 12, 5.0, feed=1.0), {}, T0)
    check(v["ww_patrone_freigabe"] == 1, "nearly worthless feed-in -> heating element")
    check(warmwasser.compute(cfg, 50.0, None, store, _hours([30] * 12, 5.0, feed=15.0), {}, T0)[0]["ww_patrone_freigabe"] == 0, "good feed-in price -> no heating element")
    sun = warmwasser.plan(_hours([30] * 14, [0] * 6 + [4] * 3 + [0] * 5, load=0.5, feed=5), 50, 0.8, cfg)[0]
    check({(k - T0) // 3600 for k in sun} & {6, 7, 8}, "own surplus used")
    check(warmwasser.compute(cfg, 50.0, None, store, [], {}, T0)[0]["ww_heizen_jetzt"] == 0 and warmwasser.compute(cfg, None, None, {}, hrs, {}, T0) == ({}, []), "no prices / no sensor")
    check(warmwasser.compute(cfg, 90.0, None, store, hrs, {}, T0)[0]["ww_heizen_jetzt"] == 0 and warmwasser.compute(cfg, 10.0, None, store, hrs, {}, T0)[0]["ww_heizen_jetzt"] == 1, "far outside the range")


def test_heizung():
    cfg = dict(heizung.DEFAULTS)
    even = {T0 + i * 3600: 5.0 for i in range(48)}

    def run(price, temp=even, now=T0, book=None, c=cfg, **values):
        return heizung.compute(c, temp, values.pop("t", None), None, {} if book is None else book, _hours(price), dict({"verbrauch_je_grad_kwh": 2.4}, **values), now)
    v, tips = run([10] * 2 + [40] * 12)
    check(v["heiz_modus"] == 2 and v["heiz_anhebung_k"] == 1 and "vorheizen" in tips[0]["titel"], "cheap now -> preheat: %s" % v)
    check(abs(v["heiz_bedarf_24h_kwh"] - 2.4 * 10) < 0.1 and v["aussen_min_24h"] == 5, "need for 24 h")
    v, tips = run([30] * 15)
    check(v["heiz_modus"] == 1 and "heiz_zeit" not in v and not tips, "flat price and temperature -> normal")
    v, _ = run([30] * 15, {T0 + i * 3600: 10.0 if i < 5 else -10.0 for i in range(48)})
    check(v["heiz_modus"] == 1 and v["heiz_zeit"].endswith("05:00"), "cold front -> preheat in the last mild hours: %s" % v.get("heiz_zeit"))
    check("heiz_zeit" not in run([30] * 15, {T0 + i * 3600: 10.0 if i < 5 else -10.0 for i in range(48)}, c=dict(cfg, heiz_luft=False))[0], "ground heat pump: mild air is no advantage")
    check(run([10] * 2 + [40] * 12, last_stufe=2)[0]["heiz_modus"] == 1, "power limit reached -> no preheating")
    v, _ = run([10] * 3 + [40] * 12, {t: 20.0 for t in even})
    check((v["heiz_noetig"], v["heiz_modus"], v["heiz_bedarf_24h_kwh"]) == (0, 1, 0), "warm -> no heating")
    book, seen = {}, []
    for i in range(0, 9 * 4):                             # quarter-hourly runs: preheat while cheap, then live on the stored heat
        t = T0 + i * 900
        left = [h for h in _hours([10] * 3 + [40] * 20) if h["ts"] + 3600 > t]
        left[0]["part"] = (left[0]["ts"] + 3600 - t) / 3600.0
        seen.append(heizung.compute(cfg, even, None, None, book, left, {}, t)[0]["heiz_modus"])
    check(2 in seen[:12] and 2 not in seen[12:] and 0 in seen[12:] and 0 not in seen[:8] and seen[-1] == 1 and 0 <= book["stand"] <= 4, "preheat, lower, normal again: %s" % seen)
    need, plan = heizung.plan(_hours([10] * 3 + [40] * 12), even, 2.4, 0.0, cfg)
    check(abs(sum(need) - sum(plan)) < 1e-6 and all(sum(plan[:i]) >= sum(need[:i]) - 1e-6 for i in range(16)), "heat is only moved forward, never missing")
    check(max(sum(plan[:i]) - sum(need[:i]) for i in range(16)) <= 4 * need[0] + 1e-6, "house stores a few hours only")
    t = heizung.temperatures(even, 2.0, T0 + 60)
    check(t[T0] == 2 and t[T0 + 3 * 3600] == 3.5 and t[T0 + 8 * 3600] == 5, "forecast corrected with the current temperature")
    check(heizung.compute(cfg, {}, 5, None, {}, [], {}, T0) == ({}, []), "no forecast -> nothing")


def test_steuerung():
    cfg = dict(advisor.DEFAULTS, **warmwasser.DEFAULTS)
    n = steuerung.compute(cfg, {"daten_ok": 0, "ww_heizen_jetzt": 1}, 11, {"modus": 2, "ziel_soc": 90, "netz_kw": 5}, None, None, T0)
    check((n["em_offset_kw"], n["em_min_soc_proz"], n["lm_max_kw"]) == (0.0, 20, 11), "stale data -> neutral values")
    v = steuerung.compute(cfg, {"daten_ok": 1, "leistung_frei_kw": 3, "bezug_w": 500, "last_stufe": 0}, 11, {"modus": 2, "ziel_soc": 90, "speicher_kw": 3, "netz_kw": 9}, None, None, T0)
    check((v["em_offset_kw"], v["em_min_soc_proz"], v["em_max_speicher_kw"]) == (3.5, 90, 3), "allowed import stays within the limit: %s" % v)
    check(steuerung.compute(cfg, {"daten_ok": 1, "last_stufe": 2, "ww_heizen_jetzt": 1}, 11, {"netz_kw": 9}, None, None, T0)["em_offset_kw"] == 0, "limit exceeded -> no import")
    v = steuerung.compute(cfg, {"daten_ok": 1, "ww_heizen_jetzt": 1}, None, {"modus": 0}, None, None, T0)
    check(v["em_offset_kw"] == 0.6 and "Warmwasser" in v["em_grund"] and "lm_max_kw" not in v, "hot water may use grid power")
    v = steuerung.compute(dict(cfg, limit_expensive_kw=5), {"daten_ok": 1, "boerse_guenstig": 0}, 11, {"cap": 11}, None, None, T0)
    check(v["lm_max_kw"] == 5 and v["lm_grund"] == "teure Stunde", "lower limit in expensive hours")
    check(steuerung.compute(cfg, {"daten_ok": 1}, 11, {"cap": 7.2}, None, None, T0)["lm_max_kw"] == 7.2, "power price -> lower limit")
    v = steuerung.compute(cfg, {}, None, {}, {"base": [1.0] * 48}, [0.0] * 12 + [4.0] * 2 + [0.0] * 34, AT)
    check(v["ueberschuss_rest_kwh"] == 6.0 and v["ueberschuss_morgen_kwh"] == 0, "expected surplus")


def test_quellen():
    q = quellen.clean({"grid": {"typ": "http", "adresse": "http://10.0.0.9/status", "feld": "emeters.0.power", "faktor": "0,001"}, "pv": {"typ": "mqtt", "adresse": "haus/pv"},
                       "load": {"typ": "loxone"}, "soc2": {"typ": "loxone"}, "home2": {"typ": "stellantis"}, "foo": {"typ": "http"}})
    check(set(q) == {"grid", "pv", "soc2"} and q["grid"]["faktor"] == 0.001, "only changes from the standard are kept: %s" % q)
    for bad in ({"grid": {"typ": "http", "adresse": "file:///etc/passwd"}}, {"grid": {"typ": "http", "adresse": "http://u:p@h/x"}}, {"pv": {"typ": "mqtt", "adresse": "a/#"}}, {"pv": {"typ": "stellantis"}}, {"pv": {"typ": "mqtt", "adresse": "a", "faktor": "x"}}):
        try:
            quellen.clean(bad)
            check(False, "should reject %s" % bad)
        except ValueError:
            check(True, "rejects %s" % bad)
    x = quellen.extract
    check(x("23,4") == 23.4 and x('{"a":[{"b":"7"}]}', "a.0.b") == 7 and x("ON") == 1 and x('{"on":true}', "on") == 1, "values out of payloads")
    for t, f in (("{}", ""), ("abc", ""), ('{"a":1}', "b"), ("nan", "")):
        try:
            x(t, f)
            check(False, "extract should fail: %s" % t)
        except ValueError:
            check(True, "extract error")

    def http(url):
        return '{"emeters":[{"power":-1500}]}'
    v, e = quellen.read({"quellen": q}, lambda: {}, http, lambda topics, d: {})
    check(v == {"grid": -1.5} and "retained" in e["pv"], "http read, silent topic reported: %s %s" % (v, e))
    v, e = quellen.read({"quellen": {"grid": {"typ": "http", "adresse": "http://h", "feld": "emeters.0.power", "faktor": 1}}}, lambda: {}, http)
    check(not v and "Faktor" in e["grid"], "watts without factor are noticed")
    check(quellen.typ({}, "soc2") == "stellantis" and quellen.typ({}, "grid") == "loxone" and quellen.read({}, lambda: {}) == ({}, {}), "standard sources")
    php = open(os.path.join(ROOT, "webfrontend", "html", "api.php"), encoding="utf-8").read()
    allowed = set(re.findall(r"'(\w+)'", re.search(r"in_array\(\$metric, array\((.*?)\), true\)\) sw_deny", php).group(1)))
    check(allowed == set([k for k in quellen.NAMES if k not in quellen.NUR_BAUSTEIN]), "api.php accepts exactly the known values")
    stored = set(re.findall(r"'(\w+)'", re.search(r"if \(in_array\(\$metric, array\((.*?)\), true\)\) \{", php).group(1)))
    check(stored == set(meter.METRICS), "api.php keeps exactly the power values")


def _uid(i):
    return "%08x-0001-0002-ffffff5c1ece11f5" % i


def test_loxone():
    ms = loxone.miniservers({"Miniserver": {"1": {"Name": "Haus", "Ipaddress": "10.0.0.3", "Port": "80", "Admin_raw": "u", "Pass_raw": "p"}, "2": {"Name": ""},
                                            "3": {"Ipaddress": "x", "Porthttps": "443", "Preferhttps": "1", "Admin": "a%40b", "Pass": "q"}}})
    check(set(ms) == {"1", "3"} and ms["1"]["base"] == "http://10.0.0.3:80" and ms["3"]["base"] == "https://x:443" and ms["3"]["auth"] == "Basic YUBiOnE=", "Miniserver settings of LoxBerry")
    raw = '<?xml version="1.0"?><LL control="dev/sps/io/x/all" value="0.981" Code="200"><output name="Gpwr" nr="1"  value="0.981"/><output name="Q↓" nr="2"  value="0"/><output name="API" nr="3"  value=""/><SpecialState uuid="u" value="5"/></LL>'
    check(loxone.parse_all(raw) == [("", 0.981), ("Gpwr", 0.981), ("Q↓", 0.0)], "outputs with names")
    check(loxone.parse_all('<LL control="c" value="49.1°" Code="200"></LL>') == [("", 49.1)] and loxone.parse_all('<LL value="Fehler" Code="200"></LL>') == [], "unit cut off, text skipped")
    for bad in ('<LL control="c" value="0" Code="404"/>', "<html>"):
        try:
            loxone.parse_all(bad)
            check(False, "bad answer")
        except loxone.LoxoneError:
            check(True, "bad answer")
    rows = [("EFM", "Fluss", {"actualFormat": "%.3fkW"}), ("Meter", "Akku", {"type": "storage"}), ("Meter", "Heizung", {"type": "unidirectional"}), ("Meter", "Warmwasser", {"type": "unidirectional"}),
            ("InfoOnlyAnalog", "Warmwasserspeicher", {"format": "%.1f°"}), ("ValueSelector", "max. Bezugsleistung", {"format": "%.0fkW"}), ("WallboxManager", "WB", {}), ("CentralPresence", "Präsenz", {}),
            ("InfoOnlyAnalog", "Ziel-Ladezustand Enyaq", {"format": "%.1f%%"}), ("InfoOnlyAnalog", "Batterie-Ladezustand Enyaq", {"format": "%.0f%%"}), ("TextState", "Anwesenheit Enyaq", None), ("Pushbutton", "Taster", {})]
    struct = json.dumps({"rooms": {"r": {"name": "Technik"}}, "controls": {_uid(i): {"name": n, "type": t, "room": "r", "details": d} for i, (t, n, d) in enumerate(rows)}})
    ctl = loxone.parse_structure(struct, 1)
    check(len(ctl) == 11 and ctl[0]["r"] == "Technik" and not [c for c in ctl if c["n"] == "Taster"], "structure read, blocks without a value left out")
    s = {k: (int(x["u"][:8], 16), x["aus"]) for k, x in loxone.suggest(ctl, {"car1_name": "Enyaq", "car2_name": "Auto 2"}).items()}
    check(s == {"grid": (0, "Gpwr"), "pv": (0, "Ppwr"), "load": (0, "Cpwr"), "soc": (1, "Slvl"), "wp1": (2, "Pf"), "wwpower": (3, "Pf"), "ww": (4, ""), "limit": (5, ""), "autos": (6, "Cp"),
                "presence": (7, "P"), "soc1": (9, ""), "ziel1": (8, ""), "home1": (10, "")}, "proposals: %s" % s)
    try:
        loxone.parse_structure("<html>", 1)
        check(False, "bad structure")
    except loxone.LoxoneError:
        check(True, "bad structure")
    part = lambda i, aus="": {"ms": "1", "uuid": _uid(i), "aus": aus}  # noqa: E731
    q = quellen.clean({"grid": {"typ": "baustein", "teile": [part(0, "Gpwr")]}, "pv": {"typ": "baustein", "teile": [part(0, "Ppwr")]}, "persons": {"typ": "baustein", "teile": [part(1), part(2), {}]},
                       "wp1": {"typ": "baustein", "teile": [part(3)], "faktor": "0,001"}, "home1": {"typ": "baustein", "teile": [part(4)]}, "limit": {"typ": "baustein", "teile": [part(5)]}})
    check(len(q["persons"]["teile"]) == 2 and q["wp1"]["faktor"] == 0.001, "several blocks and a factor")
    for bad in ({"grid": {"typ": "baustein", "teile": []}}, {"grid": {"typ": "baustein", "teile": [part(1), part(2)]}}, {"pv": {"typ": "baustein", "teile": [{"ms": "1", "uuid": "../x"}]}}):
        try:
            quellen.clean(bad)
            check(False, "should reject %s" % bad)
        except ValueError:
            check(True, "block rejected")
    asked, answers = [], {0: [("", 1.5), ("Gpwr", 1.5), ("Ppwr", 3.0)], 1: [("", 1.0)], 2: [("", 1.0)], 3: [("", 2100.0)], 4: [("", 2.0)], 5: []}

    def getter(m, uid):
        asked.append(uid)
        return answers[int(uid[:8], 16)]
    v, e, denied = quellen.read_blocks({"quellen": q}, ms, getter)
    check(v == {"grid": 1.5, "pv": 3.0, "persons": 2.0, "wp1": 2.1, "home1": 1.0} and "Hauptwert" in e["limit"] and not denied, "values: %s %s" % (v, e))
    check(len(asked) == 6, "each block is asked once")

    def refuse(m, uid):
        asked.append(uid)
        raise loxone.Denied("nein")
    del asked[:]
    v, e, denied = quellen.read_blocks({"quellen": q}, ms, refuse)
    check(not v and denied and len(asked) == 1 and len(e) == 6, "refused login: only one attempt")


def test_suche():
    net = {
        "10.0.0.4": {"/solar_api/GetAPIVersion.cgi": {"APIVersion": 1}, "/solar_api/v1/GetPowerFlowRealtimeData.fcgi": {"Body": {"Data": {"Site": {"P_PV": None, "P_Grid": 1200.0, "P_Load": -1300.0}, "Inverters": {"1": {"SOC": 20}}}}}},
        "10.0.0.7": {"/shelly": {"id": "pro3em", "gen": 2, "app": "Pro3EM"}, "/rpc/Shelly.GetStatus": {"em:0": {"total_act_power": -850.5}, "temperature:100": {"tC": 48.2}, "sys": {}, "wifi": 1}},
        "10.0.0.8": {"/shelly": {"type": "SHEM", "auth": False}, "/status": {"emeters": [{"power": 100}, {"power": 200}], "ext_temperature": {"0": {"tC": 50.5}}}},
        "10.0.0.9": {"/shelly": {"id": "x", "gen": 3, "auth_en": True}},
        "10.0.0.10": {"/api/status?filter=sse,fna,typ,nrg": {"sse": "1", "fna": "Garage", "nrg": [0] * 11 + [11000]}},
        "10.0.0.11": {"/cm?cmnd=Status%2010": {"StatusSNS": {"Time": "x", "SML": {"Power_curr": 420}, "ENERGY": {"Power": [1, 2]}}}},
        "10.0.0.12": {"/api/livedata/status": {"inverters": [], "total": {"Power": {"v": 600}}}},
        "10.0.0.13": {"/data.jsn": {"device": "AC ELWA 2", "power_elwa2": 3000, "temp1": 551}},
        "10.0.0.14": {"/json": {"heatpump": [{"Name": "DHW_Temp", "Value": "47"}, {"Name": "Heat_Power_Consumption", "Value": "800"}]}},
        "10.0.0.15": {"/shelly": [1, 2], "/json": "x"}, "10.0.0.3": {}, "10.0.0.60": {},
    }
    asked = []

    def ask(url):
        ip, path = re.match(r"http://([0-9.]+)(/.*)$", url).groups()
        asked.append(ip)
        return net[ip].get(path)
    found = {d["ip"]: d for d in suche.scan("", ["10.0.0.3"], "10.0.0.60", ask, lambda ip, port: ip in net if port == 80 else ip == "10.0.0.20")}
    check(sorted(found) == sorted(["10.0.0.%d" % i for i in (4, 7, 8, 9, 10, 11, 12, 13, 14, 20)]), "devices found: %s" % sorted(found))
    check("10.0.0.3" not in asked and "10.0.0.60" not in asked, "Miniserver and LoxBerry are not asked")
    v = {ip: [(w["v"], w["e"]) for w in d["werte"]] for ip, d in found.items()}
    check(v["10.0.0.4"] == [(0.0, "kW"), (1.2, "kW"), (1.3, "kW"), (20.0, "%")] and v["10.0.0.7"] == [(round(-0.8505, 3), "kW"), (48.2, "°C")], "Fronius and Shelly Pro 3EM: %s" % v)
    check(v["10.0.0.8"] == [(0.1, "kW"), (0.2, "kW"), (50.5, "°C")] and v["10.0.0.10"] == [(11.0, "kW")] and v["10.0.0.11"] == [(0.42, "kW")], "Shelly Gen1, go-e, Tasmota")
    check(v["10.0.0.12"] == [(0.6, "kW")] and v["10.0.0.13"] == [(3.0, "kW"), (55.1, "°C")] and v["10.0.0.14"] == [(47.0, "°C"), (0.8, "kW")], "OpenDTU, my-PV, HeishaMon")
    check(not v["10.0.0.9"] and "Passwort" in found["10.0.0.9"]["hinweis"] and "Modbus" in found["10.0.0.20"]["art"], "locked and Modbus devices are named")
    # every value found can be saved and read again as a source and gives the same number
    for d in found.values():
        for w in d["werte"]:
            k = w["passt"][0]
            cfg = {"quellen": quellen.clean({k: {"typ": "http", "adresse": w["adresse"], "feld": w["feld"], "faktor": str(w["faktor"])}})}
            got, err = quellen.read(cfg, None, http=lambda url: json.dumps(ask(url.replace("filter=nrg", "filter=sse,fna,typ,nrg"))))
            check(not err and abs(got[k] - w["v"]) < 0.002, "%s %s usable as a source: %s %s" % (d["art"], w["n"], got, err))
    for bad in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "x", "10.0.0.3"):
        try:
            suche.scan(bad, ["10.0.0.3"], None, ask, lambda *_: True)
            check(False, "should refuse %s" % bad)
        except ValueError:
            check(True, "address refused")

    def locked(url):
        asked.append(url)
        raise suche.Stop()
    del asked[:]
    check(suche.probe("10.0.0.30", locked, lambda *_: True) is None and len(asked) == 1, "a device asking for a login is left alone")


def test_flow():
    svg = charts.flow_chart({"netz_w": -2000, "pv_w": 5000, "verbrauch_w": 3000, "batterie_soc": 60, "batterie_w": 0, "ww_leistung_kw": 1.0}, {"wp1_name": "<b>"})
    check("Einspeisung" in svg and "übriges Haus" in svg and "2,00 kW" in svg and "Speicher 60 %" in svg and svg.count("<circle class=\"c") == 5, "energy flow")
    check(svg.count('class="c prod"') == 2 and svg.count('class="c idle"') == 1 and charts.flow_chart({}, {}) == "", "green, grey and nothing")
    check("<b>" not in charts.flow_chart({"netz_w": 1, "wp1_kw": 1}, {"wp1_name": "<b>"}), "names are escaped")
    css = open(os.path.join(ROOT, "webfrontend", "htmlauth", "ui.css"), encoding="utf-8").read()
    check(charts.CSS in css and charts.FLOW_CSS in css, "same chart styles in the plugin and on the app page")


def test_loxone_sampling():
    _reset()
    solarweb.write_json(solarweb.GENERAL_JSON, {"Miniserver": {"1": {"Name": "Haus", "Ipaddress": "10.0.0.3", "Port": "80", "Admin_raw": "u", "Pass_raw": "geheim"}}})
    part = lambda aus: [{"ms": "1", "uuid": _uid(0), "aus": aus, "name": "Fluss"}]  # noqa: E731
    solarweb.save(json.dumps({"quellen": {k: {"typ": "baustein", "teile": part(a)} for k, a in (("grid", "Gpwr"), ("load", "Cpwr"), ("pv", "Ppwr"))}}))
    keep, asked, deny = quellen.read_blocks.__defaults__, [], []

    def getter(m, uid):
        asked.append(uid)
        if deny:
            raise loxone.Denied("nein")
        return [("Gpwr", 2.0), ("Cpwr", 3.0), ("Ppwr", 1.0)]
    quellen.read_blocks.__defaults__ = (getter, None)
    try:
        now = int(AT)
        with open(solarweb.SAMPLES, "w") as f:           # an old virtual output still sends: must not count twice
            f.write("%d grid 50\n" % (now - 600))
        with _offline():
            for i in range(15):
                solarweb.sample(solarweb.load_config(), now - 900 + i * 60)
            solarweb.sample(solarweb.load_config(), now - 900 + 14 * 60 + 10)
            check(len(asked) == 15, "at most one request per minute")
            solarweb.update(send=lambda m: "", now=now)
            v = solarweb.state()["values"]
            check(v["netz_w"] == 2000 and v["verbrauch_w"] == 3000 and v["daten_ok"] == 1 and abs(v["bezug_heute_kwh"] - 0.5) < 0.05, "energy from the blocks: %s" % v["bezug_heute_kwh"])
            deny.append(1)
            del asked[:]
            for i in range(1, 20):
                solarweb.sample(solarweb.load_config(), now + i * 60)
            check(len(asked) == 3, "refused login: again after 2 minutes, then every 15 minutes (%d)" % len(asked))
            solarweb.update(send=lambda m: "", now=now + 19 * 60)
            st = solarweb.state()
            check("grid" in st["consumption"]["quellenfehler"] and "geheim" not in json.dumps(st), "error shown, no password in the state")
    finally:
        quellen.read_blocks.__defaults__ = keep
    real = loxone.get
    try:
        loxone.get = lambda m, path, timeout=8: json.dumps({"controls": {_uid(0): {"name": "Fluss", "type": "EFM"}}})
        r = solarweb.structure()
        check(r["vorschlag"]["grid"]["aus"] == "Gpwr" and "geheim" not in json.dumps(r) and "geheim" not in open(solarweb.STRUCTURE).read(), "structure for the settings page")
        loxone.get = None
        check(solarweb.structure()["controls"] == r["controls"], "kept on disk")
    finally:
        loxone.get = real
        os.remove(solarweb.GENERAL_JSON)


def _reset():
    for d in (solarweb.DATADIR, solarweb.LOGDIR):
        for f in os.listdir(d):
            if f not in ("solarweb.log", "lock"):
                os.remove(os.path.join(d, f))
    if os.path.exists(solarweb.CONFIG):
        os.remove(solarweb.CONFIG)
    solarweb.write_json(solarweb.TARIFE_BUNDLED, json.load(open(os.path.join(ROOT, "config", "netztarife.json"), encoding="utf-8")))


class _offline:
    """no network: prices, tariffs, temperatures and updates come from here"""
    def __enter__(self):
        self.keep = prices.fetch, prices.fetch_tarife, temperature.fetch
        self.calls, self.temp = [], []

        def fake(start=None, end=None):
            self.calls.append(start)
            return [{"start": t, "end": t + 3600, "ct": 5.0 if time.localtime(t).tm_hour < 6 else 25.0} for t in range(start, T0 + 48 * 3600, 3600)]

        def temps(station, a, b, timeout=20):
            self.temp.append((station, a, b))
            return {(a + timedelta(days=i)).isoformat(): float(i % 8) for i in range((b - a).days + 1)}
        prices.fetch, prices.fetch_tarife, temperature.fetch = fake, lambda url: _tarife(), temps
        return self

    def __exit__(self, *_):
        prices.fetch, prices.fetch_tarife, temperature.fetch = self.keep


def test_save_state_template():
    _reset()
    cfg = solarweb.save(json.dumps({"topic": "solarweb", "mqtt_enabled": True, "limit_kw": "11,5", "ww_liter": 400, "wp1_name": " Luft ", "quellen": {"pv": {"typ": "aus"}}}))
    check(cfg["key"] and cfg["limit_kw"] == 11.5 and cfg["wp1_name"] == "Luft", "settings saved")
    raw = json.load(open(solarweb.CONFIG, encoding="utf-8"))
    check(raw["schema"] == 3 and raw["quellen"] == {"pv": {"typ": "aus"}} and not [k for k in raw if k.startswith("_") or k in ("user", "password", "pv_id")], "config file is clean")
    check(solarweb.save("{}")["key"] == cfg["key"], "key kept")
    for bad in ({"topic": "a b"}, {"battery_kw": "x"}, {"battery_min_soc": 99}, {"car_ready": "25:00"}, {"ww_min": 60, "ww_max": 55}, {"betriebsmodus": "x"}, {"anbieter": "gibtsnicht"}, {"rechnung_monat_start": 13}, {"autarkie_min_soc": 101}, {"car1_min_soc": 101}, {"car2_ready": "7 Uhr"}, {"car_ready_we": "9 Uhr"}, {"car1_ready_we": "25:00"}, {"limit_kw": -1}, {"grid_area": "gibtsnicht"}, {"quellen": {"pv": {"typ": "x"}}}):
        try:
            solarweb.save(json.dumps(bad))
            check(False, "save should reject %s" % bad)
        except ValueError:
            check(True, "save rejects %s" % bad)
    xml = solarweb.template("http", "http://192.168.0.9/plugins/strommanager/api.php")["xml"]
    check("em_offset_kw=\\v" in xml and "lm_max_kw=\\v" in xml and "Luft Leistung" in xml and "em_grund" not in xml, "http template")
    check("MQTT:\\isolarweb/pv_w=\\i\\v" in solarweb.template("mqtt")["xml"], "mqtt template")
    try:
        solarweb.template("nope")
        check(False, "unknown template kind")
    except ValueError:
        check(True, "unknown template rejected")
    keys = [m["key"] for m in solarweb.state()["meta"]]
    check(len(keys) == len(set(keys)) and keys[-1] == "alter_min", "no duplicate keys")
    sent = []
    solarweb.publish(solarweb.load_config(), {"pv_w": 5}, 1000, lambda m: sent.append(m) or "")
    solarweb.publish(solarweb.load_config(), {"pv_w": 5}, 1060, lambda m: sent.append(m) or "")
    check(sent == [[("solarweb/pv_w", "5")]], "unchanged values are not sent again")


def test_migration():
    _reset()
    old = {"user": "me@x", "password": "secret", "pv_id": "x", "interval": 30, "schema": 2, "key": "K", "topic": "solarweb", "grid_area": "wien"}
    solarweb.write_json(solarweb.CONFIG, old)
    solarweb.write_json(solarweb.LAST, {"fetched": T0 - 3600, "login": 1, "data": {"production": {"Productions": {"Today": "5,00", "TodayUnit": "kWh", "Month": "0,17", "MonthUnit": "MWh", "Year": "8.505,00", "YearUnit": "kWh"}}}, "prices": {"rows": []}})
    solarweb.write_json(solarweb.HISTORY, {"days": _history(DAY, 20)})
    solarweb.write_file(solarweb.SESSION_OLD, "cookie")
    solarweb.migrate(T0)
    raw = open(solarweb.CONFIG, encoding="utf-8").read()
    check("secret" not in raw and "me@x" not in raw and '"key": "K"' in raw and '"grid_area": "wien"' in raw, "login wiped, settings kept")
    check(not os.path.exists(solarweb.SESSION_OLD) and "data" not in solarweb.read_json(solarweb.LAST), "session and old answers deleted")
    t = solarweb.read_json(solarweb.TOTALS)
    check(t["basis"] == {"d": "2026-12-15", "monat": 165.0, "jahr": 8500.0} and len(t["tage"]) == 20, "yearly production goes on: %s" % t["basis"])
    check(solarweb.load_config()["battery_kwh"] == 19.0, "battery size kept")
    check(meter.stats(t["tage"], t["basis"], DAY)["produktion_jahr"] == 8504.0, "statistics continue")
    solarweb.migrate(T0 + 9)
    check(solarweb.read_json(solarweb.TOTALS) == t, "only once")


def test_everything_together():
    _reset()
    now = int(AT)
    solarweb.save(json.dumps({"price_enabled": True, "bezug_mwst_pct": 20, "grid_enabled": True, "grid_area": "oberoesterreich", "power_tariff": True, "power_price_eur": 4.45, "car1_name": "Enyaq", "mqtt_enabled": True}))
    hist = _history(DAY, 60, charge_every=3)
    hist[DAY.isoformat()] = {"load": [0.5] * 11 + [0.0] * 13, "pv": [0.0] * 24, "n": 132}
    solarweb.write_json(solarweb.HISTORY, {"days": hist})
    sol = solarweb.SOLCAST_DIR
    os.makedirs(sol, exist_ok=True)
    sun = [0] * 10 + [2, 4, 4, 2] + [0] * 10
    json.dump({"day": DAY.isoformat(), "hourly_td_kw": sun, "hourly_tm_kw": sun}, open(os.path.join(sol, "state.json"), "w"))

    def push(ts, **kw):
        cur = solarweb.read_json(solarweb.CONS_LIVE, {})
        with open(solarweb.SAMPLES, "a") as f:
            for k, x in kw.items():
                cur[k] = {"v": x, "ts": ts}
                if k in meter.METRICS:
                    f.write("%d %s %s\n" % (ts, k, x))
        json.dump(cur, open(solarweb.CONS_LIVE, "w"))
    with _offline() as net:
        for i in range(0, 3600, 300):
            push(now - 3600 + i, grid=2.0, pv=1.0, load=2.5, soc=60, wp1=0.8, autos=0.0, ww=50.0, wwpower=0.0, soc1=50, home1=1, presence=1, persons=3, limit=11)
            check(solarweb.update(send=lambda m: "", now=now - 3600 + i + 60)["ok"], "update %d" % i)
        solarweb.update(send=lambda m: "", now=now)
        check(sum(1 for c in net.calls if c < now - 390 * 86400) == 1 and len(net.calls) == 14, "price history and the last 13 months loaded once: %d" % len(net.calls))
        check(len(net.temp) == 2 and {x[0] for x in net.temp} == {56} and (net.temp[1][2] - net.temp[1][1]).days > 1000, "temperatures and the usual ones of three years loaded once, station of the grid area")
        st = solarweb.state()
        v = st["values"]
        check(v["daten_ok"] == 1 and v["pv_w"] == 1000 and v["batterie_w"] == 500 and v["batterie_soc"] == 60, "live values")
        check(abs(v["bezug_heute_kwh"] - 2) < 0.1 and v["spitze_heute_kw"] == 2.0 and abs(v["wp1_heute_kwh"] - 0.8) < 0.05, "energy from power: %s" % v["bezug_heute_kwh"])
        check(v["leistung_grenze_kw"] == 11 and v["last_stufe"] == 0 and v["leistungspreis_eur_kw"] == 4.45, "power limit and price")
        check(v["verbrauch_je_grad_kwh"] >= 0 and "ww_heizen_jetzt" in v and "speicher_modus" in v and "em_offset_kw" in v and v["lm_max_kw"] <= 11, "all advice present")
        check(set(st["charts"]) >= {"preis", "preis_tage", "energie", "spitzen"} and len(st["advice"]) >= 3, "charts and advice: %s" % [t["titel"] for t in st["advice"]])
        known = {m["key"] for m in st["meta"]}
        check(not [k for k in v if k not in known], "every value has a label: %s" % [k for k in v if k not in known])
        check("secret" not in json.dumps(st), "nothing secret in the state")
        html = open(solarweb.PAGE, encoding="utf-8").read()
        clock = time.time
        time.time = lambda: AT                       # the test data lies at a fixed time
        try:
            st = solarweb.state()
        finally:
            time.time = clock
        check(st["preise"] and st["preise"][0]["ct"] > 0 and isinstance(st["consumption"]["ladeplan"], list) and "class=\"fl\"" in st["charts"]["fluss"], "data for the rules page")
        check("Energiefluss" in html, "energy flow on the app page")
        check("Was jetzt tun?" in html and "Lastmanager" in html and "Warmwasserspeicher" in html and "Gesamtstatistik" in html and "None" not in html, "app page")
        check(html.count("<section") == html.count("</section>") and html.count("<div") == html.count("</div>"), "app page well-formed")
        # RAM disk empty after a reboot: the day goes on from the copy on the disk
        for f in os.listdir(solarweb.LOGDIR):
            if f != "solarweb.log":
                os.remove(os.path.join(solarweb.LOGDIR, f))
        solarweb.update(send=lambda m: "", now=now + 300)
        w = solarweb.state()["values"]
        check(w["bezug_heute_kwh"] >= 0.9 and w["soc_auto1_proz"] == 50 and w["anwesend"] == 1, "values survive a reboot: %s" % w["bezug_heute_kwh"])
        check(w["daten_ok"] == 0 and "speicher_modus" not in w and w["em_offset_kw"] == 0, "no measured values -> neutral")
        push(now + 40000, grid=1.0, load=1.0)
        solarweb.update(send=lambda m: "", now=now + 40060)
        w = solarweb.state()["values"]
        check(w["batterie_soc"] == 60 and w["ww_temp"] == 50 and "speicher_modus" in w, "unchanged battery level stays valid while other values arrive")
        # next day: yesterday is finished
        push(now + 86400, grid=1.0, load=1.0, pv=0.0)
        solarweb.update(send=lambda m: "", now=now + 86460)
        h = solarweb.read_json(solarweb.HISTORY)["days"][DAY.isoformat()]
        t = solarweb.read_json(solarweb.TOTALS)["tage"][DAY.isoformat()]
        check(h["final"] and t["spitze"][0] == 2.0 and t["kosten"] > 0, "finished day in history and totals: %s" % t)
        check(solarweb.state()["values"]["bezug_monat_kwh"] >= t["bezug"], "month goes on")
        # other source: Loxone values of this key are ignored from now on
        solarweb.save(json.dumps({"quellen": {"grid": {"typ": "http", "adresse": "http://h/x"}}}))
        keep = quellen.http_get
        quellen.read.__defaults__ = (lambda url: "3", quellen.mqtt_get)
        push(now + 86700, grid=9.0, load=3.0)
        solarweb.update(send=lambda m: "", now=now + 86760)
        quellen.read.__defaults__ = (keep, quellen.mqtt_get)
        check(solarweb.state()["values"]["netz_w"] == 3000, "http source replaces Loxone")
        solarweb.save(json.dumps({"consumption_enabled": False, "advisor_enabled": False, "ww_enabled": False, "price_enabled": False, "quellen": {}}))
        solarweb.update(send=lambda m: "", now=now + 87000)
        v = solarweb.state()["values"]
        check("verbrauch_prognose_heute_kwh" not in v and "ww_temp" not in v and "em_offset_kw" not in v, "switched off stays off")
    _reset()
    with _offline():
        check(solarweb.update(send=lambda m: "", now=now)["ok"] and solarweb.state()["values"]["daten_ok"] == 0, "fresh installation without any source")


def _bundled():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "netztarife.json")
    return json.load(open(p, encoding="utf-8"))


def test_new_grid_tariff():
    """reference numbers of the E-Control check: Upper Austria, 10000 kWh of which 2000 low tariff"""
    t = _bundled()
    ooe = {"grid_enabled": True, "grid_area": "oberoesterreich"}
    g = prices.resolve_grid(t, ooe, D(2028, 2, 1, 12))
    check((g["leistung_eur_kw"], g["leistung_ueber10_eur_kw"], g["leistung_min_kw"], g["grundpauschale_jahr_eur"], g["netznutzung_ct"]) == (2.41, 3.62, 2.0, 0, 5.41), "new tariff from 2028: %s" % g)
    cost = lastmanager.power_cost
    check(abs(12 * cost(12, g, 0) - 376.08) < 0.01 and abs(12 * cost(1, g, 0) - 57.84) < 0.01 and cost(0, g, 0) == cost(2, g, 0), "highest quarter hour, at least 2 kW")
    old, new = prices.tarife_at(t, D(2027, 12, 31).date()), prices.tarife_at(t, D(2028, 1, 1).date())
    a, b = old["gebiete"]["oberoesterreich"], new["gebiete"]["oberoesterreich"]
    check(abs(rechnung.grid_year(a, old, 8000, 2000, 12, cost) - 755.09) < 1, "old tariff: %s" % rechnung.grid_year(a, old, 8000, 2000, 12, cost))
    check(abs(rechnung.grid_year(b, new, 8000, 2000, 12, cost) - 951.38) < 0.02 and abs(rechnung.grid_year(b, new, 8000, 2000, 1, cost) - 633.14) < 0.02, "new tariff: %s" % rechnung.grid_year(b, new, 8000, 2000, 12, cost))
    start = {}
    for e in sorted(t["ab"], key=lambda e: e["gueltig_ab"]):
        for k, area in e["gebiete"].items():
            if area.get("leistung_eur_kw"):
                start.setdefault(k, e["gueltig_ab"])
                check(area["leistung_min_kw"] == 2.0 and area["leistung_eur_kw"] < 10, "%s %s complete" % (k, e["gueltig_ab"]))
    check(set(start) == set(t["gebiete"]) and start["klagenfurt"] == start["kaernten"] == "2027-07-01" and start["salzburg"] == "2027-10-01" and start["kleinwalsertal"] == "2028-07-01" and start["wien"] == "2028-01-01", "start per area: %s" % start)
    sup = t["anbieter"]
    check(len(sup) >= 25 and len({x["id"] for x in sup}) == len(sup) and all(0 <= x["grund_eur"] < 20 and (x["aufschlag_ct"] is None or 0 <= x["aufschlag_ct"] < 6) for x in sup), "suppliers")
    f = lambda kw: cost(kw, g, 20) * 100  # noqa: E731
    p = advisor.compute(_hours([10] + [12] * 6), None, None, {"auto1_bedarf_kwh": 1.5}, {1: "A", 2: "B"}, dict(advisor.DEFAULTS), T0, limit=20.0, peak_ct=f, peak_now=0.0)[2]
    check(0 < max(p["auto_kw"].values()) <= 2.5, "charging stays near the 2 kW that are billed anyway: %s" % p["auto_kw"])


def test_bill():
    # night consumption is covered by the battery as far as it goes
    imp, exp = rechnung.balance([1.0] * 24, [0] * 10 + [6.0] * 4 + [0] * 10, 10.0, 5.0, 0.0)[:2]
    check(abs(sum(imp) - sum(imp[:10]) - sum(imp[14:])) < 1e-6 and sum(imp) < 14 and sum(exp) > 0, "battery covers part of the night: %s %s" % (sum(imp), sum(exp)))
    check(sum(rechnung.balance([1.0] * 24, [0] * 24, 0, 5.0, 0.0)[0]) == 24, "without battery and sun everything comes from the grid")
    now = D(2026, 12, 16, 12).timestamp()
    cfg = dict(solarweb.DEFAULTS, bezug_mwst_pct=20, grid_enabled=False, bezug_aufschlag_ct=1.0, grundgebuehr_eur=5.0, consumption_enabled=True)
    flat = {i: ([1.0] * 24, [0.5] * 24) for i in range(1, 13)}
    book = {"tage": {}, "boerse": {"%d-%02d" % (y, m): [9.0] * 24 for y in (2025, 2026) for m in range(1, 13)}}
    cost = lastmanager.power_cost
    v, d = rechnung.compute(cfg, book, {}, {}, None, [], flat, {"monate": {}, "typisch": 5.0}, now, cost)
    # December: 744 kWh x 10 ct + 5 EUR, plus VAT; feed-in 372 kWh x 9 ct
    check(abs(v["rechnung_monat_eur"] - (74.4 + 5) * 1.2) < 0.01 and abs(v["rechnung_monat_erloes_eur"] - 33.48) < 0.01, "month: %s" % v)
    check(abs(v["rechnung_jahr_eur"] - (876 + 60) * 1.2) < 0.01 and v["rechnung_jahr_bezug_kwh"] == 8760 and v["rechnung_jahr_gemessen_proz"] == 0, "year: %s" % v)
    check(abs(sum(x["summe"] for x in d["jahr"]["monate"]) - v["rechnung_jahr_eur"]) < 0.1 and len(d["jahr"]["monate"]) == 12, "months add up")
    m = d["monat"]
    check(abs(m["energie"] + m["grund"] + m["netz"] + m["leistung"] + m["abgaben"] + m["ust"] - m["summe"]) < 0.02, "parts add up")
    got = rechnung.compute(dict(cfg, rechnung_bezug_kwh=4380.0, rechnung_lieferung_kwh=1000.0), book, {}, {}, None, [], flat, {"monate": {}, "typisch": 5.0}, now, cost)[0]
    check(abs(got["rechnung_jahr_bezug_kwh"] - 4380) < 2, "last yearly bill calibrates the estimate: %s" % got["rechnung_jahr_bezug_kwh"])
    start = rechnung.compute(dict(cfg, rechnung_monat_start=7), book, {}, {}, None, [], flat, {"monate": {}, "typisch": 5.0}, now, cost)[1]["jahr"]
    check((start["von"], start["bis"]) == ("Juli 2026", "Juni 2027"), "billing year")
    book["tage"]["2026-12-15"] = {"b": [2.0] * 24, "l": [0.0] * 24, "p": [19.0] * 24, "m": 1}
    v2, d2 = rechnung.compute(cfg, book, {}, {}, None, [], flat, {"monate": {}, "typisch": 5.0}, now, cost)
    check(abs(v2["rechnung_monat_eur"] - v["rechnung_monat_eur"] - (48 * 0.2 - 24 * 0.1) * 1.2) < 0.02 and d2["jahr"]["monate"][11]["gemessen"] > 0, "measured day counts with its own price")
    grid = dict(cfg, grid_enabled=True, grid_area="oberoesterreich")
    v3, d3 = rechnung.compute(grid, book, _bundled(), {}, None, [], flat, {"monate": {}, "typisch": 11.0}, now, cost)
    n = d3["netz_neu"]
    check(v3["rechnung_jahr_eur"] > v2["rechnung_jahr_eur"] + 600 and n["ab"] == "2028-01-01" and n["entwurf"] and n["je_kw"] > 40, "grid costs and comparison: %s" % n)
    m = rechnung.compute(dict(grid, power_tariff=True), book, _bundled(), {}, None, [], flat, {"monate": {}, "typisch": 11.0}, now, cost)[1]["netz_neu"]
    check(m["neu"] == n["neu"] and m["alt"] != n["alt"], "comparison also for the metered tariff: %s" % m)
    check(rechnung.compute(cfg, {}, {}, {}, None, [], flat, {"monate": {}, "typisch": 5}, now, cost) == ({}, None), "no prices, no bill")
    svg = charts.bill_chart(d3["jahr"]["monate"])
    check(svg.count("<title>") == 12 and "nan" not in svg and charts.bill_chart([]) == "", "chart of the bill")


def test_autarky():
    n = D(2026, 12, 16, 0).timestamp()
    cfg = dict(advisor.DEFAULTS, betriebsmodus="autarkie", recommend_soc_target=80, autarkie_min_soc=40)
    night = _hours([10] * 6 + [50] * 12)
    v, tips, _ = advisor.compute(advisor.autark(night), 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 0 and v["speicher_netzladen_kwh"] == 0, "battery never charges from the grid")
    names = {1: "A", 2: "B"}
    car = {"auto1_bedarf_kwh": 40.0, "auto1_zuhause": 1, "soc_auto1_proz": 50}
    v, tips, p = advisor.compute(advisor.autark(night), None, None, car, names, cfg, n)
    check(v["auto1_laden_jetzt"] == 0 and p["auto_kw"] == {} and any("Sonnenstrom" in t["titel"] for t in tips), "full enough: the car waits for the sun")
    v, tips, p = advisor.compute(advisor.autark(_hours([12, 10] + [30] * 10)), None, None, dict(car, soc_auto1_proz=20), names, cfg, n)
    check(abs(sum(p["auto_kw"].values()) - 40 / 3.0) < 0.2 and v["auto1_laden_ct"] < 13, "only up to the minimum level, at real prices: %s %s" % (v, p["auto_kw"]))
    sun = [0] * 10 + [12, 12, 0]
    v, _, _ = advisor.compute(advisor.autark(_hours([5] * 13, sun)), None, None, dict(car, soc_auto1_proz=20), names, dict(cfg, car_ready="13:00"), n)
    check(v["auto1_laden_zeit"].startswith("10:00") and v["geraete_zeit"] == "10:00–12:00", "sunshine before cheap grid power: %s" % v)
    r = dict(recommend.DEFAULTS, recommend_enabled=True, betriebsmodus="autarkie", autarkie_min_soc=40)
    check(recommend.compute({"gesamt_ct": 1, "auto1_laden_jetzt": 0, "soc_auto1_proz": 60}, r)["laden_jetzt"] == 0, "cheap price does not count")
    check(recommend.compute({"gesamt_ct": 30, "auto1_laden_jetzt": 1, "soc_auto1_proz": 20}, r)["laden_jetzt"] == 1, "below the minimum level the plan counts")
    check(recommend.compute({"einspeisung_w": 5000, "soc_auto1_proz": 60}, r)["laden_empfehlung"] == 2, "surplus always")
    ww = dict(warmwasser.DEFAULTS, ww_min=45, ww_max=55)
    run, _ = warmwasser.plan(advisor.autark(_hours([10] * 6 + [30] * 6)), 51.0, 0.2, ww)
    check(not run, "warm enough: no heating from the grid: %s" % run)
    run, _ = warmwasser.plan(advisor.autark(_hours([10] * 12, [0] * 8 + [6] * 4)), 51.0, 0.2, ww)
    check(run and min(run) >= n + 8 * 3600, "heating waits for the sun: %s" % run)
    check(min(warmwasser.plan(advisor.autark(_hours([10] * 6)), 44.0, 0.2, ww)[0]) == n, "too cold: heated at once")
    h = advisor.autark(_hours([10]))[0]
    check(advisor.real(h)["bezug"] == 10 and h["lieferung"] == 0, "real prices kept")


def test_names():
    block = lambda n, typ="Meter": {"typ": "baustein", "teile": [{"ms": "1", "uuid": "x", "aus": "", "name": n + " · Technik · " + typ}]}  # noqa: E731
    cfg = dict(solarweb.DEFAULTS, quellen={"soc": block("Akku Keller"), "wp1": block("Heizung"), "soc1": block("Ladezustand Flitzer", "InfoOnlyAnalog"), "wp2": {"typ": "http", "adresse": "http://h/x", "name": "Shelly Pool"}, "ww": block("Haus", "EFM")})
    n = quellen.namen(cfg)
    check((n["speicher_name"], n["wp1_name"], n["wp2_name"], n["car1_name"], n["car2_name"], n["ww_name"]) == ("Akku Keller", "Heizung", "Shelly Pool", "Flitzer", "Auto 2", "Warmwasser"), "names of blocks and devices: %s" % n)
    n = quellen.namen(dict(cfg, wp1_name="Sole", car1_name="Blitz"))
    check(n["wp1_name"] == "Sole" and n["car1_name"] == "Blitz", "own name first")
    la = {k: x for k, _, x, _ in quellen.labels(cfg, {1: "Flitzer", 2: "Auto 2"})}
    check(la["soc"] == "Ladestand Akku Keller" and la["wp1"] == "Leistung Heizung" and la["home1"] == "Flitzer zuhause (1/0)" and la["soc2"] == "Ladestand Auto 2", "labels: %s" % la)
    la = {k: x for k, _, x, _ in quellen.labels(solarweb.DEFAULTS, {1: "Auto 1", 2: "Auto 2"})}
    check(la["wp1"] == "Leistung Wärmepumpe 1" and la["soc"] == "Ladestand Hausspeicher", "general labels without names")
    check(quellen.clean({"wp2": {"typ": "http", "adresse": "http://h/x", "name": " Shelly Pool "}})["wp2"]["name"] == "Shelly Pool", "name of the found device is kept")
    check("Akku Keller" in charts.flow_chart({"netz_w": 100, "batterie_soc": 50, "wp1_kw": 1.0}, cfg), "names in the energy flow")


def _xlsx(rows):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", "<sheetData>" + "".join('<row r="%d"><c r="A%d" s="1"><v>%s</v></c><c r="B%d"><v>9</v></c><c r="D%d" s="2"><v>%s</v></c></row>' % (i, i, a, i, i, d) for i, (a, d) in enumerate(rows, 5)) + "</sheetData>")
    return b.getvalue()


OEMAG = """<h2>Marktpreise 2026</h2><table><tr><th>Monat</th><th>Marktpreis Photovoltaik</th></tr><tr><td>Jänner</td><td>8,842 ct/kWh</td><td>8,796 ct/kWh</td></tr>
<tr><td>März</td><td>5,720&nbsp;ct/kWh</td><td>5,674 ct/kWh</td></tr></table><p>für Photovoltaik und andere Energieträger 0,408 ct/kWh</p>"""


def test_feed_in_sources():
    got = einspeisung.parse_oemag(OEMAG.encode())
    check(got == {"oemag": {"2026-01": 8.842, "2026-03": 5.72}, "ausgleich": {"2026": 0.408}}, "OeMAG table, photovoltaics only: %s" % got)
    q = einspeisung.parse_quartal("<b>1. Quartal 2027</b> Gültigkeit hat.<p>Dieser Marktpreis beträgt demzufolge <b>141,07 Euro/MWh *</b> (nach 152,82 Euro/MWh".encode())
    check(q == {"quartal": {"2027-1": 14.107}}, "quarterly price: %s" % q)
    r = einspeisung.parse_rmw(_xlsx([(46296, 17.71), (46327, 25.23), ("x", 1)]))
    check(r == {"rmw": {"2026-10": 17.71, "2026-11": 25.23}}, "Excel file: %s" % r)
    for f, raw in ((einspeisung.parse_oemag, b"<html>Wartung</html>"), (einspeisung.parse_quartal, b""), (einspeisung.parse_rmw, b"PK nonsense")):
        try:
            f(raw)
            check(False, "broken page must not pass")
        except ValueError:
            check(True, "broken page")
    markt = einspeisung.merged({"einspeisung": {"oemag": {"2026-11": 14.874}, "rmw": {"2026-11": 25.23}, "quartal": {"2026-4": 15.282}}}, {})
    check(einspeisung.wanted(markt, date(2026, 12, 25)) == [], "nothing due in December")
    check([x[0] for x in einspeisung.wanted(markt, date(2027, 1, 2))] == ["OeMAG-Marktpreis", "Referenzmarktwert", "Quartalsmarktpreis"], "all due in January")

    def load(url):
        if url == einspeisung.URL_RMW:
            raise ValueError("HTTP 503")
        return OEMAG.encode() if url == einspeisung.URL_OEMAG else b"kaputt"
    data, err = einspeisung.update({"rmw": {"2026-11": 25.23}}, markt, date(2027, 1, 2), load)
    check(data["oemag"]["2026-01"] == 8.842 and data["rmw"] == {"2026-11": 25.23} and "503" in err and "Quartal" in err, "one source fails, the others stay: %s %s" % (data, err))


def _feed(tid="", data=None, spot=None, **kw):
    cfg = dict(solarweb.DEFAULTS, einspeisetarif=tid, **kw)
    return cfg, einspeisung.Feed(cfg, einspeisung.merged(_bundled(), data), spot)


def test_feed_in_tariffs():
    nov = D(2026, 11, 15, 12)
    for tid, spot, want in (("", 20, 20), ("oemag", 20, 14.87), ("energieag_float", 20, 23.73), ("estmk_flex", 20, 21.45), ("awattar_spot", 5, 4.05), ("awattar_spot", -5, -5.95), ("estmk_spot", 2, 0.8), ("rmw", 1, 25.23)):
        cfg, f = _feed(tid)
        check(abs(f.price(spot, prices.markups_for(cfg, nov)[0], nov) - want) < 0.011, "%s at %s ct -> %s, got %s" % (tid, spot, want, f.price(spot, prices.markups_for(cfg, nov)[0], nov)))
    low = {"rmw": {"2026-05": 0.9}}
    may = D(2026, 5, 15, 12)
    check([_feed(t, low)[1].price(5, {}, may) for t in ("energieag_float", "energieag_loyal")] == [0, 2], "lowest price of the tariffs")
    cfg, f = _feed("fix", lieferung_fix_ct=7.5, lieferung_faktor=0.5, price_windows=[{"from": "10:00", "to": "14:00", "lieferung_fix_ct": 9}])
    check([f.price(30, prices.markups_for(cfg, D(2026, 12, 1, h))[0], D(2026, 12, 1, h)) for h in (8, 12)] == [7.5, 9], "fixed price, also per time window")
    # not yet published: sunshine-weighted exchange price, OeMAG between 60 and 100 % of the quarterly price less balancing energy
    for spot, want in ((30.0, 14.874), (12.0, None), (3.0, 0.6 * 15.282 - 0.408)):
        f = _feed("oemag", spot=lambda y, m: [spot if (y, m) == (2026, 12) else 25.23 if m == 11 else 17.71 if m == 10 else 10.53] * 24)[1]
        ct, known = f.month("oemag", 2026, 12)
        check(not known and abs(ct - (want if want else spot - 0.408)) < 0.01, "OeMAG estimate for %s ct: %s" % (spot, ct))
    check(f.name() == "OeMAG Marktpreis" and not f.published(D(2026, 12, 5)) and f.published(nov), "name and state")
    check(f.month("oemag", 2099, 3)[0] is not None, "far future: some estimate")
    check(_feed("oemag")[1].price(11, prices.markups_for({}, nov)[0], D(2030, 1, 1)) is not None, "nothing known: exchange price")
    svg = einspeisung.overview(_feed("oemag")[1], date(2026, 12, 25))
    check(len(svg) == 13 and svg[-2]["oemag"] == 14.874 and svg[-2]["oemag_fix"] and not svg[-1]["oemag_fix"], "months for the page")
    t = _bundled()["einspeisung"]["tarife"]
    check(len({x["id"] for x in t}) == len(t) and all(x["art"] in ("spot", "rmw", "oemag") and x["id"] not in einspeisung.OWN for x in t), "table is consistent")
    # price series and bill use the tariff
    rows = [{"start": int(nov.timestamp()), "end": int(nov.timestamp()) + 3600, "ct": 20.0}]
    cfg, f = _feed("oemag", price_enabled=True)
    check(prices.series(rows, cfg, {}, 0, f)[0]["lieferung"] == 14.87 and prices.compute(rows, cfg, nov.timestamp(), None, f)["lieferung_tarif"] == "OeMAG Marktpreis", "series and current value")
    flat = {i: ([1.0] * 24, [0.5] * 24) for i in range(1, 13)}
    book = {"tage": {}, "boerse": {"%d-%02d" % (y, m): [20.0] * 24 for y in (2025, 2026) for m in range(1, 13)}}
    d = rechnung.compute(cfg, book, {}, {}, None, [], flat, {"monate": {}, "typisch": 5.0}, D(2026, 12, 16, 12).timestamp(), lastmanager.power_cost, f)[1]["jahr"]
    nm = next(x for x in d["monate"] if x["monat"] == "2026-11")
    check(abs(nm["erloes"] - 360 * 0.1487) < 0.05, "November paid with the published price: %s" % nm)
    e = d["einspeisung"]
    check(len(e) == len(t) and sum(x["aktiv"] for x in e) == 1 and e == sorted(e, key=lambda x: -x["eur"]), "comparison of the tariffs: %s" % e)
    aw = next(x for x in e if "SUNNY" in x["name"])
    check(abs(aw["eur"] - (4380 * 0.162 - 12 * 4.79)) < 1, "with the base fee: %s" % aw)


def test_feed_in_save():
    solarweb.save(json.dumps({"einspeisetarif": "oemag"}))
    check(solarweb.load_config()["einspeisetarif"] == "oemag", "tariff saved")
    for bad in ({"einspeisetarif": "gibtsnicht"}, {"einspeisetarif": "fix", "lieferung_fix_ct": 0}):
        try:
            solarweb.save(json.dumps(bad))
            check(False, "must be refused: %s" % bad)
        except ValueError:
            check(solarweb.load_config()["einspeisetarif"] == "oemag", "refused, nothing changed")
    solarweb.save(json.dumps({"einspeisetarif": "fix", "lieferung_fix_ct": "7,5"}))
    check(solarweb.load_config()["lieferung_fix_ct"] == 7.5, "fixed price saved")
    solarweb.save(json.dumps({"einspeisetarif": ""}))


def _feedhours(bezug, sell, pv_, load=1.0):
    return [dict(h, lieferung=float(x)) for h, x in zip(_hours(bezug, pv_, load), sell)]


def test_weighing():
    cfg = dict(advisor.DEFAULTS)
    n = D(2026, 12, 16, 0).timestamp()
    # morning: feed-in 30 ct, noon only 5 ct, plenty of sun later: sell first, store later
    h = _feedhours([35] * 12, [30, 30, 5, 5, 5, 5] + [5] * 6, [6, 6, 6, 6, 6, 6] + [0] * 6)
    v, tips, p = advisor.compute(h, 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 3 and "zuerst einspeisen: jetzt–02:00" in v["speicher_text"], "sell first: %s" % v)
    s = steuerung.compute(dict(solarweb.DEFAULTS), {"daten_ok": 1}, 0, p, None, None, n)
    check(s["em_max_speicher_kw"] == 0.1 and "einspeisen" in s["em_grund"], "energy manager holds the charging back: %s" % s)
    w, d = advisor.weigh(h, p, {}, None, cfg)
    check(w["ueberschuss_rat_nr"] == 0 and w["eigenverbrauch_vorteil_ct"] == 5, "feeding in is worth most: %s" % w)
    # the same price all day (OeMAG): store at once as in normal operation
    h = _feedhours([35] * 12, [14.87] * 12, [6] * 6 + [0] * 6)
    v, tips, p = advisor.compute(h, 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 0, "flat feed-in price: normal operation: %s" % v)
    check(advisor.plan_battery(h, 0, 10, 5, 3)[0][0]["charge"] > 4, "stores the first surplus")
    h = _feedhours([35] * 12, [14.87] * 12, [2] + [0] * 11)
    p = advisor.compute(h, 20, 12.5, {}, {}, cfg, n)[2]
    w, d = advisor.weigh(h, p, {}, 12.0, cfg)
    check(w["ueberschuss_rat"] == "Speicher" and abs(w["speicher_wert_ct"] - (35 - 3) * advisor.LADEN_ETA) < 0.3, "stored kWh replaces 35 ct less losses and wear: %s" % w)
    check([r["art"] for r in d["zeilen"]][-2:] == ["ww", "geraete"] and sum(r["beste"] for r in d["zeilen"]) == 1 and d["ueberschuss"] == 1, "ranking: %s" % d)
    # feed-in 50 ct: worth more than anything at home
    h = _feedhours([35] * 12, [50] * 12, [4] + [0] * 11)
    p = advisor.compute(h, 20, 12.5, {"auto1_bedarf_kwh": 10.0, "auto1_zuhause": 1, "soc_auto1_proz": 50}, {1: "A"}, cfg, n)[2]
    w, d = advisor.weigh(h, p, {1: "A"}, None, cfg)
    check(w["ueberschuss_rat_nr"] == 0 and w["eigenverbrauch_vorteil_ct"] == -15 and any(r["name"] == "A laden" and r["ct"] == 35 for r in d["zeilen"]), "feed-in dearer than purchase: %s" % d)
    auto = dict(cfg, betriebsmodus="autarkie")
    p = advisor.compute(advisor.autark(h), 20, 12.5, {}, {}, auto, n)[2]
    check(advisor.weigh(advisor.autark(h), p, {}, None, auto)[0]["ueberschuss_rat"] == "Speicher", "self-sufficiency never prefers feeding in")
    p = advisor.compute(h, 100, 12.5, {}, {}, cfg, n)[2]
    check("speicher_wert_ct" not in advisor.weigh(h, p, {}, None, cfg)[0], "full battery is no option")
    ww = dict(warmwasser.DEFAULTS, ww_min=45, ww_max=55)
    check(warmwasser.later_ct(ww, 55, {}, h) is None and 34 < warmwasser.later_ct(ww, 46, {}, h) < 36, "price of the hot water later")
    r = dict(recommend.DEFAULTS, recommend_enabled=True)
    base = {"einspeisung_w": 5000, "soc_auto1_proz": 60, "auto1_laden_jetzt": 0, "auto1_laden_ct": 18, "lieferung_ct": 25}
    check(recommend.compute(base, r)["laden_empfehlung"] == 0 and "Einspeisen" in recommend.compute(base, r)["laden_grund"], "sell now, charge cheaper later")
    check(recommend.compute(dict(base, lieferung_ct=15), r)["laden_empfehlung"] == 2 and recommend.compute(base, dict(r, recommend_price_mode="fix"))["laden_empfehlung"] == 2, "otherwise surplus into the car")


def test_zones():
    cfg = dict(solarweb.DEFAULTS)
    t0 = int(D(2026, 12, 16).timestamp())
    p = [10] * 6 + [30] * 4 + [15] * 6 + [40] * 8
    check(zonen.split(p) == [0, 6, 10, 16], "borders where the price changes: %s" % zonen.split(p))
    lens = [b - a for a, b in zip(zonen.split([5, 50] + [20] * 22), zonen.split([5, 50] + [20] * 22)[1:] + [24])]
    check(len(lens) == 4 and min(lens) >= 2, "no zone below two hours: %s" % lens)
    check(len(zonen.split([7] * 23)) == 4 and len(zonen.split(list(range(25)))) == 4, "flat day and days of the clock change")
    s = [dict(h, boerse=0) for h in _hours(p + [20] * 24)]
    pv_, load = [0.0] * 11 + [4.0] * 3 + [0.0] * 34, [1.0] * 48
    now = t0 + 7 * 3600 + 60
    acts = [("Auto laden", [t0 + 12 * 3600, t0 + 13 * 3600, t0 + 23 * 3600]), ("Speicher entladen", [t0 + i * 3600 for i in range(16, 24)]), ("Warmwasser heizen", [t0 + 3600])]
    v, d = zonen.compute(s, cfg, pv_, load, t0, acts, now)
    z = d["heute"]
    check([x["stufe"] for x in z] == [1, 3, 2, 4] and [x["zeit"] for x in z] == ["00:00–06:00", "06:00–10:00", "10:00–16:00", "16:00–24:00"], "levels and times: %s" % z)
    check([x["rat"] for x in z] == ["vorbei", "Normalbetrieb", "Auto laden 12:00–14:00", "Auto laden 23:00–24:00; Speicher entladen"], "plans per zone: %s" % [x["rat"] for x in z])
    check(z[2]["ueberschuss"] == 9.0 and v["zone_nr"] == 2 and v["zone_stufe"] == 3 and v["zone_ende"] == "10:00", "current zone: %s" % v)
    check(d["morgen"][0]["flach"] == 1 and all(x["rat"] == "Normalbetrieb" for x in d["morgen"]), "flat day: nothing to shift")
    check(all(k in v for k, *_ in zonen.defs()) and len(v) == len(zonen.defs()), "every described value is delivered")
    v, d = zonen.compute(s[:24], dict(cfg, zonen_modus="fix", zone2_ab=5, zone3_ab=12, zone4_ab=20), None, None, t0, [], now)
    check([x["zeit"] for x in d["heute"]] == ["00:00–05:00", "05:00–12:00", "12:00–20:00", "20:00–24:00"], "fixed times")
    check(d["heute"][3]["rat"] == "Große Verbraucher vermeiden" and d["morgen"] == [] and v["morgen_zone1_stufe"] == 0, "hint without a plan, tomorrow unknown")
    check(zonen.compute([], cfg, None, None, t0, [], now)[0]["zone_stufe"] == 0, "no prices")
    solarweb.save(json.dumps({"zonen_modus": "fix", "zone2_ab": "7", "zone3_ab": 11, "zone4_ab": 18}))
    check([solarweb.load_config()[k] for k in zonen.STARTS] == [7, 11, 18], "times saved")
    for bad in ({"zone2_ab": 12}, {"zone4_ab": 24}, {"zonen_modus": "x"}, {"zone3_ab": "a"}):
        try:
            solarweb.save(json.dumps(bad))
            check(False, "must be refused: %s" % bad)
        except ValueError:
            check(True, "refused")
    solarweb.save(json.dumps({"zonen_modus": "auto"}))
    html = page.zones_card(zonen.compute(s, cfg, pv_, load, t0, acts, now)[1])
    check("vorbei" not in html and "10:00–16:00" in html and page.zones_card(None) == "", "card of the app page")


def test_peak_plan():
    names, cfg = {1: "A", 2: "B"}, dict(advisor.DEFAULTS)
    need = {"auto1_bedarf_kwh": 8.0, "auto2_bedarf_kwh": 2.0}
    cost = lambda kw: 500.0 * kw  # noqa: E731
    top = lambda p: max(p["last_kw"].values())  # noqa: E731
    night = [dict(h, spitze=1.5) for h in _hours([18, 19, 19, 19, 20, 20, 20, 25, 25, 25, 25, 25])]
    _, _, free = advisor.compute(night, None, None, need, names, cfg, T0)
    v, tips, p = advisor.compute(night, None, None, need, names, cfg, T0, None, cost, None)
    check(top(free) > 11 and top(p) <= 5.0 and abs(sum(p["auto_kw"].values()) - 10) < 0.1, "both cars charged, but one after the other: %.1f instead of %.1f kW" % (top(p), top(free)))
    check("Viertelstundenspitze" in " ".join(t["text"] for t in tips), "reason named")
    # the peak was already reached this month: no reason to hold back when it is billed
    check(top(advisor.compute(night, None, None, need, names, cfg, T0, None, cost, 12.0)[2]) > 9, "paid peak may be used")
    q = advisor.compute(night, None, None, need, names, cfg, T0, 25.0, cost, 12.0, False)[2]
    check(top(q) <= 5.0 and q["cap"] == 25.0, "planning price only: small peak, load manager keeps the real limit")
    # battery: cheap hours, a higher peak only when it pays
    h = _hours([10] * 3 + [40] * 12)
    a = advisor.compute(h, 20, 12.5, {}, {}, cfg, T0, None, lambda kw: 5000.0 * kw, None)[2]
    b = advisor.compute(h, 20, 12.5, {}, {}, cfg, T0, None, lambda kw: 1.0 * kw, None)[2]
    check(top(a) <= 3.5 and top(b) > 4, "battery from the grid: %.1f / %.1f kW" % (top(a), top(b)))
    # appliances do not run together with the car
    d = advisor.compute(_hours([30] * 7 + [10] + [12] * 6), None, None, {"auto1_bedarf_kwh": 4.0}, names, dict(cfg, car_ready="14:00"), T0, 5.0)[2]
    dev = next(x[1] for x in d["zeiten"] if x[0] == "Geräte einschalten")
    check(not set(dev) & set(d["auto_kw"]) and top(d) <= 5.0, "appliances next to the car: %s" % d["zeiten"])
    # hot water and preheating
    ww = dict(warmwasser.DEFAULTS, ww_kw=2.0)
    hrs = _hours([30] * 4 + [10, 11] + [30] * 6)
    check(T0 + 4 * 3600 in warmwasser.plan(hrs, 50, 0.8, ww)[0] and T0 + 4 * 3600 not in warmwasser.plan([dict(x, platz=0.5 if i == 4 else 5.0) for i, x in enumerate(hrs)], 50, 0.8, ww)[0], "hot water gives way to the peak")
    check(min(warmwasser.plan([dict(x, platz=0.0) for x in hrs], 44, 0.8, ww)[0]) == T0, "minimum temperature comes first")
    hz = dict(heizung.DEFAULTS)
    cold = {x["ts"]: 0.0 for x in hrs}
    n1, r1 = heizung.plan(hrs, cold, 2.0, 0.0, hz)
    n2, r2 = heizung.plan([dict(x, platz=0.0) for x in hrs], cold, 2.0, 0.0, hz)
    check(max(r1) > max(n1) * 1.3 and max(r2) <= max(n2) + 1e-6 and abs(sum(r2) - sum(n2)) < 1e-6, "no preheating without free power")
    # list for the page
    t = advisor.timetable(night, p, T0 + 60)
    check([r["name"] for r in t["zeilen"]][-1] == "Geräte einschalten" and t["spitze"] <= 5.0 and t["sonne"] == "" and t["bis"] == "12:00", "timetable: %s" % t)
    # surplus
    h = _feedhours([27.4] * 6, [26.4] * 6, 5.0)
    p = {"auto_wert": {1: 25.4}}
    check(advisor.weigh(h, p, names, None, cfg)[0]["ueberschuss_rat_nr"] == 2, "1 ct more for feeding in is not enough")
    w, d = advisor.weigh(h, p, names, None, cfg, False)
    check(w["ueberschuss_rat_nr"] == -1 and w["ueberschuss_rat"] == "Kein Überschuss" and page.weigh_card(d, {}) == "" and "kein PV-Überschuss" in page.plan_card(t, d), "no surplus, no advice for it")
    # price for the plans
    tab, ooe = _bundled(), dict(solarweb.DEFAULTS, grid_enabled=True, grid_area="oberoesterreich")
    now = D(2026, 12, 16, 12).timestamp()
    g = prices.resolve_grid(tab, ooe, D(2026, 12, 16, 12))
    r, since = solarweb.planning_price(tab, ooe, g, now)
    check(g["leistung_eur_kw"] == 0 and r["leistung_eur_kw"] == 2.41 and since == "2028-01-01", "next known power price: %s" % since)
    check(solarweb.planning_price(tab, dict(ooe, spitze_planen=False), g, now) == (None, ""), "switched off")
    check(solarweb.planning_price(tab, ooe, r, now) == (r, ""), "billed already")
    up = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "preupgrade.sh"), encoding="utf-8").read()
    check('rm -f "$SAVE/config/netztarife.json"' in up, "an upgrade does not bring back the old tariff table")


def test_running_times():
    names, cfg = {1: "A", 2: "B"}, dict(advisor.DEFAULTS, **fahrplan.DEFAULTS)
    one = {"auto1_bedarf_kwh": 20.0, "auto1_zuhause": 1, "soc_auto1_proz": 50.0}
    at = lambda p: sorted((t - T0) // 3600 for t in p)  # noqa: E731
    h = _hours([30, 10, 30, 30, 11, 12, 12, 30])
    ready = T0 + 8 * 3600
    check(at(advisor.plan_car(h, 20, 11, ready)[0]) == [1, 4], "one hour each is allowed")
    p, ct, left = advisor.plan_car(h, 20, 11, ready, least=3)
    check(at(p) == [4, 5, 6] and max(p.values()) < 7 and left < 0.01 and abs(ct - 11.67) < 0.05, "one run of three hours, slower: %s %s" % (p, ct))
    check(at(advisor.plan_car(h[:2], 20, 11, ready, least=3)[0]) == [0, 1], "a full car matters more than the length of the run")
    check(advisor.plan_car(h, 1.0, 11, ready)[0] == {T0 + 3600: advisor.MIN_LADE_KW}, "never below the smallest charging power")
    # just started: keeps going although the plan has changed
    dear = _hours([30, 10, 10, 10, 10])
    check(at(advisor.plan_car(dear, 10, 11, ready, least=2, ran=0.5)[0])[0] == 0 and at(advisor.plan_car(dear, 10, 11, ready, least=2, ran=2.0)[0])[0] == 1, "minimum time is kept, then the plan decides")
    book = {}
    v = advisor.compute(_hours([10] * 2 + [30] * 8), None, None, one, names, dict(cfg, lauf_auto_h=2), T0, lauf=book)[0]
    check(v["auto1_laden_jetzt"] == 1 and book["auto1"] == T0, "start remembered")
    v = advisor.compute([dict(x, ts=x["ts"]) for x in _hours([30] + [10] * 9)], None, None, one, names, dict(cfg, lauf_auto_h=2), T0 + 1800, lauf=book)[0]
    check(v["auto1_laden_jetzt"] == 1 and book["auto1"] == T0, "still charging")
    v = advisor.compute(_hours([30, 30, 30] + [10] * 9)[2:], None, None, one, names, dict(cfg, lauf_auto_h=2), T0 + 2 * 3600 + 60, lauf=book)[0]
    check(v["auto1_laden_jetzt"] == 0 and "auto1" not in book, "free after two hours")
    # hot water: 0.6 kW lift 300 l by about 5 K per hour
    ww = dict(warmwasser.DEFAULTS, **fahrplan.DEFAULTS)
    hrs = _hours([30, 10, 30, 30, 12, 12, 30, 30, 30, 30])
    r1, r2 = warmwasser.plan(hrs, 47, 0.5, ww)[0], warmwasser.plan(hrs, 47, 0.5, dict(ww, lauf_ww_h=2))[0]
    check(at(r1)[0] == 1 and at(r2) == [4, 5], "two hours in a row: %s, then %s" % (at(r1), at(r2)))
    check(0 not in at(warmwasser.plan(hrs, 54, 0.5, ww)[0]), "no start just to top up")
    flat = _hours([30] + [10] * 5)
    check(at(warmwasser.plan(flat, 48, 0.5, dict(ww, lauf_ww_h=2), 0.5)[0])[0] == 0 and 0 not in at(warmwasser.plan(flat, 48, 0.5, ww, 3.0)[0]), "started heat pump runs on")
    check(0 in at(warmwasser.plan(hrs, 43, 0.5, dict(ww, lauf_ww_h=6))[0]), "minimum temperature first")
    c = warmwasser.course(hrs, 47, 0.5, r2, ww)
    check(c[0] == (T0, 47) and c[4][1] == 45.0 and 54 < c[6][1] <= 55.0, "temperatures: %s" % c)
    # heating
    even = {T0 + i * 3600: 0.0 for i in range(48)}
    hz = lambda c, b, price: heizung.compute(dict(heizung.DEFAULTS, **c), even, None, None, {}, _hours(price), {"verbrauch_je_grad_kwh": 2.4}, T0, None, b)[0]  # noqa: E731
    one_h = [30, 30, 10] + [30] * 10
    check(hz({"lauf_heiz_h": 1}, {}, one_h)["heiz_zeit"] == "02:00–03:00" and "heiz_zeit" not in hz({"lauf_heiz_h": 2}, {}, one_h), "too short to preheat")
    check(hz({"lauf_heiz_h": 2}, {"heizung": T0 - 1800}, [30] * 12)["heiz_modus"] == 2 and hz({"lauf_heiz_h": 2}, {"heizung": T0 - 7300}, [30] * 12)["heiz_modus"] == 1, "preheating runs on")
    d = advisor.compute(_hours([30] * 7 + [10, 10, 10] + [30] * 4), None, None, {}, names, dict(cfg, lauf_geraete_h=3), T0)[0]
    check(d["geraete_zeit"] == "07:00–10:00", "appliances: own running time")
    solarweb.save(json.dumps({"lauf_ww_h": "2"}))
    check(solarweb.load_config()["lauf_ww_h"] == 2, "saved")
    try:
        solarweb.save(json.dumps({"lauf_ww_h": 0}))
        check(False, "0 h refused")
    except ValueError:
        check(True, "0 h refused")
    solarweb.save(json.dumps({"lauf_ww_h": 1}))


def test_timetable_chart():
    names, cfg = {1: "A<b>", 2: "B"}, dict(solarweb.DEFAULTS, car_ready="09:00")
    sun = [0] * 10 + [5] * 5 + [0] * 5
    hrs = _hours([10] * 3 + [40] * 17, sun)
    val = {"auto1_bedarf_kwh": 10.0, "auto1_zuhause": 1, "soc_auto1_proz": 50.0, "auto2_bedarf_kwh": 5.0, "auto2_zuhause": 0, "soc_auto2_proz": 70.0}
    v, _, p = advisor.compute(hrs, 30, 10.0, val, names, cfg, T0)
    course = []
    warmwasser.compute(cfg, 50.0, None, {}, hrs, {}, T0, p["zeiten"], {}, course)
    lanes = fahrplan.build(hrs, p, val, cfg, names, "Akku", p["fertig"], course, T0)
    by = {la["name"]: la for la in lanes}
    check([la["name"] for la in lanes] == ["Akku", "A<b>", "B", "Warmwasser", "Geräte"], "lanes: %s" % [la["name"] for la in lanes])
    kinds = {k for _, k in by["Akku"]["h"].values()}
    lv = [x for _, x, _ in by["Akku"]["pegel"]]
    check(kinds == {1, 2, 3} and lv[0] == 0.3 and max(lv) <= 1.001 and min(lv) >= 0.199, "battery: grid, sunshine, house: %s %s" % (kinds, lv))
    check(by["A<b>"]["info"] == "50 % → 80 %" and by["B"]["info"] == "70 %, unterwegs" and not by["B"]["h"], "cars reach the target: %s" % by["A<b>"]["info"])
    svg = fahrplan.chart(hrs, lanes, p, None, T0 + 60, 8.0)
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)
    check("A&lt;b&gt;" in svg and "Grenze 8,0 kW" in svg and "versorgt das Haus" in svg, "chart")
    check("PV-Prognose" in svg and svg.count('class="pv"') == 1 and "PV-Prognose 5,0 kW, Haus" in svg, "PV forecast in the timetable")
    check(sum(e for _, e in fahrplan.sun(hrs, T0 + 60)) == 25.0 and "heute noch 25,0 kWh" in svg, "kWh of the forecast")
    check("PV-Prognose" not in fahrplan.chart(_hours([10] * 20), lanes, p, None, T0), "no forecast, no curve")
    check(fahrplan.chart(hrs[:2], lanes, p, None, T0) == "" and fahrplan.chart(hrs, [], p, None, T0) == "", "nothing to draw")
    auto = advisor.compute(advisor.autark(hrs), 30, 10.0, {}, names, dict(cfg, betriebsmodus="autarkie"), T0)[2]
    check({k for _, k in auto["speicher_h"].values()} == {2, 3}, "self-sufficiency: battery without grid power")
    idle = advisor.compute(_hours([30] * 5), 20, 10.0, {}, names, cfg, T0)[2]
    check([la["info"] for la in fahrplan.build(_hours([30] * 5), idle, {}, cfg, names, "Akku", None, [], T0)][0] == "20 % → 20 %", "empty battery is shown, too")
    low = advisor.compute(_hours([30] * 5), 10, 10.0, {}, names, cfg, T0)[2]["speicher_pegel"]
    check(all(abs(x - 10) < 0.01 for _, x in low), "below the reserve: level stays: %s" % low)


def test_charge_warning():
    names, hrs = {1: "A", 2: "B"}, _hours([27, 27, 19])
    base = {"daten_ok": 1, "autos_kw": 10.0, "verbrauch_w": 12000, "pv_w": 0, "bezug_w": 12000, "auto1_laden_jetzt": 0, "auto1_laden_ct": 19.0, "auto1_laden_zeit": "02:00–05:00", "auto1_bedarf_kwh": 10.0}
    w = lambda plan=None, **x: advisor.charge_warning(dict(base, **x), names, hrs, plan or {}, T0)  # noqa: E731
    v, t = w()
    check(v["laden_warnung"] == 1 and t["titel"] == "A: lädt gerade zu teuer" and "0,80 €" in t["text"], "too expensive: %s" % t)
    check(w(pv_w=9000)[0]["laden_warnung"] == 0 and w(autos_kw=0.2)[1] is None and w(daten_ok=0)[1] is None and w(auto1_laden_ct=26.0)[1] is None, "sunshine, not charging, old data, hardly cheaper later")
    check(w(auto1_laden_jetzt=1)[1] is None and "schneller" in w({"grenze": 6.0}, auto1_laden_jetzt=1)[1]["titel"], "in the plan, but with too much power")
    both = dict(auto2_laden_jetzt=0, auto2_laden_ct=18.0, auto2_laden_zeit="03:00–04:00", auto2_bedarf_kwh=2.0)
    check(w(**both)[1]["titel"].startswith("Ein Auto") and w(auto2_laedt=0, **both)[1]["titel"].startswith("A:") and w(auto2_laedt=1, **both)[1]["titel"].startswith("B:"), "which car")
    check("Sonnenstrom" in w(auto1_laden_ct=None, auto1_laden_zeit="bei PV-Überschuss")[1]["text"], "self-sufficiency")
    check(w(autos_kw=None)[0]["laden_warnung"] == 0, "no wallbox value")


def test_heat_curve():
    import struct
    hb = heizbedarf
    temps = {(DAY - timedelta(days=i)).isoformat(): 22.0 - i * 0.5 for i in range(1, 61)}
    row = lambda x: [x / 24.0] * 24  # noqa: E731
    st = {}
    hb.add(st, dict({d: row(1.5 * max(0.0, 17 - t)) for d, t in temps.items()}, **{"2026-01-01": row(0), DAY.isoformat(): row(9)}), DAY.isoformat())
    check("2026-01-01" not in st["tage"] and DAY.isoformat() not in st["tage"], "days before the recording and today are left out")
    c = hb.learn(st["tage"], temps, 15.0)
    check(c["g"] == 17 and abs(c["k"] - 1.5) < 0.01 and c["b"] == 0 and c["abw"] < 0.05, "limit and slope found: %s" % {k: x for k, x in c.items() if k != "punkte"})
    w = hb.learn({d: 3 + 1.5 * max(0.0, 17 - t) for d, t in temps.items()}, dict(temps), 15.0)
    check(abs(w["b"] - 3) < 0.01 and abs(w["k"] - 1.5) < 0.05, "hot water on the same meter is not heating")
    late = dict(st["tage"], **{d: st["tage"][d] * 1.2 for d in sorted(st["tage"])[-7:]})
    cold = {d: 12.0 - i % 10 for i, d in enumerate(sorted(temps))}
    more = hb.learn({d: 1.5 * (17 - t) * (1.2 if d in sorted(late)[-7:] else 1) for d, t in cold.items()}, cold, 15.0)
    check(1.08 < more["faktor"] < 1.25 and abs(hb.hourly(more, {T0: 5.0}, [None, None], T0)[0] - more["k"] * more["faktor"] * (more["g"] - 5) / 24) < 1e-9, "forecast follows the last week: %s" % more["faktor"])
    few = {d: temps[d] for d in sorted(temps)[-9:]}
    same = hb.learn({d: 1.5 * (15 - 5) for d in few}, {d: 5.0 for d in few}, 15.0)
    check(same["g"] == 15 and abs(same["k"] - 1.5) < 1e-6, "always the same weather: only the slope")
    check(hb.learn({d: 9.0 for d in sorted(temps)[:6]}, temps, 15.0) is None and hb.learn({}, {}, 15.0) is None, "too few days")
    gap = dict(st["tage"], **{sorted(temps)[0]: 0.0})
    check(abs(hb.learn(gap, temps, 15.0)["k"] - 1.5) < 0.01, "a cold day without any use is a gap in the record")
    raw = b"".join(struct.pack("<Id", int(datetime(2026, 12, 1, h).timestamp()), 0.5) for h in range(24)) + struct.pack("<Id", int(datetime(2026, 12, 2).timestamp()), float("nan"))
    check(hb.parse_statistic(raw) == {"2026-12-01": [0.5] * 24}, "record of the Miniserver")
    for bad in (b'{"LL": {}}  ', b"123"):
        try:
            hb.parse_statistic(bad)
            check(False, "no record accepted")
        except ValueError:
            check(True, "no record")
    own = hb.own({"a": {"geraete": {"wp1": {"h": [1.0] * 24, "n": 288}, "wp2": {"h": [0.5] * 24, "n": 288}}}, "b": {"geraete": {"wp1": {"h": [1.0] * 24, "n": 20}}}})
    check(own == {"a": [1.5] * 24}, "own measurement, complete days only")
    h = hb.hourly(c, {T0: 5.0}, [9.0, None], T0)
    check(abs(h[0] - c["k"] * 12 / 24) < 1e-9 and abs(h[1] - c["k"] * 8 / 24) < 1e-9 and h[30] == 0, "per hour, daily mean where the forecast is missing")
    v = hb.compute(st, c, temps, DAY)
    check(v["heiz_gestern_soll_kwh"] == v["heiz_gestern_kwh"] == 0 and v["heiz_tage"] == c["n"] and v["heiz_saison_kwh"] > 0, "values: %s" % v)
    check(charts.heat_chart(c, [("heute", 3.0), ("morgen", None)]).count("<circle") == len(c["punkte"]) + 1, "chart")
    # house forecast with separate heating
    base = {d: dict(e, load=[x + y for x, y in zip(e["load"], row(1.5 * max(0.0, 17 - temps[d])))]) for d, e in _history(DAY, 28).items()}
    heat = {"h": {d: row(1.5 * max(0.0, 17 - temps[d])) for d in base}, "kommt": [1.0] * 48, "soll": {d: 1.5 * max(0.0, 17 - temps[d]) for d in base}, "k": 1.5}
    house = sum(_history(DAY, 1)[(DAY - timedelta(days=1)).isoformat()]["load"])
    v, hrs, _ = consumption.compute(base, {}, {}, {}, {}, AT, temps, heat=heat)
    check(abs(sum(hrs["base"][24:]) - house - 24) < 0.1 and hrs["heizung"] and v["verbrauch_je_grad_kwh"] == 1.5 and v["verbrauch_prognose_abw_kwh"] < 0.2, "house %s + heating 24: %s" % (house, sum(hrs["base"][24:])))
    v, hrs, _ = consumption.compute(base, {}, {}, {}, {}, AT, temps, heat=dict(heat, h={}))
    check(hrs["heizung"] is None, "no hourly record -> as before")


def test_heating_plan_kw():
    cfg = dict(heizung.DEFAULTS, heiz_luft=False)
    curve = {"k": 2.4, "g": 15.0, "b": 0.0, "n": 30, "abw": 1.0, "punkte": []}
    even = {T0 + i * 3600: 5.0 for i in range(48)}
    out, times = {}, []
    v, _ = heizung.compute(cfg, even, None, curve, {}, _hours([10] * 2 + [40] * 12), {}, T0, times, {}, out, 3.0)
    check(out["h"][T0] > 1.5 and max(out["h"].values()) <= 3.0 + 1e-6 and out["h"][T0 + 3 * 3600] < 0.1 and v["heiz_plan_kw"] == out["h"][T0], "power per hour: %s" % out["h"])
    check(abs(out["kwh"] - 14.0) < 0.1 and v["heiz_bedarf_24h_kwh"] == 24 and abs(out["voll"] - 4 * 4) < 0.1 and abs(max(x for _, x in out["pegel"]) - 12) < 0.1, "screed: %s" % out["pegel"])
    check(times[0][0] == "Vorheizen" and times[0][2]["kwh"] == 3 and times[0][2]["ct"] == 10, "preheating with kWh and price: %s" % times)
    out = {}
    heizung.compute(dict(cfg, estrich_m2=100, heiz_cop=4.0), even, None, curve, {}, _hours([10] * 2 + [40] * 12), {}, T0, [], {}, out, 3.0)
    check(abs(out["voll"] - 100 * 6.5 * 0.0056) < 0.01 and max(x for _, x in out["pegel"]) <= out["voll"] + 1e-6, "size of the screed limits the store")
    plan = {"heizung": out, "last_kw": {}, "haus_kw": {}, "zeiten": [("Vorheizen", [T0], {})]}
    lanes = fahrplan.build(_hours([10] * 14), plan, {}, dict(cfg, ww_min=45, ww_max=55, ww_kw=1), {}, "S", None, [], T0)
    svg = fahrplan.chart(_hours([10] * 14), lanes, plan, None, T0)
    check(len(lanes) == 1 and lanes[0]["saeulen"] and "Estrich +" in svg and "vorheizen mit" in svg and "nan" not in svg, "lane")


def test_wallbox():
    cfg = {"car_kw": 11.0}
    h = _hours([10] * 4)
    ok = {"daten_ok": 1, "auto1_laden_jetzt": 0, "auto1_laden_zeit": "02:00–05:00"}
    w = lambda v, plan, blind=False: steuerung.wallbox(cfg, v, 25, plan, h, blind, T0 + 60)  # noqa: E731
    a = w(ok, {"auto_kw": {T0: 5.9}})
    check((a["wb_eco_kw"], a["wb_max_kw"], a["wb_gesperrt"], a["lebenszeichen"]) == (5.9, 5.9, 0, 1), "in the plan: %s" % a)
    a = w(ok, {"auto_kw": {T0 + 7200: 5.9}})
    check((a["wb_eco_kw"], a["wb_max_kw"], a["wb_gesperrt"]) == (0, 0, 1) and "02:00" in a["wb_grund"], "outside the plan: %s" % a)
    for v, p, b in (({"daten_ok": 0, "auto1_laden_jetzt": 0}, {}, False), ({"daten_ok": 1}, {}, False), (ok, {}, True)):
        a = w(v, p, b)
        check((a["wb_max_kw"], a["wb_gesperrt"]) == (25.0, 0), "without a reliable plan nothing is locked: %s" % a)
    check(steuerung.wallbox(cfg, ok, 25, {}, [], False, T0)["wb_max_kw"] == 25 and steuerung.wallbox(cfg, {}, None, {}, [], False, T0)["wb_max_kw"] == 22, "no prices, no limit")
    check(w(dict(ok, last_stufe=2), {"auto_kw": {T0: 5.9}})["wb_max_kw"] == 0, "overload comes first")


def test_compare():
    cfg = {"ww_enabled": True, "ww_kw": 1.0}
    now, book = T0 + 6 * 3600 + 60, {}
    for i in range(6):
        plan = {"auto_kw": {T0 + 3600: 5.0}, "zeiten": [("Warmwasser heizen", [T0 + 2 * 3600], {})], "heizung": {"h": {T0 + i * 3600: 1.0}}}
        rows = [dict(r, ts=T0 + i * 3600) for r in _hours([30 if i > 3 else 15])]
        check(vergleich.remember(book, rows, plan, cfg, T0 + i * 3600 + 60) and not vergleich.remember(book, rows, plan, cfg, T0 + i * 3600 + 120), "once per hour")
    check(not vergleich.remember({}, rows, plan, cfg, T0 + 5 * 3600 + 1800), "too late in the hour")
    days = {}
    t = heizung.temperatures({T0 + 3600: 4.0}, 3.0, T0 + 60)
    check(t[T0] == 3.0 and heizung.temperatures({T0 + 3600: 4.0}, None, T0 + 60)[T0] == 4.0, "forecast starts with the next hour")
    for i in range(6):
        d = datetime.fromtimestamp(T0 + i * 3600)
        e = days.setdefault(d.date().isoformat(), {"load": [8.0] * 24, "bezug": [8.0] * 24, "netz_n": 288, "geraete": {k: {"h": [0.0] * 24, "n": 288} for k in ("autos", "wwpower", "wp1")}})
        e["geraete"]["wp1"]["h"][d.hour] = 0.8
        e["geraete"]["wwpower"]["h"][d.hour] = 1.0 if i == 2 else 0.0
        e["geraete"]["autos"]["h"][d.hour] = 4.0 if i == 5 else 0.0
    names = {"auto": "Autos", "ww": "<W>", "heiz": "Heizung"}
    r = vergleich.evaluate(book, days, now, names)
    by = {x["art"]: x for x in r["zeilen"]}
    check((by["auto"]["treffer"], by["auto"]["mehr"], by["auto"]["soll"], by["auto"]["ist"]) == (0, 0.6, 5.0, 4.0) and by["ww"]["treffer"] == 100 and by["heiz"]["treffer"] == 80, "planned and measured: %s" % by)
    check(r["werte"]["plan_mehrkosten_eur"] == 0.6 and r["werte"]["plan_ausserhalb_kwh"] == 4.0, "extra cost: %s" % r["werte"])
    svg = vergleich.chart(r["stunden"], now)
    check("&lt;W&gt;" in svg and "<W>" not in svg and svg.count('class="s1"') == 8, "chart")
    none = {k: dict(e, auto=0.0) for k, e in book.items()}
    check(vergleich.evaluate(none, days, now, names)["werte"]["plan_mehrkosten_eur"] == 0.6, "nothing planned: compared with the cheapest hour")
    began = {d: dict(e, geraete={k: dict(g, n=(2 * 12 if d == datetime.fromtimestamp(now).date().isoformat() else 0)) for k, g in e["geraete"].items()}) for d, e in days.items()}
    part = vergleich.evaluate(book, began, now, names)
    check(part is None or all(x["art"] != "auto" or x["soll"] < 5 for x in part["zeilen"]), "hours before the measurement began do not count: %s" % part)
    for e in days.values():
        e["bezug"] = [0.0] * 24
    check(vergleich.evaluate(book, days, now, names)["werte"]["plan_mehrkosten_eur"] == 0, "own sunshine costs nothing extra")
    check(vergleich.evaluate({}, days, now, names) is None, "nothing remembered yet")


def test_screed():
    s = estrich.screed
    check(s(35, 30) == 28.5 and s(None, 30) == 30 and s(30, 30) == 30 and s(29, 30) == 30, "screed from flow and return")
    check(s(55, 45) is None and s(50, 30) is None and s(35, None) is None and s(10, 10) is None and s(46, 40) is None, "hot water and cold pipes do not count")
    line = lambda o: 30 - 0.5 * o  # noqa: E731
    book, t = {}, T0 - 100 * 3600
    for i in range(100):
        o = 5 + 5 * ((i // 25) % 2)
        estrich.remember(book, line(o) + (6 if i % 10 == 0 else 0), o, i % 10 == 0, t + i * 3600)
    c = estrich.learn(book, 15.0)
    check(c["n"] == 90 and -0.6 < c["b"] < -0.3 and abs(c["a"] + c["b"] * 7.5 - line(7.5)) < 0.8, "normal temperature learned, preheated hours left out: %s" % c)
    check(estrich.learn(book, 4.0) is None and estrich.learn({}, 15.0) is None, "too little heating")
    flat = {}
    for i in range(60):
        estrich.remember(flat, 28.0, 5.0, False, T0 + (i - 60) * 3600)
    f = estrich.learn(flat, 15)
    check(abs(f["b"] + 0.3) < 1e-6 and abs(f["a"] + f["b"] * 5 - 28) < 1e-6, "same weather all the time: usual slope")
    level = lambda x, hub=2.0: estrich.compute(dict(flat, jetzt=[[T0 - 60, x]]), 33.0, 30.0, 5.0, 15, hub, T0)  # noqa: E731
    v, m, n = level(29.0)
    check(m == {"anteil": 0.5, "hub": 2.0} and v == {"heiz_vorlauf_temp": 33.0, "heiz_ruecklauf_temp": 30.0, "estrich_temp": 29.0} and n == 48, "half full: %s %s" % (v, m))
    check(level(27)[1]["anteil"] == 0 and level(40)[1]["anteil"] == 1, "limits")
    check(estrich.compute(dict(flat, jetzt=[[T0 - 7200, 29]]), None, None, 5.0, 15, 2, T0) == ({}, None, 48), "old value: not measured")
    for i in range(5):
        estrich.remember(flat, 28.0 + i, 5.0, False, T0 + i * 60)
    check(estrich.compute(flat, None, 30, 5.0, 15, 2, T0 + 300)[0]["estrich_temp"] == 30.0 and flat["h"][str(T0)][2] == 5, "mean of the last hour")
    curve, even = {"k": 2.4, "g": 15.0, "b": 0.0, "n": 30, "abw": 1.0, "punkte": []}, {T0 + i * 3600: 5.0 for i in range(48)}
    cfg = dict(heizung.DEFAULTS, heiz_luft=False, estrich_m2=100)
    run = lambda m: heizung.compute(cfg, even, None, curve, {"stand": 0.5}, _hours([20] * 14), {}, T0, [], {}, None, 3.0, m)[0]  # noqa: E731
    w = run({"anteil": 0.5, "hub": 2.0})
    check(w["estrich_proz"] == 50 and abs(w["estrich_kwh"] - 100 * 6.5 * 0.0056) < 0.06, "measured level counts, not the calculated: %s" % w)
    check(run(None)["estrich_proz"] != 50, "without measurement calculated")
    ctl = [{"ms": "1", "u": n, "n": n, "t": "InfoOnlyAnalog", "e": "°C", "s": "", "r": ""} for n in ("WP Temp WQ Ein", "Solar Vorlauf", "Vorlauf Soll", "WP Temp Vorlauf", "WP Temp Ruecklauf", "FBH Rücklauf")]
    p = loxone.suggest(ctl, {})
    check(p["heizvl"]["u"] == "WP Temp Vorlauf" and p["heizrl"]["u"] == "FBH Rücklauf", "proposals for flow and return: %s" % p)
    check(quellen.typ({}, "heizrl") == "aus", "not used until chosen")


def test_overview():
    names, cfg = {1: "A<b>", 2: "B"}, dict(solarweb.DEFAULTS, car_ready="09:00")
    hrs = _hours([10] * 3 + [40] * 17, [0] * 10 + [5] * 5 + [0] * 5)
    val = {"auto1_bedarf_kwh": 10.0, "auto1_zuhause": 1, "soc_auto1_proz": 50.0, "auto2_bedarf_kwh": 5.0, "auto2_zuhause": 0, "soc_auto2_proz": 70.0}
    _, _, p = advisor.compute(hrs, 30, 10.0, val, names, cfg, T0)
    lanes = fahrplan.build(hrs, p, val, cfg, names, "Akku", p["fertig"], [], T0)
    rows = advisor.timetable(hrs, p, T0)["zeilen"]
    html = fahrplan.overview(hrs, p, rows, lanes, None, T0)
    import xml.dom.minidom
    xml.dom.minidom.parseString(html)
    check("A&lt;b&gt; laden" in html and "50 % → 80 %" in html and "Nichts geplant: B (70 %)" in html and "<b>Sonne</b>" in html and "25,0 kWh" in html and "übriges Haus" in html and 'class="v"' in html, "overview: %s" % html[:3000])
    check("Akku" in html and "läuft jetzt" in html and "nan" not in html and all(0 <= float(x) <= 100 for x in re.findall(r"(?:left|width|bottom|height):([-\d.]+)%", html)), "bars stay inside")
    check(fahrplan.overview(hrs[:2], p, rows, lanes, None, T0) == "" and fahrplan.overview(hrs, p, [], [], None, T0) == "", "nothing to draw")
    check(fahrplan._once("22:00–23:00, morgen 04:00–05:00, morgen 06:00–07:00") == "22:00–23:00, morgen 04:00–05:00, 06:00–07:00", "day named once")
    st = fahrplan.layers(hrs, lanes)
    check(st[0][0] == 0 and any(a == 3 and n == "A<b>" for a, n, _ in st) and max(st[0][2].values()) <= max(h["load"] for h in hrs), "house at the bottom, the car as a block: %s" % st)
    warm = [{"name": "H", "art": 1, "saeulen": True, "h": {T0: (0.4, 1), T0 + 3600: (1.4, 1)}, "mehr": {T0 + 3600: 1.0}, "pegel": [], "info": ""}, {"name": "G", "art": 6, "h": {T0: (None, 1)}, "pegel": [], "info": ""}, {"name": "S", "art": 5, "h": {T0: (2.0, 3)}, "pegel": [], "info": ""}]
    hs = [dict(h, load=1.0) for h in hrs[:4]]
    st = {a: kw for a, _, kw in fahrplan.layers(hs, warm)}
    check(abs(st[0][T0] - 0.6) < 1e-6 and abs(st[0][T0 + 3600] - 0.6) < 1e-6 and st[1][T0 + 3600] == 1.4 and st[6] == {T0: 1.0} and 5 not in st, "usual heating counts once, preheating on top; a discharging battery is no load: %s" % st)
    r = [{"name": "Vorheizen", "zeit": "14:00–15:00", "jetzt": 0, "kwh": 1.0, "ct": 20.0}]
    h2 = fahrplan.overview(hs, {"zeiten": []}, r, warm, None, T0)
    check("<b>H</b>" in h2 and "vorheizen 14:00–15:00 (1,0 kWh zu 20,0 ct)" in h2 and "0,14 €<small>1,8 kWh" in h2, "list and blocks show the same heating: %s" % h2[-900:])
    check(fahrplan.CSS.split(".tl-p{")[1] in open(os.path.join(ROOT, "webfrontend", "htmlauth", "ui.css"), encoding="utf-8").read(), "same look in the plugin and in the app page")
    dark = fahrplan.overview(_hours([10] * 20), {"zeiten": []}, [], [{"name": "B", "h": {}, "pegel": [], "info": "", "kurz": "70 %"}], None, T0)
    check("Sonne" not in dark and "Nichts geplant: B (70 %)" in dark, "no sunshine, nothing planned")


def test_costs():
    now = datetime(2026, 12, 9, 22, 30).timestamp()
    t0 = int(datetime(2026, 12, 9, 22).timestamp())
    hs = [{"ts": t0 + i * 3600, "part": 0.5 if not i else 1.0, "bezug": 20.0 if i < 14 else 40.0, "lieferung": 5.0, "pv": 6.0 if i == 14 else 0.0, "load": 1.0} for i in range(26)]
    lanes = [{"name": "Auto", "art": 3, "h": {t0 + 3600: (4.0, 1), t0 + 14 * 3600: (3.0, 2)}, "pegel": [], "info": "", "kurz": ""},
             {"name": "Warmwasser", "art": 2, "h": {t0 + 3600: (1.0, 1)}, "sonst": {h["ts"]: 0.2 for h in hs}, "pegel": [], "info": "", "kurz": ""},
             {"name": "Akku", "art": 5, "h": {t0 + 15 * 3600: (3.0, 3)}, "pegel": [], "info": "", "kurz": ""}]
    b = kosten.per_hour(hs, lanes)
    check(abs(b[t0]["kosten"] - 0.08) < 1e-9, "running hour counts partly, hot water is not counted twice: %s" % b[t0])
    m = b[t0 + 3600]
    check(abs(m["bezug"] - 5.8) < 1e-9 and abs(m["kosten"] - 1.16) < 1e-9 and abs(sum(m["teile"].values()) - m["kosten"]) < 1e-9 and abs(m["teile"][(3, "Auto")] - 0.8) < 1e-9, "devices share the cost: %s" % m)
    sun = b[t0 + 14 * 3600]
    check(sun["kosten"] == 0 and abs(sun["lieferung"] - 2.2) < 1e-9 and abs(sun["erloes"] - 0.11) < 1e-9 and b[t0 + 15 * 3600]["kosten"] == 0, "sun and battery cost nothing: %s" % sun)
    v = kosten.expected(b, {"kosten_heute_eur": 3.0, "erloes_heute": 0.5}, now)
    check(v["kosten_erwartet_heute_eur"] == round(3.08 + 1.16, 2) and v["erloes_erwartet_heute_eur"] == 0.5 and abs(v["kosten_erwartet_morgen_eur"] - round(12 * 0.16 + 10 * 0.32, 2)) < 0.011, "today and tomorrow: %s" % v)
    short = kosten.expected({ts: x for ts, x in b.items() if ts < t0 + 9 * 3600}, {}, now)
    check(short == {}, "no guess without prices or without a measured part: %s" % short)
    book = {}
    early = datetime(2026, 12, 10, 0, 5).timestamp()
    check(not kosten.remember(book, v, now) and kosten.remember(book, v, early) and not kosten.remember(book, v, early) and list(book) == ["2026-12-10"], "one forecast in the morning")
    old = [dict(h, echt=(h["bezug"], h["lieferung"]), bezug=1000.0) for h in hs]
    check(abs(kosten.total(kosten.per_hour(old, lanes), "kosten") - kosten.total(b, "kosten")) < 1e-9, "real prices in the mode for self-sufficiency")
    html = fahrplan.overview(hs, {"zeiten": []}, [{"name": "Auto laden", "zeit": "23:00–00:00", "jetzt": 0, "kwh": 7.0, "ct": 20.0}], lanes, None, now)
    got = [float(x.replace(",", ".")) for x in re.findall(r"<div>(?:<b>)?([\d,]+) €", html)]
    check("Netzbezug gesamt" in html and "Einspeisung 2,2 kWh bringt 0,11 €" in html and "Netzbezug 5,8 kWh kostet 1,16 €" in html and "Auto: 4,0 kW, 0,80 €" in html, "costs of an hour: %s" % html[-2500:])
    check(abs(kosten.total(b, "kosten") - float(re.search(r"<b>([\d,]+) €</b>", html).group(1).replace(",", "."))) < 0.006 and len(got) >= 3, "sum of the list: %s" % got)
    check('class="g"' not in html and "Grenze" not in html, "no limit set")
    for lim, line in ((10.0, True), (5.5, True), (60.0, False)):
        h = fahrplan.overview(hs, {"zeiten": []}, [], lanes, None, now, lim)
        at = re.search(r'class="g" style="bottom:([\d.]+)%', h)
        ax = [(float(a), float(b.replace(",", "."))) for a, b in re.findall(r'<b style="bottom:([\d.]+)%">([\d,]+)</b>', h)]
        check(bool(at) == line and "von höchstens" in h and "Leistungsgrenze" in h and 4 <= len(ax) <= 7, "limit %s: %s" % (lim, ax))
        check(not line or (abs(float(at.group(1)) / lim - ax[1][0] / ax[1][1]) < 0.02 and float(at.group(1)) < 95), "line fits the axis: %s %s" % (lim, at and at.group(1)))
        check(max(float(b) + float(k) for b, k in re.findall(r'class="b [^"]*" style="[^"]*bottom:([\d.]+)%;height:([\d.]+)%', h)) <= 100, "blocks stay inside")
    tot = {"2026-12-0%d" % d: {"kosten": d / 1.0, "erloes": -0.2 if d == 8 else 0.1, "bezug": 5.0 * d, "lieferung": 1.0, "netz_anteil": 0.4 if d == 6 else 1.0} for d in range(5, 10)}
    rows = kosten.days(tot, {"2026-12-08": {"eur": 7.5, "kwh": None}}, date(2026, 12, 9))
    check([r["tag"][-1] for r in rows] == ["5", "7", "8"] and rows[-1]["plan"] == 7.5, "complete days only: %s" % rows)
    check(kosten.since(tot, date(2026, 12, 9)) == "5.12." and kosten.since({"2026-12-01": {"kosten": 1}}, date(2026, 12, 9)) == "" == kosten.since(tot, date(2027, 1, 2)), "counted since")
    svg = charts.cost_chart(rows)
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)
    check("8.12.: 8,00 €\nNetzbezug 40,0 kWh, im Schnitt 20,0 ct" in svg and "am Morgen erwartet: 7,50 €" in svg and charts.cost_chart([]) == "" and not re.search(r'height="-', svg), "cost per day: %s" % svg[-900:])
    page_ = page.cost_card(dict(v, kosten_heute_eur=3.0))
    check("heute erwartet" in page_ and "4,24" in page_ and page.cost_card({}) == "", "card: %s" % page_)
    prof = {"2026-12-0%d" % d: [0.1 * d] * 24 for d in range(1, 5)}
    check(abs(solarweb.usual_water(prof, date(2026, 12, 4))[3] - 0.2) < 1e-9 and solarweb.usual_water({}, date(2026, 12, 4)) is None, "usual hot water")


def test_savings():
    prices_ = {int(datetime(2026, 12, 8, h).timestamp()): (10.0 if h < 12 else 30.0, 5.0) for h in range(24)}
    load = [1.0] * 24
    load[2], load[13] = 11.0, 5.0
    day = {"load": load, "bezug": [x if h != 13 else 0.0 for h, x in enumerate(load)], "lieferung": [0.0] * 24, "netz_n": 288, "n": 288,
           "geraete": {"autos": {"h": [10.0 if h == 2 else 4.0 if h == 13 else 0.0 for h in range(24)], "n": 288}, "wwpower": {"h": [0.0] * 24, "n": 288}}}
    m = kosten.measured(day, "2026-12-08", prices_)
    check(m == {"autos": {"kwh": 14.0, "eur": 1.0, "spart": 1.8}}, "cheap hours and own sunshine save against the mean price: %s" % m)
    check(kosten.measured(day, "2026-12-08", {}) == {} and kosten.measured(dict(day, netz_n=0), "2026-12-08", prices_) == {}, "no prices or no meter, no claim")
    t = meter.totals(dict(day, pv=[0.0] * 24), "2026-12-08", prices_)
    v = meter.stats({"2026-12-08": t, "2026-12-07": dict(t)}, None, date(2026, 12, 8))
    check(v["ersparnis_heute_eur"] == 1.8 and v["ersparnis_monat_eur"] == 3.6, "sums: %s" % v)
    mo = kosten.month({"2026-12-08": t, "2026-11-30": t}, date(2026, 12, 9), {"autos": "Autos"})
    check(mo == {"zeilen": [{"name": "Autos", "kwh": 14.0, "eur": 1.0, "spart": 1.8}], "seit": "8.12."} and kosten.month({}, date(2026, 12, 9), {}) is None, "month: %s" % mo)
    hs = _hours([40, 40, 40, 10, 10, 10], [0] * 5 + [6])
    ts = [h["ts"] for h in hs]
    lanes = [{"name": "Auto", "art": 3, "h": {ts[3]: (10.0, 1), ts[4]: (10.0, 1)}}, {"name": "Warmwasser", "art": 2, "h": {ts[5]: (2.0, 2)}, "sonst": {t: 0.5 for t in ts}}, {"name": "Heizung", "art": 1, "h": {ts[0]: (1.0, 1)}}]
    s = kosten.against_now(hs, lanes, 10.0)
    check(s["Auto"] == 6.0 and s["Warmwasser"] == round(2.0 / 6 * (1.2 + 0.2 + 0.05) - 0.1, 2) and "Heizung" not in s, "against starting at once: %s" % s)
    both = kosten.against_now(hs, [dict(lanes[0], name=n) for n in "AB"], 10.0, 11.0)
    check(both == {"A": 6.0, "B": 6.0} or both["A"] == 6.0 and both["B"] < 6.0, "two cars share the limit when both start at once: %s" % both)
    now = datetime(2026, 12, 9, 22, 0).timestamp()
    bk = {int(now): {"bezug": 1.0, "kosten": 0.2, "erloes": 0, "lieferung": 0, "pv": 0.0, "teile": {}, "kwh": {(0, "Haus"): 1.0, (3, "Auto"): 2.0, (1, "WP"): 0.5}}}
    val = {"verbrauch_heute_kwh": 40.0, "autos_heute_kwh": 18.0, "wp1_heute_kwh": 10.0, "produktion_heute": 2.0, "bezug_heute_kwh": 39.0, "kosten_erwartet_heute_eur": 8.0}
    b = kosten.balance(bk, val, now)
    check(b == {"autos": 20.0, "heiz": 10.5, "haus": 13.0, "pv": 2.0}, "day so far and the rest: %s" % b)
    first = {"2026-12-09": {"eur": 5.0, "kwh": {"autos": 8.0, "heiz": 10.0, "haus": 14.0, "pv": 6.0}}}
    v, tip = kosten.warning(first, b, val, bk, now)
    check(v["kosten_warnung"] == 1 and "8,00 € statt 5,00 €" in tip["text"] and "Autos laden: 12,0 kWh mehr (rund 2,40 €), Sonne: 4,0 kWh weniger (rund 0,80 €)" in tip["text"], "why: %s" % tip)
    check(kosten.warning(first, b, dict(val, kosten_erwartet_heute_eur=5.9), bk, now)[1] is None and kosten.warning({}, b, val, bk, now)[0]["kosten_warnung"] == 0, "small differences and days without forecast stay quiet")
    check("nicht eindeutig" in kosten.warning({"2026-12-09": {"eur": 5.0, "kwh": None}}, None, val, bk, now)[1]["text"], "honest without a cause")


def test_first_things_first():
    tips = [{"titel": "TIPP", "text": "x", "aktiv": True}, {"titel": "ZU TEUER", "text": "x", "aktiv": True, "art": "warnung"}, {"titel": "LANGSAM", "text": "x", "aktiv": True, "art": "warnung", "ruhig": True}]
    h = page.render({"daten_ok": 1, "kosten_erwartet_heute_eur": 7.12, "kosten_erwartet_morgen_eur": 11.7}, AT, AT, tips=tips, pics={"fluss": "<svg></svg>", "ersparnis": charts.saving_table({"seit": "1.12.", "zeilen": [{"name": "A<b>", "kwh": 5.0, "eur": 1.0, "spart": 0.5}]})})
    check("Strom heute rund 7,12" in h and "morgen 11,70" in h, "costs in the headline")
    check(h.index("ZU TEUER") < h.index("Energiefluss") < h.index("Stromkosten</h2>") < h.index("TIPP") and h.index("TIPP") < h.index("LANGSAM") and h.count("ZU TEUER") == 1, "urgent warnings on top, once")
    check("A&lt;b&gt;" in h and "0,50 €" in h and charts.saving_table(None) == "", "saving table")
    check('data-at="' in charts.bill_chart([{"monat": "2026-%02d" % m, "name": "M", "summe": 50.0, "erloes": 1.0, "gemessen": 0} for m in (1, 2, 3)], "2026-02"), "bill starts at this month")


def test_peak():
    n, day = D(2026, 12, 16, 0).timestamp(), date(2026, 12, 16)
    cfg = dict(advisor.DEFAULTS, **peak.DEFAULTS)
    check(abs(peak.saving(8, 5, {"leistung_eur_kw": 2}, 20) - 7.2) < 1e-6 and peak.saving(4, 5, {"leistung_eur_kw": 2}, 20) == 0 and peak.saving(8, 5, None, 20) == 0, "saving of the power price")
    seen = peak.house({"2026-12-10": {"load": [1.0] * 10 + [5.0, 12.0, 6.0] + [1.0] * 8 + [4.0, 1.0, 1.0], "n": 288}}, day)[0]
    check(max(seen[:20]) <= 2.0 and seen[21] == 4.0, "charging without a meter is left out, also its first and last hour: %s" % seen)
    # flat price: normal operation would empty the battery before the peak
    def rows(top=6.0, price=30):
        r = _hours([price] * 15)
        for h in r:
            h["spitze"] = h["load"]
        r[12].update(load=4.0, spitze=top)
        return r
    base = advisor.compute(rows(), 40, 12.5, {}, {}, cfg, n)
    v, tips, p = advisor.compute(rows(), 40, 12.5, {}, {}, cfg, n, shave={"kw": 3.0, "fest": True})
    check(base[0]["speicher_modus"] == 0 and "ps" not in base[2], "without peak shaving nothing changes")
    ps = p["ps"]
    check(abs(ps["bedarf"] - 1.0) < 1e-6 and ps["fehlt"] < 0.01 and abs(ps["reserve"] - 1.0) < 1e-6 and ps["kw"] == 3.0, "energy kept for the peak: %s" % ps)
    check(p["last_kw"][rows()[12]["ts"]] == 3.0 and base[2]["last_kw"][rows()[12]["ts"]] == 6.0, "peak in the plan cut")
    check(v["speicher_vorteil_ct"] < 50, "penalty is not shown as money: %s" % v["speicher_vorteil_ct"])
    check(any(t["art"] == "peak" and "mit Speicher höchstens 3,0 kW" in t["text"] for t in tips), "tip: %s" % tips)
    # empty battery: charged before, or honest when that is not allowed
    p = advisor.compute(rows(), 20, 12.5, {}, {}, cfg, n, shave={"kw": 3.0, "fest": True})[2]
    check(p["ps"]["fehlt"] < 0.01 and max(p["last_kw"].values()) <= 3.0 + 1e-6, "charged in time and below the limit: %s" % p["last_kw"])
    v, tips, p = advisor.compute(rows(), 20, 12.5, {}, {}, dict(cfg, battery_grid_charge=False), n, shave={"kw": 3.0, "fest": True})
    check(p["ps"]["fehlt"] > 0.9 and p["last_kw"][rows()[12]["ts"]] == 6.0 and any("fehlen" in t["text"] for t in tips), "not covered -> the peak stays: %s" % p["ps"])
    check("ps" not in advisor.compute(rows(), None, 12.5, {}, {}, cfg, n, shave={"kw": 3.0, "fest": True})[2], "no level -> no peak shaving")
    p = advisor.compute(rows(9.0), 60, 12.5, {}, {}, cfg, n, shave={"kw": 3.0, "fest": True})[2]
    check(p["last_kw"][rows()[12]["ts"]] == 4.0, "more than the battery can deliver: %s" % p["last_kw"])
    # cars keep below a fixed limit
    p = advisor.compute(rows(), 60, 12.5, {"auto1_bedarf_kwh": 6.0}, {1: "A"}, cfg, n, shave={"kw": 3.0, "fest": True})[2]
    check(max(p["auto_kw"].values()) <= 2.0 + 1e-6 and max(p["last_kw"].values()) <= 3.0 + 1e-6, "cars below the limit: %s" % p["auto_kw"])
    # the limit of the month: cars wait when they have enough and the peak costs money
    want = lambda soc, billed, cfg_n=n, **more: advisor.compute(rows(), 60, 12.5, {"auto1_bedarf_kwh": 30.0, "soc_auto1_proz": soc}, {1: "A"}, dict(cfg, **more), cfg_n, 11, 500.0, None, billed, shave={"kw": 3.0, "fest": False})  # noqa: E731
    v, tips, p = want(60, True)
    check(max(p["last_kw"].values()) <= 3.0 + 1e-6 and p["ps"]["kw"] == 3.0 and any("nächsten Nächten" in t["text"] for t in tips), "charged over several nights: %s" % p["auto_kw"])
    check(want(20, True, car1_min_soc=70)[2]["ps"]["kw"] > 3.5 and want(60, False)[2]["ps"]["kw"] > 3.5, "empty car or no power price: the car comes first")
    check("statt 3,0 kW, damit die Autos" in peak.live(cfg, {}, {"ps": want(20, False)[2]["ps"]}, 12.5)["ps_text"], "explained")
    # every car its own minimum level and departure
    a, b, c = want(60, True)[0], want(60, True, car1_min_soc=75)[0], want(60, True, car1_min_soc=100)[0]
    check(a["auto1_abfahrt_proz"] < 74 and b["auto1_abfahrt_proz"] >= 75 and c["auto1_abfahrt_proz"] == 80, "minimum level is reached by the departure: %s %s %s" % (a["auto1_abfahrt_proz"], b["auto1_abfahrt_proz"], c["auto1_abfahrt_proz"]))
    late = want(60, True, car1_ready="11:00")
    check(late[0]["auto1_abfahrt"] == "11:00" and late[0]["auto1_abfahrt_proz"] > a["auto1_abfahrt_proz"] and a["auto1_abfahrt"] == "07:00", "later departure, more hours: %s" % late[0]["auto1_abfahrt_proz"])
    two = advisor.compute(rows(), None, None, {"auto1_bedarf_kwh": 10.0, "auto2_bedarf_kwh": 10.0}, {1: "A", 2: "B"}, dict(cfg, car1_ready="03:00", car2_ready="09:00", car_kw=3), n)[2]
    check(max(two["auto_h"][1]) < n + 3 * 3600 and two["fertig"][2] - two["fertig"][1] == 6 * 3600, "two departures: %s" % two["auto_h"])
    # weekend, public holidays and "Morgen voll"
    at = lambda *x: D(*x).timestamp()  # noqa: E731
    we = {"car_ready": "07:00", "car_ready_we": "09:30", "car2_ready": "06:00", "car2_ready_we": "11:00"}
    dep = lambda i, *x, **k: D.fromtimestamp(vehicles.departure(dict(we, **k), i, at(*x))).strftime("%d %H:%M")  # noqa: E731
    check([dep(1, 2027, 1, 15, 5, 0), dep(1, 2027, 1, 15, 20, 0), dep(2, 2027, 1, 15, 20, 0), dep(1, 2027, 1, 17, 20, 0), dep(2, 2027, 1, 17, 20, 0)] == ["15 07:00", "16 09:30", "16 11:00", "18 07:00", "18 06:00"], "own times at the weekend")
    check(dep(1, 2027, 1, 5, 20, 0) == "06 09:30" and dep(1, 2027, 1, 15, 20, 0, car_ready_we="") == "16 07:00" and dep(2, 2027, 1, 15, 20, 0, car2_ready_we="") == "16 09:30", "public holiday, empty = as on workdays")
    press = {"1": at(2027, 1, 14, 20, 0)}
    check(vehicles.full(press, we, at(2027, 1, 15, 6, 30)) == {1: at(2027, 1, 15, 7, 0)} and vehicles.full(press, we, at(2027, 1, 15, 7, 1)) == {} and vehicles.full(None, we, n) == {}, "counts for one departure, also in its last hour")
    on = dict(cfg, _voll={1: n + 9 * 3600})
    v = vehicles.compute({"soc1": {"v": 60, "ts": n}}, {}, on, n)[0]
    check(v["auto1_ziel_proz"] == 100 and v["auto1_voll"] == 1 and vehicles.min_soc(on, 1) == 100 and vehicles.departure(on, 1, n + 8.5 * 3600) == n + 9 * 3600, "full means 100 percent: %s" % v)
    check(vehicles.compute({"soc1": {"v": 60, "ts": n}, "ziel1": {"v": 80, "ts": n}}, {}, on, n)[0]["auto1_ziel_proz"] == 80, "the limit set in the car stays")
    text = page.departures(dict(v, auto1_ziel_proz=80), {"car1_name": "A<b>"})[0]["text"]
    check("auf 80 % geladen. Mehr" in text and "A&lt;b&gt;" in page.recommend_card(dict(v, laden_empfehlung=0), {"car1_name": "A<b>"}) and 'aria-pressed="true"' in page.recommend_card(dict(v, laden_empfehlung=0)), "button and hint: " + text)
    fix = {"recommend_enabled": True, "recommend_price_mode": "fix", "recommend_price_ct": 5}
    vals = {"gesamt_ct": 20.0, "soc_auto1_proz": 60, "auto1_ziel_proz": 100, "auto1_laden_jetzt": 1}
    check(recommend.compute(vals, fix)["laden_jetzt"] == 0 and recommend.compute(vals, dict(fix, _voll={1: 1}))["laden_jetzt"] == 1 and recommend.compute(vals, dict(fix, _voll={1: 1}, betriebsmodus="autarkie"))["laden_jetzt"] == 1, "full car follows its plan")
    p = advisor.plan_car(rows(), 4.0, 3.0, n + 7 * 3600, 9.0, {n: 2.0}, own={n: 2.0})[0]
    check(p[n] <= 1.0 + 1e-6, "never more than the wallbox can: %s" % p)
    check(vehicles.min_soc({"autarkie_min_soc": 40, "car2_min_soc": 60}, 1) == 40 and vehicles.min_soc({"autarkie_min_soc": 40, "car2_min_soc": 60}, 2) == 60, "common value unless set")
    # live
    plan = lambda **k: {"ps": dict({"kw": 3.0, "fest": True, "bedarf": 1.0, "reserve": 1.0, "text": "", "teuer": "", "teuer_jetzt": False}, **k)}  # noqa: E731
    now = {"daten_ok": 1, "batterie_soc": 60, "bezug_w": 4000, "einspeisung_w": 0, "batterie_w": -1000, "speicher_modus": 0}
    q = plan()
    v = peak.live(cfg, now, q, 12.5)
    check((v["ps_modus"], v["ps_entladen_kw"], v["ps_reserve_proz"]) == (2, 2.0, 28), "peak now, own delivery counted: %s" % v)
    e = steuerung.compute(cfg, dict(now, **v), 11, dict(q, modus=1, ziel_soc=60), None, None, T0)
    check(e["em_min_soc_proz"] == 20 and "Leistungsspitze" in e["em_grund"], "peak releases the battery: %s" % e)
    v = peak.live(cfg, dict(now, autos_kw=4.5), plan(), 12.5)
    check(v["ps_entladen_kw"] == 0.5 and "Autos drosseln" in v["ps_text"], "battery does not fill the cars: %s" % v)
    low, q = dict(now, bezug_w=1000, batterie_w=0, batterie_soc=27), plan()
    v = peak.live(cfg, low, q, 12.5)
    e = steuerung.compute(cfg, dict(low, **v), 11, dict(q, modus=0), None, None, T0)
    check((v["ps_modus"], v["ps_entladen_kw"], e["em_min_soc_proz"]) == (1, 0, 27), "reserve held, never charged for it: %s %s" % (v, e))
    v = peak.live(cfg, dict(now, bezug_w=1500, batterie_w=0), plan(teuer_jetzt=True, reserve=0.0), 12.5)
    check((v["ps_modus"], v["ps_entladen_kw"]) == (3, 1.5), "dear hour: %s" % v)
    v = peak.live(cfg, dict(now, batterie_soc=20, batterie_w=0), plan(), 12.5)
    check(v["ps_modus"] != 2 and "4,0 kW über der Grenze von 3,0 kW, der Speicher ist leer" in v["ps_text"], "empty battery cannot help: %s" % v)
    check(peak.live(cfg, dict(now, daten_ok=0), plan(), 12.5)["ps_entladen_kw"] == 0 and "ps_grenze_kw" not in peak.live(cfg, now, {}, 12.5), "stale data or no plan")
    defs = {d[0] for d in peak.VALUES}
    check(set(v) <= defs and "Peak Shaving" in page.storage_card(dict(v, ps_ersparnis_monat_eur=4.2)), "values are defined and shown")


def test_peak_month():
    day = date(2026, 12, 16)
    quiet = lambda top=1.0, heat=0.0, sun=0.0, car=0.0: {"rest": [1.0] * 18 + [top] + [1.0] * 5, "heiz": [heat / 24] * 24, "pv": [0.0] * 10 + [sun / 4] * 4 + [0.0] * 10, "auto": car, "art": "ein Tag wie der x", "temp": 0.0}  # noqa: E731
    low = lambda days, usable=10, kw=5, **k: round(peakmonat.lowest(days, usable, kw, 1.0, **k)[0], 1)  # noqa: E731
    check(low([quiet(6.0)] * 5) < 2.0, "charged from the grid below the limit: %s" % low([quiet(6.0)] * 5))
    check(low([quiet(6.0)] * 5, kw=2) == 4.0, "power of the battery")
    check(low([quiet(6.0)] * 5, usable=1) == 5.0, "size of the battery: %s" % low([quiet(6.0)] * 5, usable=1))
    check(low([quiet(2.0)] * 20 + [quiet(9.0)]) == 4.0, "one day decides the month")
    # mode of operation: only sunshine
    check(low([quiet(6.0)] * 5, grid=False) > 5.5 and low([quiet(6.0, sun=60.0)] * 5, grid=False) < 3.0, "self-sufficiency depends on the sun: %s" % low([quiet(6.0)] * 5, grid=False))
    check(low([quiet(6.0, heat=48.0)] * 5) > low([quiet(6.0)] * 5) + 1.5, "heating raises the limit")
    check(low([quiet(6.0, car=30.0)] * 5, cars=True) > low([quiet(6.0)] * 5, cars=True) + 0.5, "cars need power at night")
    check(low([quiet(1.0, heat=0)] * 3 + [dict(quiet(1.0), heiz=[0.0] * 18 + [4.0] + [0.0] * 5)] * 3, usable=0.5, shift=True) < 4.0, "short pause of the heating")
    check(abs(sum(peakmonat.heat_day([1.0, 0.0] * 12, 30, 2.0)) - 30) < 1e-6 and max(peakmonat.heat_day([1.0, 0.0] * 12, 30, 2.0)) <= 2 and sum(peakmonat.heat_day([1.0, 0.0] * 12, 6, 2.0)) == 6, "heating profile")
    check(1.0 < peakmonat.sun(date(2026, 1, 25)) / peakmonat.sun(date(2026, 12, 21)) < 1.5 and peakmonat.sun(date(2026, 6, 21)) > 3 * peakmonat.sun(date(2026, 12, 21)), "sun")
    heavy = [quiet(1.0, car=40.0 if i % 4 == 0 else 0.0) for i in range(12)]
    check(low(heavy, cars=True, window=1) > low(heavy, cars=True, window=4) + 1 and low(heavy, cars=True, window=2, bis=5) > low(heavy, cars=True, window=2, bis=9), "waiting cars and a late departure lower the peak")
    check(low([dict(d, frei=True) for d in heavy], cars=True, window=2, bis=(5, 9)) == low(heavy, cars=True, window=2, bis=9) and low(heavy, cars=True, window=2, bis=(5, 9)) == low(heavy, cars=True, window=2, bis=5), "own hours on free days")
    c = peakmonat.climate({"%d-01-%02d" % (y, d): float(d % 10) - (y - 2024) for y in (2024, 2025) for d in range(1, 32)})
    check(c["01"][1] == -0.5, "usual coldest day: %s" % c)
    # whole computation
    days = {"2026-12-%02d" % i: {"load": [1.5] * 17 + [6.0, 12.0] + [1.5] * 5, "pv": [0.0] * 24, "n": 288, "geraete": {"autos": {"n": 288, "h": [0.0] * 18 + [10.5] + [0.0] * 5}}} for i in range(1, 16)}
    heat = {d: [0.5] * 24 for d in days}
    curve, temps = {"k": 1.0, "g": 15.0, "b": 0.0}, {d: 3.0 for d in days}
    clima = {"12": [3.0, -2.0], "01": [-2.0, -12.0], "02": [8.0, 3.0]}
    args = (days, heat, temps, curve, clima, {}, None, 10, 5, 1.0, 3.0, day)
    r = peakmonat.compute(*args)
    check([x["monat"] for x in r] == ["2026-12", "2027-01", "2027-02"] and r[1]["kw"] > r[0]["kw"] > r[2]["kw"], "every month its own limit, higher when cold: %s" % r)
    check(r[1]["andere"] > r[1]["kw"] and peakmonat.compute(*args, grid=False)[1]["kw"] == r[1]["andere"], "both modes compared: %s" % r[1])
    check(peakmonat.compute({}, heat, temps, curve, clima, {}, None, 10, 5, 1.0, 3.0, day) == [] and peakmonat.compute(*args[:7], 0, *args[8:]) == [], "learning or no battery")
    ahead = {"2026-12-%02d" % i: -20.0 for i in range(16, 20)}
    f = peakmonat.compute(*args[:5], ahead, *args[6:])
    check(f[0]["kw"] > r[0]["kw"] and f[0]["haus"] > r[0]["haus"] and f[0]["temp"] == -20 and f[1]["kw"] == r[1]["kw"], "cold forecast counts for this month: %s" % f[0])
    check(peakmonat.compute(*args[:5], {}, [5.0] * 48, *args[7:]) != [], "forecast of the sun without temperatures")
    m = [dict(x, ziel=x["kw"], eur=2.5, eur_andere=1.0) for x in r]
    t = peakmonat.explain(m, "kosten")
    check("Jänner 2027" in t and "Max. Autarkie" in t and "kostet 1,50 €" in t, "explained: %s" % t)
    check("nächste Monat" in peakmonat.explain([dict(m[0], ziel=9.0)] + m[1:], "kosten"), "peak already reached")
    check(peakmonat.table(m, "<x>").count("<tr>") == 4 and "&lt;x&gt;" in peakmonat.table(m, "<x>"), "table")
    book, tot = {}, {}
    for i in range(1, 6):
        tot["2026-12-%02d" % i] = {"spitze": [4.0 if i < 4 else 7.0, "18:00"]}
        share = peakmonat.note(book, date(2026, 12, i), 4.0, tot)
    check(share == 75 and book["monate"] == {"2026-12": 4.0}, "kept on 3 of 4 days: %s" % share)
    # self-sufficiency keeps what the next peak needs
    h = [dict(x, muss=2.0 if i == 10 else 0.0) for i, x in enumerate(_hours([30] * 12))]
    a, b = advisor.normal_run(h, 5, 10, 5), advisor.normal_run(h, 5, 10, 5, True)
    check(a[10]["discharge"] == 0 and b[10]["discharge"] == 1.0 and b[4]["discharge"] == 0, "reserve kept: %s" % [x["discharge"] for x in b])


def test_all_in():
    rows = [{"ts": T0 + 3600 * i, "bezug": x, "netz": 8.148, "abgaben": 0.864, "lieferung": 5.0} for i, x in enumerate((21.62, 20.0))]
    check(prices.parts(rows[:1]) == "Energie 12,6 + Netz 8,1 + Abgaben 0,9 ct" and prices.parts([{"bezug": 3}]) == "" and prices.parts([]) == "", "parts add up: %s" % prices.parts(rows[:1]))
    hs = [dict(h, netz=8.148, abgaben=0.864) for h in _hours([21.62] * 24)]
    lanes = [{"name": "Auto", "art": 3, "h": {hs[1]["ts"]: (4.0, 1)}, "pegel": [], "info": "", "kurz": ""}]
    h = fahrplan.overview(hs, {"zeiten": []}, [], lanes, None, hs[0]["ts"], fixed=0.5)
    check("Jetzt 21,6 ct = Energie 12,6 + Netz 8,1 + Abgaben 0,9." in h and "21,6 ct all-in\nEnergie 12,6" in h and "ohne Grundgebühr" not in h, "all-in named: %s" % h[-1500:])
    cost, fix, both = (float(re.search(n + r"</b><small>[^<]*</small></div><div>(?:<b>)?([\d,]+) €", h).group(1).replace(",", ".")) for n in ("Netzbezug gesamt", "Grundgebühren", "Kosten all-in"))
    check(fix == 0.5 and abs(cost + fix - both) < 0.001, "basic charges for 24 hours: %s" % [cost, fix, both])
    check(solarweb.missing_fees({"bezug_aufschlag_ct": 0.0}).startswith("Aufschlag und Grundgebühr") and solarweb.missing_fees({"bezug_aufschlag_ct": 1.5, "grundgebuehr_eur": 2}) == "", "missing charges are named")
    check("LÜCKE" in fahrplan.overview(hs, {"zeiten": []}, [], lanes, None, hs[0]["ts"], gap="LÜCKE"), "and shown")
    check(re.search(r"LÜCKE</p><p[^>]*>Stunde antippen[^<]*Rot gestrichelt", fahrplan.overview(hs, {"zeiten": []}, [], lanes, None, hs[0]["ts"], 8.0, gap="LÜCKE")), "legend stays together")
    h = fahrplan.overview(_hours([20] * 24), {"zeiten": []}, [], lanes, None, T0)
    check("ohne Netzgebühren" in h and "all-in" not in h.lower(), "without grid prices nothing is called all-in")


def test_hints():
    def c(u, t, n, r="", e="", s="", z=None):
        return {"ms": "1", "u": u, "t": t, "n": n, "r": r, "e": e, "s": s, "z": z}
    ctl = [c("tank", "InfoOnlyAnalog", "Warmwasserspeicher", "Technik", "°"), c("pat", "ValueSelector", "Temp.Einstellung E-Patrone", "Technik", "°"), c("soll", "ValueSelector", "Temperatureinstellung WP", "Technik", "°"),
           c("strom", "Meter", "Warmwasser", e="kW", z=["2", 1.0]), c("waerme", "Meter", "Wärmemengenzähler Heißwasser", e="kW", z=["2", 1.0]), c("heizw", "Meter", "Wärmezähler", e="kW"), c("heiz", "Meter", "Heizung", e="kW"),
           c("netz", "Meter", "Netz", e="kW", s="bidirectional"), c("wb", "Wallbox2", "Garage", e="kW")]
    val = {"tank": {"": 58.7}, "pat": {"": 55.0}, "soll": {"": 60.0}, "strom": {"Ry": 2341.0, "Rly": 2664.0}, "waerme": {"Ry": 6005.0, "Rly": 6929.0}, "heizw": {"Ry": 60.0, "Rly": 0.0}, "heiz": {"Ry": 3271.0, "Rly": 3372.0},
           "netz": {"Ryc": 6323.0, "Rlyc": 5787.0, "Ryd": 17576.0, "Rlyd": 12017.0}, "wb": {"Tp": 11.0}, "ziel": {"": 80.0}}
    src = lambda u: {"typ": "baustein", "teile": [{"ms": "1", "uuid": u, "aus": "", "name": ""}]}  # noqa: E731
    cfg = dict(solarweb.DEFAULTS, quellen={"ww": src("tank"), "wwpower": src("strom"), "wp1": src("heiz")}, ww_min=45.0, ww_max=55.0, ww_cop=3.0, car_kw=11.0, recommend_soc_target=70.0, rechnung_bezug_kwh=6000.0, rechnung_lieferung_kwh=0.0)
    end = int(datetime(2026, 12, 25, 20).timestamp())
    run = lambda when=end, **x: {r["key"]: r["neu"] for r in abgleich.suggest(ctl, dict(cfg, **x), lambda b: val[b["u"]].items(), when)}  # noqa: E731
    check(run() == {"ww_max": 60, "ww_cop": 2.6, "rechnung_bezug_kwh": 6400, "rechnung_lieferung_kwh": 17900}, "values known to the Miniserver: %s" % run())
    check(run(int(datetime(2026, 5, 1).timestamp()))["rechnung_bezug_kwh"] == 5800, "early in the year: last year")
    check("ww_max" not in run(ww_max=60.0), "equal values are not proposed")
    val["tank"][""] = 45.0
    check("ww_max" not in run(), "set temperature the tank does not reach belongs to something else")

    def refuse(b):
        raise loxone.Denied("x")
    try:
        abgleich.suggest(ctl, cfg, refuse, end)
        check(False, "login refused")
    except loxone.Denied:
        check(True, "login refused: stop at once")


def test_efficiency():
    today = date(2026, 12, 25)
    days = lambda n, x: {(today - timedelta(days=i)).isoformat(): x for i in range(1, n + 1)}  # noqa: E731
    cfg = dict(solarweb.DEFAULTS, ww_cop=2.6, heiz_cop=4.0)
    run = lambda books, abw=None, **x: effizienz.compute(dict(cfg, **x), books, abw, today, {"ww": "W", "heiz": "H"})  # noqa: E731
    v, t = run({"ww_strom": days(40, 8.0), "ww_waerme": days(20, 6.0)})
    check(v["ww_cop_7t"] == 0.75 and v["effizienz_warnung"] == 1 and "42 kWh Wärme aus 56 kWh Strom" in t[0]["text"] and "nicht möglich" in t[0]["text"] and t[0]["art"] == "warnung", "less heat than electricity: %s" % t)
    v, t = run({"ww_strom": days(40, 8.0), "ww_waerme": days(20, 20.0)})
    check(v["ww_cop_7t"] == 2.5 and v["effizienz_warnung"] == 0 and v["effizienz_text"] == "" and not t, "usual efficiency")
    more = dict(days(40, 6.0), **days(7, 10.0))
    check(run({"ww_strom": more})[0]["effizienz_warnung"] == 1 and "6,0 kWh" in run({"ww_strom": more})[1][0]["text"], "without heat meter: against the weeks before")
    check(run({"ww_strom": days(40, 6.0)})[0]["effizienz_warnung"] == 0 and run({"ww_strom": days(7, 10.0)})[0]["effizienz_warnung"] == 0 and run({})[1] == [], "same as ever, too few days, nothing known")
    check(run({}, 30)[0]["effizienz_warnung"] == 2 and run({}, 18)[0]["effizienz_warnung"] == 0 and run({}, 30, heiz_enabled=False)[0]["effizienz_warnung"] == 0, "heating against the line")
    v, t = run({"heiz_strom": days(9, 20.0), "heiz_waerme": days(9, 40.0), "ww_strom": days(9, 8.0), "ww_waerme": days(9, 4.0)}, 40)
    check(v["heiz_cop_7t"] == 2.0 and v["effizienz_warnung"] == 3 and len(t) == 2, "both, one message each: %s" % t)
    check(run({"ww_strom": days(9, 8.0), "ww_waerme": days(3, 4.0)})[0].get("ww_cop_7t") is None, "too few days with both meters")
    part = lambda k, u: {k: {"typ": "baustein", "teile": [{"ms": "1", "uuid": u, "aus": "Pf", "name": ""}]}}  # noqa: E731
    now, asked = int(datetime(2026, 12, 25, 12).timestamp()), []

    def fetch(nr, uuid, since, until):
        asked.append(uuid)
        return {"2026-12-23": [0.5] * 24, "2026-12-24": [0.25] * 24, "2026-12-25": [1.0] * 24}
    c = dict(solarweb.DEFAULTS, quellen=dict(part("wwpower", "a"), **part("wwheat", "b")))
    got = solarweb.efficiency_days(c, {}, now, fetch)
    check(got["ww_strom"] == {"2026-12-23": 12.0, "2026-12-24": 6.0} and "heiz_waerme" not in got and asked == ["a", "b"], "days from the record of the meters: %s" % got)
    solarweb.efficiency_days(c, {}, now + 300, fetch)
    check(asked == ["a", "b"], "asked once a day")
    try:
        quellen.clean({"wwheat": {"typ": "mqtt", "adresse": "a/b"}})
        check(False, "heat meter by MQTT")
    except ValueError:
        check(True, "heat meter only with a record in Loxone")


def test_target_and_room():
    live = {"soc1": {"v": 60, "ts": AT}, "ziel1": {"v": 90, "ts": AT}, "soc2": {"v": 60, "ts": AT}, "ziel2": {"v": 0, "ts": AT}}
    v, _ = vehicles.compute(live, None, {"car1_kwh": 50, "car2_kwh": 50, "recommend_soc_target": 80}, AT)
    check((v["auto1_ziel_proz"], v["auto2_ziel_proz"]) == (90, 80) and abs(v["auto1_bedarf_kwh"] - v["auto2_bedarf_kwh"] * 1.5) < 0.1, "target of the car, else the setting: %s" % v)
    on = {"recommend_enabled": True, "recommend_price_ct": 20.0, "recommend_pv_surplus_w": 1400.0, "recommend_soc_target": 80.0}
    r = lambda ziel: recommend_level(dict({"gesamt_ct": 10.0, "soc_auto1_proz": 85, "auto1_zuhause": 1}, **ziel), on)  # noqa: E731
    check(r({}) == 0 and r({"auto1_ziel_proz": 90}) > 0, "charging signal follows the target of the car")
    raw, _, _ = loxone.read({"1": {}}, {"raum": {"teile": [{"ms": "1", "uuid": "a"}, {"ms": "1", "uuid": "b"}]}, "wp1": {"teile": [{"ms": "1", "uuid": "a"}, {"ms": "1", "uuid": "b"}]}}, lambda m, u: [("", 20.0 if u == "a" else 24.0)])
    check(raw == {"raum": 22.0, "wp1": 44.0}, "rooms: mean, power: sum")
    curve, even = {"k": 2.4, "g": 15.0, "b": 0.0, "n": 30, "abw": 1.0, "punkte": []}, {T0 + i * 3600: 5.0 for i in range(48)}
    cfg = dict(heizung.DEFAULTS, heiz_luft=False)
    run = lambda raum: heizung.compute(cfg, even, None, curve, {}, _hours([10] * 2 + [40] * 12), {}, T0, [], {}, None, 3.0, None, raum)  # noqa: E731
    pre = [run(x)[0]["heiz_vorheizen_kwh"] for x in (None, 21.0, 23.7, 24.5)]
    check(pre[0] == pre[1] > pre[2] > pre[3] == 0, "warm rooms: less preheating, then none: %s" % pre)
    v, t = run(24.5)
    check(v["heiz_modus"] != 2 and v["raum_temp"] == 24.5 and "24,5 °C" in t[0]["text"], "reason is named: %s" % t)
    b = lambda n, r="", e="°", t="InfoOnlyAnalog", z=None: {"ms": "1", "u": n + r, "n": n, "t": t, "e": e, "s": "", "r": r, "z": z}  # noqa: E731
    p = loxone.suggest([b("Temperatur", "Bad"), b("Temperatur", "Wohnzimmer"), b("Ziel-Ladezustand", "Wagen", "%"), b("Ladelimit", "Wagen", "%"), b("Wärmezähler", "", "kW", "Meter", ["2", 1]), b("Wärmemengenzähler Heißwasser", "", "kW", "Meter", ["2", 1])], {"car1_name": "Wagen", "car2_name": "Auto 2"})
    check({k: x["u"] for k, x in p.items()} == {"raum": "TemperaturWohnzimmer", "ziel1": "Ziel-LadezustandWagen", "wwheat": "Wärmemengenzähler Heißwasser"}, "proposals: %s" % p)


def recommend_level(values, cfg):
    import recommend
    return recommend.compute(values, cfg)["laden_empfehlung"]


def test_live():
    now, asked = int(time.time()), []
    part = lambda u, aus="": {"typ": "baustein", "faktor": 1.0, "teile": [{"ms": "1", "uuid": u, "aus": aus, "name": ""}]}  # noqa: E731
    keep = {k: getattr(solarweb, k) for k in ("load_config", "servers")}
    files = {f: solarweb.read_json(f) for f in (solarweb.BLOCKS, solarweb.VALUES, solarweb.NOW)}
    cfg = dict(solarweb.DEFAULTS, quellen={"grid": part("a"), "load": part("b"), "pv": part("c"), "raum": part("d")})
    solarweb.load_config, solarweb.servers = lambda: cfg, lambda: {"1": {}}
    now_kw = {"a": 1.0, "b": 1.5, "c": 0.5, "d": 21.0}

    def getter(ms, u):
        asked.append(u)
        return [("", now_kw[u])]

    def refuse(ms, u):
        raise loxone.Denied("nein")
    try:
        solarweb.write_json(solarweb.BLOCKS, {"ts": now - 50, "values": {k: {"v": 0.1, "ts": now - 50} for k in ("grid", "load", "pv")}})
        solarweb.write_json(solarweb.VALUES, {"ts": now - 200, "values": {}})
        solarweb.write_json(solarweb.NOW, {})
        r = solarweb.live_now(now, getter)
        check((r["values"]["netz_w"], r["values"]["verbrauch_w"], r["values"]["pv_w"], r["values"]["daten_ok"]) == (1000, 1500, 500, 1) and "<svg" in r["fluss"] and "Energiefluss" in r["app"] and r["ts"] == now - 200, "live values: %s" % r["values"])
        check(sorted(asked) == ["a", "b", "c"], "only the blocks of the energy flow are read: %s" % asked)
        now_kw["a"] = 3.0
        check(solarweb.live_now(now + 3, getter)["values"]["netz_w"] == 1000 and len(asked) == 3, "several viewers share one reading")
        check(solarweb.live_now(now + 10, getter)["values"]["netz_w"] == 3000, "new value after ten seconds")
        r = solarweb.live_now(now + 20, refuse)
        check(r["fehler"] and solarweb.read_json(solarweb.BLOCKS)["pause"] > now + 20, "refused login: pause")
        n = len(asked)
        solarweb.live_now(now + 40, getter)
        check(len(asked) == n, "nothing is asked during the pause")
    finally:
        for k, x in keep.items():
            setattr(solarweb, k, x)
        for f, x in files.items():
            if x is None:
                os.remove(f)
            else:
                solarweb.write_json(f, x)


def test_household():
    now = int(datetime(2026, 12, 25, 9).timestamp())
    c = dict(solarweb.DEFAULTS, quellen={"waschen": {"typ": "baustein", "teile": [{"ms": "1", "uuid": u, "aus": "Pf", "name": ""} for u in "ab"]}})
    rec = {(date(2026, 12, 25) - timedelta(days=i)).isoformat(): [0.0] * 6 + [1.5] + [0.0] * 17 for i in range(1, 40)}
    check(solarweb.household(solarweb.DEFAULTS, {}, now) is None, "not set up")
    check(solarweb.household(c, {}, now, lambda *a: rec) == 3.0, "both meters together, mean of four weeks")
    os.remove(solarweb.HOUSEHOLD)
    check(solarweb.household(c, {}, now, lambda *a: {k: rec[k] for k in sorted(rec)[-3:]}) is None, "too few days")
    os.remove(solarweb.HOUSEHOLD)
    b = lambda n, e="kW": {"ms": "1", "u": n, "n": n, "t": "Meter", "e": e, "s": "", "r": "", "z": None}  # noqa: E731
    p = loxone.suggest([b("Waschmaschine"), b("Netz"), b("Trockner"), b("Geschirrspüler KG")], {})["waschen"]
    check([x["u"] for x in p["teile"]] == ["Waschmaschine", "Trockner", "Geschirrspüler KG"] and p["u"] == "Waschmaschine" and p["aus"] == "Pf", "all of these meters are proposed: %s" % p)
    t0 = int(datetime(2026, 12, 25).timestamp())
    hs = [{"ts": t0 + i * 3600, "part": 1.0, "bezug": 20.0, "lieferung": 5.0, "pv": 0.0, "load": 1.0} for i in range(24)]
    plan = {"zeiten": [("Geräte einschalten", [t0 + 12 * 3600, t0 + 13 * 3600], {"ct": 18.0})]}
    la = fahrplan.build(hs, plan, {}, solarweb.DEFAULTS, {}, "S", None, [], t0, 2.8)
    st = {a: kw for a, _, kw in fahrplan.layers(hs, la)}
    check(abs(st[6][t0 + 12 * 3600] - 1.4) < 1e-6 and abs(sum(st[0].values()) + sum(st[6].values()) - 24) < 1e-6 and st[0][t0] == 1.0, "usual amount moves into the window, the sum stays: %s" % st)
    h = fahrplan.overview(hs, plan, [{"name": "Geräte einschalten", "zeit": "12:00–14:00", "jetzt": 0, "ct": 18.0}], la, None, t0)
    check("2,8 kWh" in h and "im Schnitt 2,8 kWh am Tag" in h and "angenommen" not in h, "measured, not assumed")
    bat = [{"name": "S", "art": 5, "h": {t0: (0.6, 3), t0 + 3600: (5.0, 3)}, "pegel": [], "info": "", "kurz": "50 % → 20 %"}]
    hs[0]["pv"] = 0.3
    h = fahrplan.overview(hs, {"speicher_pegel": [1], "zeiten": []}, [], bat, None, t0)
    check("S versorgt das Haus" in h and "1,6 kWh" in h and "Schraffiert" in h and h.count('class="d"') == 2 and "S liefert 1,0 kW" in h, "battery covers at most what the house needs: %s" % h[-1500:])


def test_app_page():
    v = {"daten_ok": 1, "gesamt_ct": 20.0, "boerse_guenstig": 1, "batterie_soc": 50, "batterie_w": -900, "ww_temp": 57.0, "ww_leistung_kw": 0.5, "wp1_kw": 0.0, "heiz_modus": 0, "waschen_kw": 0.8, "laden_empfehlung": 0}
    t = page.tiles(v, {"speicher_name": "<Akku>", "wp1_name": "Heizung"})
    check("&lt;Akku&gt;" in t and "50\u00a0% · liefert" in t and "57\u00a0°C · heizt" in t and "Absenken" in t and "0,8\u00a0kW" in t and page.tiles({}) == "", "tiles: %s" % t)
    check("Haushalts\u00adgeräte" in t and "Warmwasser\u00adspeicher" in page.tiles({"ww_temp": 50}, {"ww_name": "Warmwasserspeicher"}), "long names break between words")
    h = page.render(v, AT, AT, pics={"fluss": "<svg></svg>", "preis": "PREISBILD"})
    panes = re.findall(r'data-pane="(\w+)">', h)
    check(panes == [p[0] for p in page.PANES] and all(h.count('data-go="%s"' % p) >= 1 for p in panes) and h.count("PREISBILD") == 1, "five parts, each with its button: %s" % panes)
    check(set(re.findall(r'data-go="(\w+)"', h)) <= set(panes) and h.count("<div") == h.count("</div>") and "<noscript><meta" in h, "every tile leads somewhere, everything is closed: %d %d" % (h.count("<div"), h.count("</div>")))


def test_house():
    import math
    import random
    rnd, tau, curve = random.Random(4), 200.0, {"k": 1.2, "g": 18.0, "b": 0.0}
    room, out, strom, pv, t, q = {}, {}, {}, {}, 22.0, 0.6
    for i in range(36):
        d = (date(2026, 11, 10) + timedelta(days=i)).isoformat()
        for h in range(24):
            a = 4 + 4 * math.sin(i / 3.0) + 2 * math.sin((h - 9) / 24.0 * 2 * math.pi)
            sun = max(0.0, 2 * math.sin((h - 7) / 10.0 * math.pi)) * (i % 3) if 7 <= h <= 17 else 0.0
            e = max(0.0, 0.05 * (18.0 + (22.0 - t) * 3 - a) + rnd.choice((-0.5, 0.0, 0.5)))
            for book, x in ((room, round(t, 1)), (out, a), (strom, e), (pv, sun)):
                book.setdefault(d, []).append(x)
            q += (e - q) / 4
            t += (q / 0.05 - (18.0 + t - 22.0 - a)) / tau + 0.02 * sun
    m = haus.learn(room, out, strom, pv, curve)
    check(m and 150 < m["tau"] < 260 and 0.012 < m["pv"] < 0.028 and m["fehler"] < 0.3, "learned: %s" % m)
    check(haus.learn(room, out, strom, pv, None) is None and haus.learn({d: room[d] for d in list(room)[:8]}, out, strom, pv, curve) is None, "without a line or with a week only")
    mixed = {d: rnd.sample([20.0 + h / 6 for h in range(24)], 24) for d in room}
    check(haus.learn(mixed, out, strom, pv, curve) is None, "no connection: nothing is claimed")
    m = {"tau": 200.0, "pv": 0.02, "rest": 0.0, "ref": 22.0, "fehler": 0.3, "n": 200}
    line = haus.course(m, curve, 22.0, [3.0] * 48, [0.0] * 48)
    check(line[0] > 21.97 and 20.4 < line[23] < 20.9 and line[47] < line[23], "cools down, slower at first: %s" % line[::12])
    cold, sun = haus.course(m, curve, 22.0, [3.0 - h / 4.0 for h in range(48)], [0.0] * 48), haus.course(m, curve, 22.0, [3.0] * 48, [1.0] * 48)
    check(cold[23] < line[23] < sun[23], "colder outside: faster, sun: slower")
    now, c = int(datetime(2026, 12, 26, 12).timestamp()), dict(solarweb.DEFAULTS, raum_min=21.0)
    v, tips, pic = haus.compute(c, m, curve, 22.0, None, [3.0] * 48, [], [6.0] * 24, now)
    check(v["aussen_trend_24h"] == -3.0 and v["haus_haelt_h"] == next(i for i, x in enumerate(line) if x < 21) and v["haus_haelt_bis"].startswith("morgen 0") and "3,0 °C kälter" in tips[0]["text"] and "kühler" in tips[0]["text"], "until when: %s %s" % (v, tips))
    check(haus.compute(c, m, curve, 20.0, None, [3.0] * 48, [], [6.0] * 24, now)[0]["haus_haelt_h"] == 0 and haus.compute(c, m, curve, 25.0, None, [17.0] * 48, [], [], now)[0]["haus_haelt_bis"] == "länger als 48 h", "already below, long enough")
    check(haus.compute(c, m, curve, 22.0, None, [20.0] * 48, [], [], now)[1] == [] and haus.compute(c, None, curve, 22.0, None, [3.0] * 48, [], [6.0] * 24, now)[0] == {"aussen_trend_24h": -3.0}, "warm days without a message, nothing learned yet")
    svg = charts.house_chart(pic, now)
    check(svg.count('class="l ') == 2 and "nan" not in svg and svg.count("<rect") == 48, "chart")
    b = lambda u, n, t, r, e="°", a=True: {"ms": "1", "u": u, "n": n, "t": t, "r": r, "k": "", "e": e, "s": "", "z": None, "a": a}  # noqa: E731
    ctl = [b("1", "Bad", "IRoomControllerV2", "Bad"), b("2", "Zentral", "IRoomControllerV2", "Zentral"), b("3", "Temperatur", "InfoOnlyAnalog", "Wohnzimmer", a=False), b("4", "Temperatur Dach", "InfoOnlyAnalog", "Außenbereich"), b("5", "Temperatur Nordwand", "InfoOnlyAnalog", "Außenbereich")]
    got = loxone.climate(ctl, [{"ms": "1", "uuid": "3"}])
    check([x["u"] for x in got] == ["2", "5"] and loxone.climate(ctl[:1], []) == (None, None), "blocks with a record")
    check(haus.shift({"2026-12-25": [5.0] * 24}, {"2026-12-25": [4.0] * 24}) == 1.0 and haus.last_day({"2026-12-25": [1.0] * 24, "2026-12-26": [2.0] * 24}, now) == [1.0] * 12 + [2.0] * 12, "forecast and record")


def test_setback():
    m, curve = {"tau": 200.0, "pv": 0.02, "rest": 0.0, "ref": 22.0, "fehler": 0.3, "n": 200}, {"k": 1.2, "g": 18.0, "b": 0.0}
    flat = [(4.0, 0.0, None)] * 100
    r = absenkung.compare(m, curve, flat, 8, 12, 0.0, False)
    check(abs(r["k"] - 0.55) < 0.02 and 0.1 < r["kwh"] < 0.5 and abs(r["basis"] - 5.6) < 0.01 and r["satt"], "without a worse efficiency a pause always saves the lost heat: %s" % r)
    w = absenkung.compare(m, curve, flat, 8, 12, 0.4, False)
    check(w["kwh"] < 0 < r["kwh"], "with a much warmer flow it needs more: %s" % w)
    check(not absenkung.compare(m, curve, flat, 8, 3, 0.1, False, cap=1.0)["satt"], "heat pump too weak to be warm again in time")
    cold = [(0.0, 0.0, None)] * 8 + [(8.0, 0.0, None)] * 24
    check(absenkung.compare(m, curve, cold, 8, 12, 0.1, True)["kwh"] > absenkung.compare(m, curve, cold, 8, 12, 0.1, False)["kwh"], "air heat pump: warming up in the milder day helps")
    check(absenkung._span(-0.9, -0.01) == "0,0 bis 0,9 kWh mehr Strom" and "zwischen 2,0 kWh mehr und 1,0" in absenkung._span(-2.0, 1.0) and absenkung._span(0.2, 1.0) == "0,2 bis 1,0 kWh weniger Strom", "wording")
    long = absenkung.best(m, curve, flat * 5, 240, (0.1, 0.4), False, 3.0)
    check(long and absenkung.verdict(long) == 1 and long["again"] >= 48, "ten days away saves: %s" % long)
    check(absenkung.best(m, curve, flat, 7, (0.1, 0.4), False, None, 17)["again"] <= 17, "warm before the next night")
    check(absenkung.verdict({"kwh": (0.5, 1.0), "basis": 10.0}) == 1 and absenkung.verdict({"kwh": (-1.0, -0.5), "basis": 10.0}) == -1 and absenkung.verdict({"kwh": (-1.0, 1.0), "basis": 10.0}) == 0, "certain only if both ends agree")
    now, c = int(datetime(2026, 12, 26, 12).timestamp()), dict(solarweb.DEFAULTS, heiz_luft=True)
    row = {"bezug": 20.0, "lieferung": 5.0, "pv": 0.0, "load": 0.0}
    v, items, note = absenkung.compute(c, m, curve, [4.0] * 48, [], {now + i * 3600: row for i in range(48)}, {}, 3.0, now)
    check(set(v) == {x[0] for x in absenkung.VALUES} and len(items) == 3 and "22 bis 5" in items[0]["name"] and "Spanne" in note, "card: %s %s" % (v, items))
    h = absenkung.html(items, v["absenkung_text"], note)
    check(h.count('class="ab-r') == 3 and h.count("<div") == h.count("</div>") and absenkung.CSS in open(os.path.join(ROOT, "webfrontend", "htmlauth", "ui.css"), encoding="utf-8").read(), "same look in plugin and app page")
    check(absenkung.compute(c, m, curve, [17.0] * 48, [], {}, {}, 3.0, now)[0] == {} and absenkung.compute(c, None, curve, [4.0] * 48, [], {}, {}, 3.0, now) == ({}, [], ""), "mild weather or nothing learned")
    book = {}
    for i in range(80):
        absenkung.remember(book, 2.0, 26.0, 22.0)
        absenkung.remember(book, 0.0, 26.0, 22.0)
    check(len(book["vorlauf"]) == 80 and abs(absenkung.slope(book, 0.05)[0] - 0.1) < 1e-9 and absenkung.slope({}, 0.05) == absenkung.VORLAUF, "flow temperature learned while heating")
    room, out, strom = {}, {}, {}
    for i in range(40):
        d = (date(2026, 11, 1) + timedelta(days=i)).isoformat()
        long = i % 3 == 0
        room[d], out[d] = [22.0] * 24, [4.0 + i % 2] * 24
        strom[d] = [0.6] * 24 if not long else [0.6] * 12 + [0.0] * 8 + [0.6] * 4
    e = absenkung.experience(room, out, strom, m, curve)
    check(e["n"] >= 8 and e["proz"] < -10 and abs(e["proz"]) > 2 * e["genau"], "measured days: %s" % e)
    check("weniger Strom" in absenkung.compute(c, m, curve, [4.0] * 48, [], {}, {"erfahrung": e}, 3.0, now)[2] and "nicht eindeutig" in absenkung.compute(c, m, curve, [4.0] * 48, [], {}, {"erfahrung": {"n": 9, "proz": -5.0, "genau": 6.0}}, 3.0, now)[2], "only a clear result is told")


def test_tank_efficiency():
    today = date(2026, 12, 25)
    day = lambda i: (today - timedelta(days=i)).isoformat()  # noqa: E731

    def books(week, meter):
        temp, strom = {}, {}
        for i in range(1, 41):
            k = week if i <= 7 else 4.0
            temp[day(i)] = [45.0] * 6 + [45.0 + 0.5 * k * j for j in range(1, 7)] + [45.0] * 12        # 0.5 kWh an hour from 5 to 11 o'clock
            strom[day(i)] = [0.0] * 5 + [0.5] * 6 + [0.0] * 13
        return {"ww_temp_h": temp, "ww_strom_h": strom, "ww_strom": {d: 3.0 for d in strom}, "ww_waerme": {d: meter for d in strom} if meter else {}}
    cfg = dict(solarweb.DEFAULTS, ww_cop=2.6)
    run = lambda *a: effizienz.compute(cfg, books(*a), None, today, {"ww": "W", "heiz": "H"})  # noqa: E731
    v, t = run(4.0, 2.0)
    check(v["ww_cop_7t"] == 2.6 and v["ww_cop_quelle"] == 1 and v["ww_waerme_7t_kwh"] == 54.6 and v["ww_grad_je_kwh"] == 4.0 and "0,7" in v["ww_cop_text"] and not t, "wrong heat meter is not used: %s %s" % (v, t))
    v, t = run(2.0, 4.0)
    check(v["ww_cop_7t"] == 1.33 and v["ww_cop_quelle"] == 0 and v["effizienz_warnung"] == 1, "tank and meter agree: really worse")
    v, t = run(3.2, 2.0)
    check(v["ww_cop_7t"] == 2.08 and v["ww_cop_quelle"] == 1 and not t, "a little worse, the meter is wrong all the same")
    v, t = run(2.0, None)
    check(v["ww_cop_7t"] == 1.3 and v["effizienz_warnung"] == 1 and "nur um 2,0 °C" in t[0]["text"] and "ineffizient" in t[0]["titel"], "without meter: %s" % t)
    v, t = run(4.0, 7.5)
    check(v["ww_cop_7t"] == 2.5 and v["ww_cop_quelle"] == 0 and v["ww_waerme_7t_kwh"] == 52.5, "a good meter is used")
    check("ww_cop_quelle" not in effizienz.compute(cfg, {"ww_strom": {day(i): 3.0 for i in range(1, 9)}}, None, today, {"ww": "W", "heiz": "H"})[0], "no temperatures")
    xml = b'<?xml version="1.0"?>\r\n<Statistics Name="W">\r\n<S T="2026-12-24 05:00:00" V="45.5"/>\r\n<S T="2026-12-24 05:30:00" V="50"/>\r\n<S T="2026-12-24 06:01:00" V="47.25"/>\r\n<S T="2026-12-24 07:30:00" V="60"/><S T="2026-12-24 08:00:00" V="999"/>'
    row = wwtemp.parse(xml)["2026-12-24"]
    check(row[5:9] == [45.5, 47.25, None, None] and wwtemp.parse(b"<html>") == {}, "record in Loxone: %s" % row)
    check(wwtemp.gains({"2026-12-24": [None] * 23 + [50.0], "2026-12-25": [51.0] + [None] * 23}, {"2026-12-24": [0.0] * 23 + [0.5]}) == {"2026-12-24": [2.0]}, "hour before midnight")
    asked, now = [], int(datetime(2026, 12, 25, 12).timestamp())
    c = dict(solarweb.DEFAULTS, quellen={"ww": {"typ": "baustein", "teile": [{"ms": "1", "uuid": "u", "aus": "", "name": ""}]}})
    rec = lambda ms, u, m: asked.append(m) or xml  # noqa: E731
    s = solarweb.tank_record(c, {}, now, rec)
    check(asked == ["202610", "202611", "202612"] and s["h"]["2026-12-24"][5] == 45.5 and solarweb.tank_record(c, s, now + 600, rec) and len(asked) == 3, "asked once a day: %s" % asked)
    solarweb.tank_record(c, s, now + 86400, rec)
    check(asked[3:] == ["202612"], "then only the current month")

    def no(ms, u, m):
        raise loxone.LoxoneError("404")
    check(solarweb.tank_record(c, {}, now, no)["h"] == {} and solarweb.tank_record(dict(c, quellen={"ww": {"typ": "aus"}}), {}, now, rec) == {}, "no record")


def test_storage():
    names = {"batterie": "Akku", "auto1": "<A>", "auto2": "B", "ww": "Boiler"}
    c = dict(solarweb.DEFAULTS, battery_min_soc=20, ww_enabled=True, ww_min=45, ww_max=60, ww_liter=300, ww_cop=2.5, heiz_cop=4.0, estrich_m2=0)
    v = {"batterie_soc": 50, "soc_auto1_proz": 60.0, "auto1_akku_kwh": 80.0, "auto1_ziel_proz": 80, "auto1_bedarf_kwh": 17.8, "auto1_zuhause": 1, "soc_auto2_proz": 40.0, "auto2_akku_kwh": 50.0, "auto2_bedarf_kwh": 20.0,
         "auto2_zuhause": 0, "ww_temp": 57.0, "estrich_kwh": 2.0, "estrich_max_kwh": 10.0}
    r = {x["key"]: x for x in speicher.rows(c, v, 20.0, names)}
    check([(k, x["kwh"], x["proz"]) for k, x in r.items()] == [("batterie", 10.0, 50), ("auto1", 48.0, 60), ("auto2", 20.0, 40), ("ww", 4.2, 80), ("estrich", 2.0, 20)], "kWh and %%: %s" % r)
    check("nutzbar 6,0 kWh" in r["batterie"]["text"] and r["auto2"]["platz"] == 0 and "unterwegs" in r["auto2"]["text"] and abs(r["ww"]["platz"] - 0.42) < 0.01 and r["estrich"]["platz"] == 2.0, "room in kWh electricity: %s" % r)
    x = speicher.compute(r.values())
    check(x == {"batterie_kwh": 10.0, "speicher_strom_kwh": 78.0, "speicher_strom_proz": 52, "speicher_waerme_kwh": 6.2, "speicher_waerme_proz": 41, "speicher_gesamt_kwh": 84.2, "speicher_gesamt_proz": 51, "speicher_platz_strom_kwh": 27.8, "speicher_platz_waerme_kwh": 2.4, "speicher_platz_kwh": 30.2}, "sums: %s" % x)
    h = speicher.html(list(r.values()))
    check(h.count('class="sp-r') == 5 and "&lt;A&gt;" in h and "<A>" not in h and h.count("<div") == h.count("</div>"), "card")
    check(speicher.rows(c, {"batterie_soc": 50, "ww_temp": 40.0, "soc_auto1_proz": 5}, None, names)[0]["kwh"] == 0.0 and speicher.html([]) == "" and speicher.compute([]) == {}, "unknown sizes are left out, cold water holds nothing")
    check(speicher.rows(c, dict(v, raum_temp=24.5), 20.0, names)[-1]["platz"] == 0, "warm rooms: nothing more into the screed")
    check(speicher.CSS in open(os.path.join(ROOT, "webfrontend", "htmlauth", "ui.css"), encoding="utf-8").read(), "same look in the plugin and in the app page")
    check('id="speicher"' in page.render({"daten_ok": 1}, AT, AT, stores=h) and 'id="speicher"' not in page.render({"daten_ok": 1}, AT, AT), "app page")


def test_udp():
    base = dict(solarweb.DEFAULTS, udp_enabled=True, udp_port=7060)
    for bad in ({"udp_enabled": True}, {"udp_ms": "a b"}, {"udp_prefix": "x y"}):
        try:
            udp.clean(dict(solarweb.DEFAULTS), bad)
            check(False, "must be refused: %s" % bad)
        except ValueError:
            check(True, "refused")
    c = dict(solarweb.DEFAULTS)
    udp.clean(c, {"udp_enabled": 1, "udp_port": "7061", "udp_keys": ["pv_w", "<x>"], "udp_prefix": ""})
    check(c["udp_port"] == 7061 and c["udp_keys"] == ["pv_w"] and c["udp_prefix"] == "strommanager", "settings of the form")
    v = {"pv_w": 1000, "netz_w": 0, "gesamt_ct": 20.5, "wetter_text": "x", "xyz": 3}
    out, book = udp.due(base, {}, v, 1000)
    check(out == {"pv_w": 1000, "netz_w": 0, "gesamt_ct": 20.5}, "numbers of the choice only: %s" % out)
    check(udp.due(base, book, v, 1300)[0] == {} and len(udp.due(base, book, v, 1601)[0]) == 3 and len(udp.due(dict(base, udp_port=7062), book, v, 1300)[0]) == 3, "changes only; everything every 10 minutes and for a new target")
    check(udp.due(base, book, {"pv_w": 1030, "gesamt_ct": 25}, 1310, live=True)[0] == {}, "a few watts are no change, prices do not go out in between")
    out, book = udp.due(base, book, {"pv_w": 1400}, 1310, live=True)
    check(out == {"pv_w": 1400}, "power at once")
    check(udp.due(base, book, v, 1315)[0] == {} and udp.due(base, book, v, 1450)[0] == {"pv_w": 1000}, "an older value of the 5-minute run does not overwrite the live one")
    check(udp.differs("pv_w", 20, 0) and not udp.differs("wp1_kw", 1.0, 1.04) and udp.differs("wp1_kw", 1.0, 1.05), "zero always counts")
    sent = []
    ok = lambda host, port, p: (sent.append((host, port, p)), (True, ""))[1]  # noqa: E731
    cfg = dict(base, udp_ms="127.0.0.1")
    check(solarweb.udp_publish(cfg, v, 1000, send=ok) == "" and sent[0][:2] == ("127.0.0.1", 7060) and "strommanager pv_w=1000" in sent[0][2], "datagrams: %s" % sent)
    check(solarweb.udp_publish(cfg, dict(v, pv_w=1), 1300, send=lambda *a: (False, "weg")) == "weg" and solarweb.udp_publish(cfg, dict(v, pv_w=1), 1590, send=ok) == "" and sent[-1][2] == ["strommanager pv_w=1"], "not sent = still due")
    solarweb.store_config(cfg)
    clock, n = [2000.0], len(sent)
    runs = solarweb.udp_live(clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s), send=ok, getter=lambda *a: {})
    check(runs == 6 and clock[0] == 2050, "looks 6 times a minute: %s %s" % (runs, clock))
    x = solarweb.template("udp")
    check('Port="7060"' in x["xml"] and 'Check="strommanager pv_w=\\v"' in x["xml"] and "strommanager alter_min" not in x["xml"], "template has the chosen values only")
    solarweb.store_config(dict(cfg, udp_enabled=False))
    check(solarweb.udp_live(send=ok) == 0 and solarweb.udp_publish(dict(cfg, udp_enabled=False), v, 9000, send=ok) == "", "switched off")
    solarweb.store_config(dict(solarweb.DEFAULTS))
    os.remove(solarweb.UDP_SENT)


def test_project_ports():
    import io
    import struct
    import zipfile
    import zlib
    xml = '<C Type="VirtualUdpIn" V="1" Title="Shelly &amp; Co" Port="7060"/><C Type="VirtualUdpIn" Title="Strommanager UDP" Port="7061"/><C Type="VirtualOut" Address="/dev/udp/192.168.1.5/11884"/>' + "ab" * 40
    data = xml.encode()
    lit = len(data) - 78                                                    # the end repeats "ab": overlapping copy
    body = bytes([0xFF]) + b"\xff" * ((lit - 15) // 255) + bytes([(lit - 15) % 255]) + data[:lit] + b"\x02\x00" + bytes([78 - 19])
    raw = struct.pack("<LLLL", 0xAABBCCEE, len(body), len(data), zlib.crc32(data)) + body
    check(projekt.unpack(raw) == data, "decompression")
    for broken in (raw[:40], raw[:-3] + b"abc", b"x" * 50):
        try:
            projekt.unpack(broken)
            check(False, "damaged project")
        except loxone.LoxoneError:
            check(True, "damaged project")
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("sps0.LoxCC", raw)
    asked = []
    get = lambda ms, p: "- 1 Jan 01 01:01 sps_0100_20200101010101.zip\n- 1 Feb 02 02:02 sps_0100_20200202020202.zip\n- 1 x sps2.LoxCC\n"  # noqa: E731
    fetch = lambda ms, p, t: (asked.append(p), z.getvalue())[1]  # noqa: E731
    p = projekt.read({}, None, get, fetch)
    check(asked == ["/dev/fsget/prog/sps_0100_20200202020202.zip"] and p["ein"] == [[7060, "Shelly & Co"], [7061, "Strommanager UDP"]] and p["aus"] == [["192.168.1.5", 11884]], "newest project: %s" % p)
    check(projekt.read({}, p, get, fetch) is p and len(asked) == 1, "unchanged project is not fetched again")
    known = udp.with_projects([{"port": 7060, "ms": "1.2.3.4", "side": "miniserver", "source": "Loxone-Projekt", "what": "alt"}], {"1.2.3.4": p})
    check(not any(k["what"] == "alt" for k in known) and len(udp.conflicts(known, 7060, "1.2.3.4")) == 1 and not udp.conflicts(known, 7061, "1.2.3.4") and not udp.conflicts(known, 7060, "1.2.3.9"), "used port, own input, other Miniserver")
    check(udp.suggest(known) == 7061, "the port of the own input is proposed")
    keep, solarweb.servers = solarweb.servers, lambda: {"1": {"name": "MS", "base": "http://127.0.0.1:80", "auth": ""}}
    try:
        n = []

        def deny(m, old):
            n.append(1)
            raise loxone.Denied("x")
        out, info = solarweb.miniserver_ports(1000, read=deny)
        solarweb.miniserver_ports(5000, read=deny)
        check(len(n) == 1 and not out and "Vollzugriff" in info[0]["error"], "refused: not again by itself")
        out, info = solarweb.miniserver_ports(5000, True, read=lambda m, old: dict(p))
        check(len(out["127.0.0.1"]["ein"]) == 2 and info[0]["ein"] == 2 and not info[0]["error"], "on request")
    finally:
        solarweb.servers = keep
        os.remove(solarweb.UDP_PORTS)


def test_upgrade_pause():
    now = time.time()
    check(not solarweb.upgrading(now), "no update running")
    os.makedirs(solarweb.UPGRADE)
    try:
        check(solarweb.upgrading(time.time() + 1), "pause while the settings are saved away")
        check(not solarweb.upgrading(time.time() + 1000), "an update that broke off does not stop the plugin")
    finally:
        os.rmdir(solarweb.UPGRADE)


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("\n%d checks, %d failed" % (PASS[0], len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
