"""Verbrauchstrend: Prognose des Hausverbrauchs aus Historie, Außentemperatur, Anwesenheit und Autos.

1. Historie: Stundenverbrauch der letzten Wochen (Zählerwerte aus Loxone).
2. Trennung: Stunden ab LADE_KWH enthalten eine Autoladung; bis auf GRUND_BEIM_LADEN zählt der Rest als Laden.
3. Grundverbrauch: Tagesniveau mit Halbwertszeit 5 Tage, mal typischem Stundenprofil, getrennt nach Werktagen und freien
   Tagen (Wochenende, Feiertag); ist es kälter als zuletzt, kommt je Grad
   unter 15 °C der gelernte Mehrverbrauch dazu.
4. Anwesenheit: Eine lange Abwesenheit gilt auch für die nächsten Tage; dann entfällt der Strom für gezapftes Warmwasser.
   Je Merkmal (jemand da, mehr Personen als üblich, Autos) lernt das Modell, um wieviel der Verbrauch über/unter der Erwartung liegt.
5. Autoladen: übliche Lademenge pro Tag, höchstens der Bedarf der Autos, die zuhause (oder deren Ort unbekannt) sind.

6. Bezugsgrenze: Autoladen wird so weit nach hinten verschoben, dass die maximale Bezugsleistung eingehalten wird.

Rücktest an der echten Anlage: Grundverbrauch 11,8 % mittlerer Fehler (ohne Temperatur 14,1 %).
"""
import datetime
import json

import anwesenheit

LADE_KWH = 7.0
GRUND_BEIM_LADEN = 2.0
HEIZGRENZE = 15.0               # °C daily mean; above it the temperature does not matter
TEMP_DAEMPFUNG = 0.8
TEMP_HALBWERT = 40.0
TEMP_TAGE = 21
HALBWERT_TAGE = 5.0
PROFIL_TAGE = 28
MIN_DAYS = 7                    # below: "Lernphase"
LEARN_ENOUGH = 3                # below: no forecast
MIN_POINTS = 200                # of 288 five-minute points; days with less are ignored
SHRINK_H = 48                   # hours of evidence needed until a presence effect counts half
ART_H = 8                        # days until the difference between working days and free days counts half
BACKTEST_TAGE = 14
FRESH_LOAD_S = 20 * 60
FEATURES = ("anwesend", "viele", "auto1", "auto2")

CONSUMPTION_VALUES = [
    ("verbrauch_jetzt_kw", "Hauslast jetzt", "kW", True),
    ("anwesend", "Jemand zuhause (1/0)", "", True),
    ("personen", "Personen zuhause", "", True),
    ("tag_frei_morgen", "Morgen ist ein freier Tag (1/0)", "", True),
    ("anwesend_gilt_h", "Anwesenheit gilt in der Prognose noch", "h", True),
    ("verbrauch_heute_kwh", "Verbrauch heute bisher", "kWh", True),
    ("verbrauch_prognose_rest_kwh", "Verbrauchsprognose Rest heute", "kWh", True),
    ("verbrauch_prognose_heute_kwh", "Verbrauchsprognose heute gesamt", "kWh", True),
    ("verbrauch_prognose_morgen_kwh", "Verbrauchsprognose morgen", "kWh", True),
    ("bilanz_morgen_kwh", "Strombilanz morgen (PV − Verbrauch)", "kWh", True),
    ("verbrauch_grund_kwh", "Grundverbrauch pro Tag (ohne Autoladen)", "kWh", True),
    ("verbrauch_laden_kwh", "Autoladen pro Tag (Schnitt 4 Wochen)", "kWh", True),
    ("verbrauch_je_grad_kwh", "Mehrverbrauch je Grad kälter", "kWh", True),
    ("verbrauch_verschoben_kwh", "Autoladen wegen Bezugsgrenze verschoben", "kWh", True),
    ("verbrauch_trend_proz", "Verbrauchstrend (7 Tage zu 3 Wochen davor)", "%", True),
    ("verbrauch_gestern_kwh", "Verbrauch gestern", "kWh", True),
    ("verbrauch_gestern_prognose_kwh", "Prognose gestern", "kWh", True),
    ("verbrauch_prognose_treffer", "Prognose-Treffer (letzte 2 Wochen)", "%", True),
    ("verbrauch_prognose_abw_kwh", "Prognose-Abweichung Ø", "kWh", True),
    ("verbrauch_tage", "Gelernte Tage", "", True),
    ("verbrauch_lernphase", "Lernphase (1/0)", "", True),
]


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def threshold(limit):
    """With a low power limit the cars charge slower: recognise that as charging, too"""
    return LADE_KWH if not limit else min(LADE_KWH, max(4.5, 0.8 * limit))


