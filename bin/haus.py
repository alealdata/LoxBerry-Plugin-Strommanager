"""Wie schnell kühlt das Haus aus, wenn nicht geheizt wird?

Modell je Stunde:  ΔT = (Wärme aus dem Estrich / Bedarf je °C − (Heizgrenze + Abweichung − außen)) / Trägheit + Sonne + Rest
„Bedarf je °C“ und Heizgrenze stammen aus der Heizkennlinie (heizbedarf.py). Zu lernen bleiben nur Trägheit (Stunden),
Wirkung der Sonne (°C je kWh PV) und ein fester Rest. Ohne diese Verbindung wäre das Ergebnis Zufall: Heizstrom und
Kälte hängen fast fest zusammen. Der Estrich gibt seine Wärme verzögert ab (LAG Stunden).
Verwendet wird das Ergebnis nur, wenn es die jeweils unbekannte Hälfte der Daten besser vorhersagt als „bleibt gleich“.
"""
import datetime
import math

STEP, EVERY, LAG = 12, 3, 4.0            # hours per change, distance of the starts, delay of the screed
MIN_ROWS = 100                           # about two weeks
TAU = (30.0, 1500.0)
BESSER = 0.95
KEEP = 70
STUNDEN = 48

DEFAULTS = {"raum_min": 21.0}
FLOATS = {"raum_min": (10, 25)}
VALUES = [
    ("haus_traegheit_h", "Haus Trägheit (Zeitkonstante)", "h", True),
    ("haus_aenderung_24h", "Haus Temperaturänderung in 24 h ohne Heizung", "°C", True),
    ("haus_temp_12h", "Haus Temperatur in 12 h ohne Heizung", "°C", True),
    ("haus_temp_24h", "Haus Temperatur in 24 h ohne Heizung", "°C", True),
    ("haus_haelt_h", "Haus bleibt ohne Heizung warm genug", "h", True),
    ("haus_haelt_bis", "Haus bleibt ohne Heizung warm genug bis", "", False),
    ("aussen_trend_24h", "Außentemperatur Trend (nächste gegen letzte 24 h)", "°C", True),
]


def _de(x, d=1):
    return ("%.*f" % (d, x)).replace(".", ",").replace("-", "−")


def _line(rows):
    """{date: [24]} -> {hours since 1970, local: value}"""
    out = {}
    for d, row in rows.items():
        base = datetime.date.fromisoformat(d).toordinal() * 24
        out.update((base + h, float(x)) for h, x in enumerate(row or []) if x is not None)
    return out


def _solve(rows):
    """least squares, three unknowns"""
    m = [[sum(x[i] * x[j] for x, _ in rows) + (1e-9 if i == j else 0.0) for j in range(3)] + [sum(x[i] * y for x, y in rows)] for i in range(3)]
    for i in range(3):
        p = max(range(i, 3), key=lambda k: abs(m[k][i]))
        m[i], m[p] = m[p], m[i]
        if abs(m[i][i]) < 1e-12:
            return None
        for k in range(3):
            if k != i:
                f = m[k][i] / m[i][i]
                m[k] = [a - f * b for a, b in zip(m[k], m[i])]
    return [m[i][3] / m[i][i] for i in range(3)]


def learn(room, out, strom, pv, curve):
    """{date: [24]} each: °C inside, °C outside, kWh heating, kWh PV; curve = heizbedarf.learn().
    -> {"tau" h, "pv" °C per kWh, "rest" °C per hour, "ref" °C, "fehler" °C in 12 h, "n"} or None"""
    if not curve or not curve["k"] > 0:
        return None
    t, a, s, p = _line(room), _line(out), _line(strom), _line(pv)
    kh, base, q, x = curve["k"] / 24.0, curve["b"] / 24.0, {}, None
    for h in sorted(s):
        e = max(0.0, s[h] - base)
        x = e if x is None else x + (e - x) / LAG
        q[h] = x
    both = [h for h in t if h in a and h in q and (not p or h in p)]
    if len(both) < 200:
        return None
    ref, rows = sum(t[h] for h in both) / len(both), []
    known = set(both)
    for h in sorted(both):
        span = range(h, h + STEP)
        if h % EVERY == 0 and h + STEP in t and all(i in known for i in span):
            rows.append(([sum(q[i] / kh - (curve["g"] + t[i] - ref - a[i]) for i in span), sum(p.get(i, 0.0) for i in span), float(STEP)], t[h + STEP] - t[h]))
    if len(rows) < MIN_ROWS:
        return None
    half, wrong, same = len(rows) // 2, 0.0, 0.0
    for known_part, test in ((rows[:half], rows[half:]), (rows[half:], rows[:half])):
        c = _solve(known_part)
        if not c or not c[0] > 0:
            return None
        wrong += sum((sum(i * j for i, j in zip(c, r)) - y) ** 2 for r, y in test)
        same += sum(y * y for _, y in test)
    c = _solve(rows)
    if not c or not 1 / TAU[1] <= c[0] <= 1 / TAU[0] or wrong > BESSER ** 2 * same:
        return None
    return {"tau": round(1 / c[0], 1), "pv": round(min(0.2, max(0.0, c[1])), 4), "rest": round(c[2], 4), "ref": round(ref, 2), "fehler": round(math.sqrt(wrong / len(rows)), 2), "n": len(rows)}


