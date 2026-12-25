"""Verbrauchstrend: Prognose des Hausverbrauchs aus der Solar.web-Historie, der Anwesenheit und den Autos.

1. Historie: Stundenverbrauch der letzten Wochen (Solar.web, kein Anlernen nötig).
2. Trennung: Stunden ab LADE_KWH enthalten eine Autoladung; bis auf GRUND_BEIM_LADEN zählt der Rest als Laden.
3. Grundverbrauch: Tagesniveau mit Halbwertszeit 5 Tage (folgt Kälte und Ferien), mal typischem Stundenprofil.
4. Anwesenheit: je Merkmal (Personen, Autos) lernt das Modell, um wieviel der Verbrauch über/unter der Erwartung liegt.
5. Autoladen: übliche Lademenge pro Tag, höchstens der Bedarf der Autos, die zuhause (oder deren Ort unbekannt) sind.

Rücktest an der echten Anlage: Grundverbrauch rund 14 % mittlerer Fehler, mit Autoladen rund 26 % (Laden ist sprunghaft).
"""
import datetime
import json

LADE_KWH = 7.0
GRUND_BEIM_LADEN = 2.0
HALBWERT_TAGE = 5.0
PROFIL_TAGE = 28
MIN_DAYS = 7                    # below: "Lernphase"
LEARN_ENOUGH = 3                # below: no forecast
MIN_POINTS = 200                # of 288 five-minute points; days with less are ignored
SHRINK_H = 48                   # hours of evidence needed until a presence effect counts half
HOLD_H = 3                      # the current presence is taken to last this long
BACKTEST_TAGE = 14
FRESH_LOAD_S = 20 * 60
FEATURES = ("anwesend", "auto1", "auto2")