def split(load, ab=LADE_KWH):
    """24 x kWh -> (base, charging)"""
    charge = [max(0.0, x - GRUND_BEIM_LADEN) if x >= ab else 0.0 for x in load]
    return [x - c for x, c in zip(load, charge)], charge


def measured(e):
    """charging measured at the wallboxes -> (base, charging) or None"""
    a = (e.get("geraete") or {}).get("autos") or {}
    if (a.get("n") or 0) < MIN_POINTS:
        return None
    charge = [min(x, c) for x, c in zip(e["load"], a["h"])]
    return [x - c for x, c in zip(e["load"], charge)], charge


def usable(history, before, ab=LADE_KWH):
    """{date: day} -> sorted [(date, base, charge)] of complete days before the date string"""
    return [(d,) + (measured(e) or split(e["load"], ab)) for d, e in sorted(history.items())
            if d < before and (e.get("n") or 0) >= MIN_POINTS and len(e.get("load") or []) == 24]


def _weekend(d):
    return anwesenheit.frei(d)


def day_kinds(days):
    """{False: working day, True: free day}: daily base consumption against the days around it"""
    ratio = {False: [], True: []}
    for i, d in enumerate(days):
        near = [sum(x[1]) for x in days[max(0, i - 3):i + 4]]
        if sum(near) > 0:
            ratio[_weekend(d[0])].append(sum(d[1]) * len(near) / sum(near))
    if min(len(x) for x in ratio.values()) < 2:
        return {False: 1.0, True: 1.0}
    return {k: 1 + (sum(x) / len(x) - 1) * len(x) / (len(x) + ART_H) for k, x in ratio.items()}


def _cold(t):
    return max(0.0, HEIZGRENZE - t)


def heating(days, temps, w):
    """Extra base consumption per degree below HEIZGRENZE -> (kWh per degree, weighted mean of the degrees in `level`) or None"""
    rows = [(i, _cold(temps[d[0]]), sum(d[1])) for i, d in enumerate(days) if d[0] in temps]
    if len(rows) < TEMP_TAGE or len(rows) < 0.8 * len(days):
        return None
    f = [0.5 ** ((len(days) - 1 - i) / TEMP_HALBWERT) for i, _, _ in rows]
    s = sum(f)
    mx, my = sum(a * r[1] for a, r in zip(f, rows)) / s, sum(a * r[2] for a, r in zip(f, rows)) / s
    var = sum(a * (r[1] - mx) ** 2 for a, r in zip(f, rows)) / s
    if var < 1.0:                                                          # always the same weather: nothing to learn
        return None
    k = max(0.0, sum(a * (r[1] - mx) * (r[2] - my) for a, r in zip(f, rows)) / s / var)
    ws = sum(w[i] for i, _, _ in rows)
    return k, sum(w[i] * x for i, x, _ in rows) / ws


def level_for(model, temp, date=None):
    """daily base consumption at the mean temperature `temp` (None = unknown); date = with the kind of day"""
    h, art = model.get("heiz"), model["art"][_weekend(date)] if date else 1.0
    if not h or temp is None:
        return model["level"] * art
    return art * max(0.4 * model["level"], model["level"] + TEMP_DAEMPFUNG * h[0] * (_cold(temp) - h[1]))


def cap_charging(base, charge, pv, limit):
    """Move charging to later hours where the grid draw would exceed the limit. -> (charge per hour, kWh moved or dropped)"""
    out, carry, moved = [], 0.0, 0.0
    for i, (b, c) in enumerate(zip(base, charge)):
        room = max(0.0, limit - max(0.0, b - ((pv[i] or 0.0) if pv else 0.0)))
        x = min(c + carry, room)
        moved += max(0.0, c - x)
        carry = c + carry - x
        out.append(x)
    return out, moved