def shift(record, forecast):
    """how much warmer the recorded outside temperature is than the forecast place, °C"""
    a, b = _line(record), _line(forecast)
    x = [a[h] - b[h] for h in sorted(a) if h in b][-168:]
    return sum(x) / len(x) if len(x) >= 12 else 0.0


def last_day(forecast, now):
    """°C outside of the last 24 hours"""
    line = _line(forecast)
    dt = datetime.datetime.fromtimestamp(now)
    h = dt.toordinal() * 24 + dt.hour
    return [line[i] for i in range(h - 24, h) if i in line]


def course(model, curve, start, temps, pv, inside=None):
    """no heating from now on. start = °C now, temps = [°C outside per hour], pv = [kWh per hour], inside = last recorded °C.
    -> [°C at the end of each hour]"""
    dev = (inside if inside is not None else model["ref"]) - model["ref"]
    t, out = start, []
    q = max(0.0, curve["g"] - temps[0]) if temps else 0.0                 # the screed is about as warm as this weather needs
    for a, p in zip(temps, pv):
        d = (q - (curve["g"] + dev - a)) / model["tau"] + model["pv"] * p + model["rest"]
        q *= 1 - 1 / LAG
        t, dev = t + d, dev + d
        out.append(t)
    return out


def compute(cfg, model, curve, raum, inside, temps, pv, past, now):
    """temps, pv = forecast from the current hour on; past = [°C of the last 24 h]. -> (values, tips, line for the chart)"""
    v, tips = {}, []
    if len(temps) >= 24 and len(past) >= 18:
        v["aussen_trend_24h"] = round(sum(temps[:24]) / 24 - sum(past) / len(past), 1)
    if not model or not curve or len(temps) < 24:
        return v, tips, None
    temps, pv = temps[:STUNDEN], (list(pv) + [0.0] * STUNDEN)[:STUNDEN]
    begin = raum if raum is not None else inside
    v["haus_traegheit_h"] = round(model["tau"])
    if begin is None:
        return v, tips, None
    line = course(model, curve, begin, temps, pv, inside)
    v["haus_aenderung_24h"] = round(line[23] - begin, 1)
    v["haus_temp_12h"], v["haus_temp_24h"] = round(line[11], 1), round(line[23], 1)
    least = float(cfg["raum_min"])
    below = next((i for i, x in enumerate(line) if x < least), None)
    v["haus_haelt_h"] = 0 if begin < least else len(line) if below is None else below
    if begin < least:
        v["haus_haelt_bis"] = "schon darunter"
    elif below is None:
        v["haus_haelt_bis"] = "länger als %d h" % len(line)
    else:
        end = datetime.datetime.fromtimestamp(now + below * 3600)
        v["haus_haelt_bis"] = ("heute " if end.date() == datetime.date.fromtimestamp(now) else "morgen " if (end.date() - datetime.date.fromtimestamp(now)).days == 1 else "übermorgen ") + end.strftime("%H:00")
    cold = curve["g"] > sum(temps[:24]) / 24
    if cold:
        trend = v.get("aussen_trend_24h")
        text = "Ohne Heizung wird es in 24 h um %s °C %s, dann sind es %s °C." % (_de(abs(line[23] - begin)), "kühler" if line[23] <= begin else "wärmer", _de(line[23]))
        if trend is not None:
            text += " Draußen %s." % ("bleibt es etwa gleich" if abs(trend) < 1 else "wird es im Mittel um %s °C %s" % (_de(abs(trend)), "wärmer" if trend > 0 else "kälter"))
        if begin >= least:
            text += " Über %s °C bleibt es %s." % (_de(least, 0 if least == int(least) else 1), v["haus_haelt_bis"] if below is None else "bis " + v["haus_haelt_bis"])
        tips.append({"titel": "Haus: hält die Wärme" if begin >= least else "Haus: unter der Mindesttemperatur", "aktiv": False, "art": "heizung", "text": text})
    return v, tips, {"innen": [begin] + line, "aussen": temps, "min": least, "fehler": model["fehler"]}