CONSUMPTION_VALUES = [
    ("verbrauch_jetzt_kw", "Hauslast jetzt", "kW", True),
    ("anwesend", "Jemand zuhause (1/0)", "", True),
    ("personen", "Personen zuhause", "", True),
    ("verbrauch_heute_kwh", "Verbrauch heute bisher", "kWh", True),
    ("verbrauch_prognose_rest_kwh", "Verbrauchsprognose Rest heute", "kWh", True),
    ("verbrauch_prognose_heute_kwh", "Verbrauchsprognose heute gesamt", "kWh", True),
    ("verbrauch_prognose_morgen_kwh", "Verbrauchsprognose morgen", "kWh", True),
    ("bilanz_morgen_kwh", "Strombilanz morgen (PV − Verbrauch)", "kWh", True),
    ("verbrauch_grund_kwh", "Grundverbrauch pro Tag (ohne Autoladen)", "kWh", True),
    ("verbrauch_laden_kwh", "Autoladen pro Tag (Schnitt 4 Wochen)", "kWh", True),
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


def split(load):
    """24 x kWh -> (base, charging)"""
    charge = [max(0.0, x - GRUND_BEIM_LADEN) if x >= LADE_KWH else 0.0 for x in load]
    return [x - c for x, c in zip(load, charge)], charge


def usable(history, before):
    """{date: day} -> sorted [(date, base, charge)] of complete days before the date string"""
    return [(d,) + split(e["load"]) for d, e in sorted(history.items())
            if d < before and (e.get("n") or 0) >= MIN_POINTS and len(e.get("load") or []) == 24]


def _weekend(d):
    return datetime.date.fromisoformat(d).weekday() >= 5


def build_model(days, presence=None):
    """days from usable(); presence = {date: {feature: [24 x 1/0/None]}}"""
    n = len(days)
    if not n:
        return {"days": 0}
    w = [0.5 ** ((n - 1 - i) / HALBWERT_TAGE) for i in range(n)]
    level = sum(a * sum(d[1]) for a, d in zip(w, days)) / sum(w)
    recent = days[-PROFIL_TAGE:]
    shapes = {}
    for we in (False, True):
        part = [d for d in recent if _weekend(d[0]) == we]
        part = part if len(part) >= 2 else recent
        s = [sum(d[1][h] for d in part) for h in range(24)]
        shapes[we] = [x / sum(s) for x in s] if sum(s) > 0 else [1 / 24.0] * 24
    charge = sum(sum(d[2]) for d in recent) / len(recent)
    ch = [sum(d[2][h] for d in recent) for h in range(24)]
    model = {"days": n, "level": level, "shapes": shapes, "charge": charge,
             "charge_shape": [x / sum(ch) for x in ch] if sum(ch) > 0 else [0.0] * 24, "effects": {}}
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
            lvl, shape = sum(near) / len(near), shapes[_weekend(d)]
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


def base_hours(model, date, state=None, from_hour=0):
    we = _weekend(date)
    return [model["level"] * model["shapes"][we][h]
            * _presence_factor(model, we, h, state or {}, state is not None and from_hour <= h < from_hour + HOLD_H) for h in range(24)]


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


def backtest(days, stored):
    """Yesterday-type forecast against reality -> (hit %, mean deviation kWh). Stored morning forecasts win over recomputed ones."""
    errs, absd = [], []
    for i in range(max(LEARN_ENOUGH, len(days) - BACKTEST_TAGE), len(days)):
        real = sum(days[i][1]) + sum(days[i][2])
        f = stored.get(days[i][0])
        if f is None:
            m = build_model(days[:i])
            f = m["level"] + m["charge"]
        if real > 0:
            errs.append(abs(f - real) / real)
            absd.append(abs(f - real))
    if not errs:
        return None, None
    return max(0.0, 100 - 100 * sum(errs) / len(errs)), sum(absd) / len(absd)


def compute(history, presence, stored, live, cars, now):
    """live = {"load","presence","persons"} already checked for age. -> (values, {"load","base"} with 48 hourly kWh each or None, status)
    `stored` ({date: forecast of the day}) gets today's first forecast."""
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
    days = usable(history, today)
    model = build_model(days, presence)
    v["verbrauch_tage"], v["verbrauch_lernphase"] = model["days"], int(model["days"] < MIN_DAYS)
    status = {"days": model["days"], "lernphase": model["days"] < MIN_DAYS, "have_live": live.get("load") is not None,
              "effekte": {k: {str(s): round(x * 100 - 100) for s, x in e["faktor"].items()} for k, e in model.get("effects", {}).items()}}
    if model["days"] < LEARN_ENOUGH:
        return v, None, status
    state = {"anwesend": pres, "auto1": cars.get("auto1_zuhause"), "auto2": cars.get("auto2_zuhause")}
    h, left = dt.hour, 1 - dt.minute / 60.0
    day = history.get(today) or {}
    done = [float(x) for x in day.get("load") or []]
    base0, base1 = base_hours(model, today, state, h), base_hours(model, tomorrow)
    need = charge_need(cars)
    after = sum(model["charge_shape"][h + 1:]) + model["charge_shape"][h] * left      # usual share of the day still to come
    ch0 = model["charge"] * after if need is None else min(model["charge"] * after, need)
    ch1 = model["charge"] if need is None else min(model["charge"], max(0.0, need - ch0))
    past = [done[i] if i < len(done) and (day.get("n") or 0) >= i * 12 else base0[i] for i in range(h)]
    scale = ch0 / after if after > 0 else 0
    rest = [(base0[i] + model["charge_shape"][i] * scale) * (left if i == h else 1) for i in range(h, 24)]
    now_part = done[h] if len(done) == 24 and (day.get("n") or 0) > h * 12 else base0[h] * (1 - left)
    morgen = [base1[i] + model["charge_shape"][i] * ch1 for i in range(24)]
    so_far = sum(past) + now_part
    total = so_far + sum(rest)
    if done:
        v["verbrauch_heute_kwh"] = round(so_far, 2)
    v["verbrauch_prognose_rest_kwh"] = round(sum(rest), 2)
    v["verbrauch_prognose_heute_kwh"] = round(total, 2)
    v["verbrauch_prognose_morgen_kwh"] = round(sum(morgen), 2)
    v["verbrauch_grund_kwh"], v["verbrauch_laden_kwh"] = round(model["level"], 1), round(model["charge"], 1)
    if len(days) >= 14:
        a = [sum(d[1]) for d in days[-7:]]
        b = [sum(d[1]) for d in days[-28:-7]]
        v["verbrauch_trend_proz"] = round((sum(a) / len(a)) / (sum(b) / len(b)) * 100 - 100)
    hit, dev = backtest(days, stored)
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
    return v, {"load": past + [now_part + rest[0]] + rest[1:] + morgen, "base": base0 + base1}, status