def build_model(days, presence=None, temps=None):
    """days from usable(); presence = {date: {feature: [24 x 1/0/None]}}; temps = {date: daily mean °C}"""
    n = len(days)
    if not n:
        return {"days": 0}
    w = [0.5 ** ((n - 1 - i) / HALBWERT_TAGE) for i in range(n)]
    art = day_kinds(days)
    level = sum(a * sum(d[1]) / art[_weekend(d[0])] for a, d in zip(w, days)) / sum(w)
    recent = days[-PROFIL_TAGE:]
    shapes = {}
    for we in (False, True):
        part = [d for d in recent if _weekend(d[0]) == we]
        part = part if len(part) >= 2 else recent
        s = [sum(d[1][h] for d in part) for h in range(24)]
        shapes[we] = [x / sum(s) for x in s] if sum(s) > 0 else [1 / 24.0] * 24
    charge = sum(sum(d[2]) for d in recent) / len(recent)
    ch = [sum(d[2][h] for d in recent) for h in range(24)]
    model = {"days": n, "level": level, "art": art, "shapes": shapes, "charge": charge,
             "charge_shape": [x / sum(ch) for x in ch] if sum(ch) > 0 else [0.0] * 24, "effects": {}, "heiz": heating(days, temps or {}, w)}
    top = [max(d[1]) / (sum(d[1]) * max(shapes[_weekend(d[0])])) for d in days[-14:] if sum(d[1]) > 0]
    model["spitzen"] = min(3.0, max(1.0, sum(top) / len(top))) if top else 1.0       # real daily maximum / maximum of the mean profile
    for f in FEATURES:
        acc = {0: [0.0, 0.0, 0], 1: [0.0, 0.0, 0]}
        typ = {}
        for d, _, _ in days:
            for h, s in enumerate(((presence or {}).get(d) or {}).get(f) or []):
                if s is not None:
                    t = typ.setdefault((_weekend(d), h), [0, 0])
                    t[0] += 1 if s else 0
                    t[1] += 1
        for i, (d, base, _) in enumerate(days):
            states = ((presence or {}).get(d) or {}).get(f)
            if not states:
                continue
            near = [sum(x[1]) for x in days[max(0, i - 3):i + 4]]          # local level, so that the season is not taken for presence
            lvl, shape = sum(near) / len(near) * art[_weekend(d)], shapes[_weekend(d)]
            for h, s in enumerate(states):
                if s is None:
                    continue
                a, b = typ[(_weekend(d), h)]
                if not 0.1 <= a / b <= 0.9:                                # e.g. at night always at home: says nothing about the effect
                    continue
                s = 1 if s else 0
                acc[s][0] += base[h]
                acc[s][1] += lvl * shape[h]
                acc[s][2] += 1
        if not (acc[0][2] and acc[1][2]):
            continue                                                       # never changed: nothing to learn from
        eff = {}
        for s in (0, 1):
            real, exp, cnt = acc[s]
            eff[s] = 1 + ((real / exp if exp > 0 else 1) - 1) * cnt / (cnt + SHRINK_H)
        model["effects"][f] = {"faktor": eff, "typisch": {k: a / b for k, (a, b) in typ.items()}}
    return model


def _presence_factor(model, we, h, state, known):
    """Correction for one hour. `known`: the current state still counts; otherwise the usual presence is assumed (= 1)."""
    f = 1.0
    if known:
        for name, e in model["effects"].items():
            s = state.get(name)
            if s is None:
                continue
            p = e["typisch"].get((we, h), 0.5)
            usual = p * e["faktor"][1] + (1 - p) * e["faktor"][0]
            f *= e["faktor"][1 if s else 0] / usual if usual > 0 else 1
    return min(1.6, max(0.6, f))


def base_hours(model, date, state=None, from_hour=0, temp=None, hold=anwesenheit.KURZ_H):
    we, level = _weekend(date), level_for(model, temp, date)
    return [level * model["shapes"][we][h]
            * _presence_factor(model, we, h, state or {}, state is not None and from_hour <= h < from_hour + hold) for h in range(24)]


