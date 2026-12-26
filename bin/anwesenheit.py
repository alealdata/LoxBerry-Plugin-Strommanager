"""Anwesenheit für die Prognosen: freie Tage, wie lange der jetzige Zustand gilt und wieviel Warmwasser gebraucht wird.

Warmwasser: Aus Strom und Speichertemperatur folgt für jede Stunde, um wieviel °C der Speicher durch Zapfen und Stillstand
gefallen wäre. Gelernt wird das je Stunde, getrennt nach Werktagen und freien Tagen. Ist niemand zuhause, bleibt nur der
Stillstandsverlust; sind mehr oder weniger Personen da als üblich, ändert sich der gezapfte Teil im gleichen Verhältnis.
"""
import datetime

TAGE, MIN_TAGE = 42, 10
MISCHEN = 4                      # days until a kind of day counts half against the mean of all days
KURZ_H, LANG_H, MAX_H = 3, 14, 48     # absent longer than LANG_H: a journey, it will last about as long again
PERSONEN = (0.4, 2.0)


def feiertage(year):
    """public holidays in Austria -> {date}"""
    a, b, c = year % 19, year // 100, year % 100                       # Easter (Gauss/Meeus)
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    easter = datetime.date(year, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1)
    out = {easter + datetime.timedelta(days=x) for x in (1, 39, 50, 60)}
    return out | {datetime.date(year, mo, d) for mo, d in ((1, 1), (1, 6), (5, 1), (8, 15), (10, 26), (11, 1), (12, 8), (12, 25), (12, 26))}


def frei(day):
    """weekend or public holiday"""
    d = datetime.date.fromisoformat(day) if isinstance(day, str) else day
    return d.weekday() >= 5 or d in feiertage(d.year)


def dauer(history, state, now):
    """hours the present state is taken to last"""
    if state is None or state:
        return KURZ_H
    dt, gone = datetime.datetime.fromtimestamp(now), 0
    for i in range(1, MAX_H + 1):
        t = dt - datetime.timedelta(hours=i)
        s = (((history or {}).get(t.date().isoformat()) or {}).get("anwesend") or [None] * 24)[t.hour]
        if s:
            break
        if s is not None:
            gone = i
    return gone if gone >= LANG_H else KURZ_H


def learn(temp, strom, per_k, history, today):
    """{date: [24 °C]}, {date: [24 kWh]}, kWh per °C -> {"leer": °C per hour without use, "zapfen": {False|True: [24 °C]}, "da": {...: [24 share]}, "tage"} or None"""
    if not per_k:
        return None
    old, idle, rows, da = (today - datetime.timedelta(days=TAGE)).isoformat(), [], {}, {}
    seen = set()
    for d in sorted(strom or {}):
        t = (temp or {}).get(d)
        if not old <= d < today.isoformat() or not t:
            continue
        nxt = (temp.get((datetime.date.fromisoformat(d) + datetime.timedelta(days=1)).isoformat()) or [None])[0]
        line, home = list(t) + [nxt], ((history or {}).get(d) or {}).get("anwesend") or [None] * 24
        for h in range(24):
            if line[h] is None or line[h + 1] is None or strom[d][h] is None:
                continue
            fall = strom[d][h] / per_k - (line[h + 1] - line[h])
            if strom[d][h] < 0.02 and -0.2 <= fall <= 3:
                idle.append(fall)
            seen.add(d)
            da.setdefault((frei(d), h), []).append(home[h])
            if home[h] is None or home[h]:
                rows.setdefault((frei(d), h), []).append(fall)
    if len(seen) < MIN_TAGE or len(idle) < 30:
        return None
    idle.sort()
    leer = max(0.0, idle[len(idle) // 2])
    mean = [sum(x) / len(x) if x else leer for x in (rows.get((False, h), []) + rows.get((True, h), []) for h in range(24))]
    use, share = {}, {}
    for f in (False, True):
        raw = [(sum(rows.get((f, h), [])) + MISCHEN * mean[h]) / (len(rows.get((f, h), [])) + MISCHEN) - leer for h in range(24)]
        use[f] = [max(0.0, (raw[h - 1] + 2 * raw[h] + raw[(h + 1) % 24]) / 4) for h in range(24)]
        share[f] = []
        for h in range(24):
            x = da.get((f, h), [])
            known = [s for s in x if s is not None]
            share[f].append(sum(known) / len(known) if len(known) >= 7 and 2 * len(known) >= len(x) else 1.0)
    return {"leer": leer, "zapfen": use, "da": share, "tage": len(seen)}


def expected(profile, today, hour, state, hold, ratio=1.0):
    """°C the tank loses in each of the 48 hours from today 0:00. ratio = persons at home against the usual number"""
    out = []
    for i in range(48):
        f, h = frei(today + datetime.timedelta(days=i // 24)), i % 24
        x = profile["zapfen"][f][h]
        if state is not None and hour <= i < hour + hold:
            x *= min(PERSONEN[1], max(PERSONEN[0], ratio)) if state else 0.0
        else:
            x *= profile["da"][f][h]
        out.append(profile["leer"] + x)
    return out


def persons(history):
    """adds "viele" (more persons at home than usual, 1/0) to the history -> usual number while somebody is at home, or None"""
    seen = [x for f in history.values() for x in f.get("zahl") or [] if x]
    if len(seen) < 48:
        return None
    mean = sum(seen) / len(seen)
    for f in history.values():
        if f.get("zahl"):
            f["viele"] = [None if not x else int(x > mean) for x in f["zahl"]]
    return mean