def charge_need(cars):
    """Energy the cars can still take at home; None when nothing is known (then the usual amount counts)."""
    need, known = 0.0, False
    for i in (1, 2):
        b = cars.get("auto%d_bedarf_kwh" % i)
        if b is None:
            continue
        known = True
        if cars.get("auto%d_zuhause" % i) != 0:
            need += b
    return need if known else None


def without_heating(days, heat):
    """usable() days without the measured electricity of the heat pumps, or None when too many days lack it"""
    out = [(d, [max(0.0, x - y) for x, y in zip(base, heat["h"][d])], ch) for d, base, ch in days if d in heat["h"]]
    return out if len(out) >= max(LEARN_ENOUGH, 0.8 * len(days)) else None


def review(days, stored, temps=None, rest=None, soll=None):
    """[(date, forecast, real, stored?)] of the last two weeks. Stored morning forecasts win over recomputed ones."""
    out = []
    for i in range(max(LEARN_ENOUGH, len(days) - BACKTEST_TAGE), len(days)):
        real = sum(days[i][1]) + sum(days[i][2])
        f = stored.get(days[i][0])
        if f is None:
            if rest and days[i][0] in (soll or {}):
                m = build_model([d for d in rest if d[0] < days[i][0]])
                f = level_for(m, None, days[i][0]) + m["charge"] + soll[days[i][0]] if m["days"] else None
            else:
                m = build_model(days[:i], None, temps)
                f = level_for(m, (temps or {}).get(days[i][0]), days[i][0]) + m["charge"]
            if f is None:
                continue
        if real > 0:
            out.append((days[i][0], round(f, 2), round(real, 2), days[i][0] in stored))
    return out


def backtest(rows):
    """review() -> (hit %, mean deviation kWh)"""
    if not rows:
        return None, None
    return max(0.0, 100 - 100 * sum(abs(f - real) / real for _, f, real, _ in rows) / len(rows)), sum(abs(f - real) for _, f, real, _ in rows) / len(rows)


def compute(history, presence, stored, live, cars, now, temps=None, limit=None, pv_hours=None, heat=None, water=None):
    """live = {"load","presence","persons"} already checked for age. -> (values, {"load","base"} with 48 hourly kWh each or None, status)
    `stored` ({date: forecast of the day}) gets today's first forecast.
    heat = {"h": {date: [24 kWh measured]}, "kommt": 48 expected kWh, "soll": {date: kWh}, "k": kWh per degree}: heating is forecast on its own.
    water = 48 kWh less for hot water because nobody is at home; counts until the effect of the presence is learned."""
    dt = datetime.datetime.fromtimestamp(now)
    today, tomorrow = dt.date().isoformat(), (dt.date() + datetime.timedelta(days=1)).isoformat()
    yesterday = (dt.date() - datetime.timedelta(days=1)).isoformat()
    v = {}
    persons, pres = live.get("persons"), live.get("presence")
    if pres is None and persons is not None:
        pres = persons > 0
    if live.get("load") is not None:
        v["verbrauch_jetzt_kw"] = round(live["load"], 3)
    if pres is not None:
        v["anwesend"] = int(bool(pres))
    if persons is not None:
        v["personen"] = int(persons)
    temps = temps or {}
    days = usable(history, today, threshold(limit))
    bare = without_heating(days, heat) if heat else None
    model = build_model(bare, presence) if bare else build_model(days, presence, temps)
    v["verbrauch_tage"], v["verbrauch_lernphase"] = model["days"], int(model["days"] < MIN_DAYS)
    status = {"days": model["days"], "lernphase": model["days"] < MIN_DAYS, "have_live": live.get("load") is not None,
              "art": round(100 * (model.get("art") or {True: 1})[True] / (model.get("art") or {False: 1})[False] - 100), "effekte": {k: {str(s): round(x * 100 - 100) for s, x in e["faktor"].items()} for k, e in model.get("effects", {}).items()}}
    if model["days"] < LEARN_ENOUGH:
        return v, None, status
    hold = anwesenheit.dauer(presence, pres, now)
    state = {"anwesend": pres, "viele": live.get("viele"), "auto1": cars.get("auto1_zuhause"), "auto2": cars.get("auto2_zuhause")}
    h, left = dt.hour, 1 - dt.minute / 60.0
    day = history.get(today) or {}
    done = [float(x) for x in day.get("load") or []]
    base0 = base_hours(model, today, state, h, temps.get(today), hold)
    base1 = base_hours(model, tomorrow, state, 0, temps.get(tomorrow), max(0, h + hold - 24))
    if water and "anwesend" not in model["effects"]:
        base0, base1 = ([max(0.3 * b, b - w) for b, w in zip(x, y)] for x, y in ((base0, water[:24]), (base1, water[24:])))
    v["tag_frei_morgen"] = int(_weekend(tomorrow))
    if pres is not None:
        v["anwesend_gilt_h"] = hold
    if bare:
        base0, base1 = [x + y for x, y in zip(base0, heat["kommt"])], [x + y for x, y in zip(base1, heat["kommt"][24:])]
    need = charge_need(cars)
    after = sum(model["charge_shape"][h + 1:]) + model["charge_shape"][h] * left      # usual share of the day still to come
    ch0 = model["charge"] * after if need is None else min(model["charge"] * after, need)
    ch1 = model["charge"] if need is None else min(model["charge"], max(0.0, need - ch0))
    past = [done[i] if i < len(done) and (day.get("n") or 0) >= i * 12 else base0[i] for i in range(h)]
    scale = ch0 / after if after > 0 else 0
    ladung = [model["charge_shape"][i] * scale if i >= h else 0.0 for i in range(24)] + [x * ch1 for x in model["charge_shape"]]
    if limit:
        plan, moved = cap_charging((base0 + base1)[h:], ladung[h:], (pv_hours or [0.0] * 48)[h:], limit)
        ladung = ladung[:h] + plan
        v["verbrauch_verschoben_kwh"] = round(moved, 1)
    rest = [(base0[i] + ladung[i]) * (left if i == h else 1) for i in range(h, 24)]
    now_part = done[h] if len(done) == 24 and (day.get("n") or 0) > h * 12 else base0[h] * (1 - left)
    morgen = [base1[i] + ladung[24 + i] for i in range(24)]
    so_far = sum(past) + now_part
    total = so_far + sum(rest)
    if done:
        v["verbrauch_heute_kwh"] = round(so_far, 2)
    v["verbrauch_prognose_rest_kwh"] = round(sum(rest), 2)
    v["verbrauch_prognose_heute_kwh"] = round(total, 2)
    v["verbrauch_prognose_morgen_kwh"] = round(sum(morgen), 2)
    v["verbrauch_grund_kwh"], v["verbrauch_laden_kwh"] = round(model["level"] + (sum(heat["kommt"][:24]) if bare else 0.0), 1), round(model["charge"], 1)
    if len(days) >= 14:
        a = [sum(d[1]) for d in days[-7:]]
        b = [sum(d[1]) for d in days[-28:-7]]
        v["verbrauch_trend_proz"] = round((sum(a) / len(a)) / (sum(b) / len(b)) * 100 - 100)
    if model.get("heiz"):
        v["verbrauch_je_grad_kwh"] = round(model["heiz"][0] * TEMP_DAEMPFUNG, 2)
    elif bare:
        v["verbrauch_je_grad_kwh"] = round(heat["k"], 2)
    rows = review(days, stored, temps, bare, (heat or {}).get("soll"))
    hit, dev = backtest(rows)
    if hit is not None:
        v["verbrauch_prognose_treffer"], v["verbrauch_prognose_abw_kwh"] = round(hit), round(dev, 1)
    if days[-1][0] == yesterday:
        v["verbrauch_gestern_kwh"] = round(sum(days[-1][1]) + sum(days[-1][2]), 2)
    if stored.get(yesterday) is not None:
        v["verbrauch_gestern_prognose_kwh"] = stored[yesterday]
    stored.setdefault(today, round(total, 2))
    for k in sorted(stored)[:-60]:
        stored.pop(k)
    status["treffer"] = v.get("verbrauch_prognose_treffer")
    return v, {"load": past + [now_part + rest[0]] + rest[1:] + morgen, "base": base0 + base1, "spitzen": model["spitzen"], "heizung": heat["kommt"] if bare else None, "rueckblick": rows}, status
