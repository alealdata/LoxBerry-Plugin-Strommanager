"""Heizbedarf in kWh aus dem Stromzähler der Wärmepumpen, im Zusammenhang mit der Außentemperatur.

Je Tag ein Punkt: Tagesmittel außen und gemessener Strom. Daraus die Kennlinie  kWh = Grundlast + k · (Heizgrenze − Temperatur).
Hat der gewählte Loxone-Zähler eine Aufzeichnung (Statistik), kommen die vergangenen Monate gleich von dort,
sonst wächst die Reihe mit den eigenen Messwerten. Neuere Tage zählen mehr.
"""
import datetime
import struct

KEEP, KEEP_H = 400, 70
MIN_TAGE = 7
MIN_N = 250                      # 5-minute points of a complete day
SPANNE = 6.0                     # °C between the warmest and coldest day; with less only the slope is learned
WARM = 20.0                      # hotter days do not count (cooling)
HALBWERT = 45.0
BACK_DAYS = 200
EVERY = 6 * 3600
PUMPS = ("wp1", "wp2")

VALUES = [
    ("heiz_je_grad_kwh", "Heizung Strom je Grad und Tag (gelernt)", "kWh", True),
    ("heiz_grenze_gelernt", "Heizung beginnt unter (gelernt)", "°C", True),
    ("heiz_abw_kwh", "Heizbedarf mittlere Abweichung je Tag", "kWh", True),
    ("heiz_tage", "Heizbedarf gelernte Tage", "", True),
    ("heiz_gestern_kwh", "Heizung Strom gestern", "kWh", True),
    ("heiz_gestern_soll_kwh", "Heizung Strom gestern laut Kennlinie", "kWh", True),
    ("heiz_saison_kwh", "Heizung Strom seit 1. Juli", "kWh", True),
    ("heiz_woche_abw_proz", "Heizung Strom letzte 7 Tage gegen Kennlinie", "%", True),
]


def parse_statistic(raw, factor=1.0):
    """answer of getStatistic (…/diff/…/hour/…): records of uint32 seconds + double -> {date: [24 kWh]}"""
    if raw[:1] == b"{" or len(raw) % 12:
        raise ValueError("Der Zähler hat in Loxone keine Aufzeichnung")
    out = {}
    for ts, x in struct.iter_unpack("<Id", raw):
        if not 0 <= x * factor < 100:                                   # also skips NaN and a changed meter
            continue
        dt = datetime.datetime.fromtimestamp(ts)
        out.setdefault(dt.date().isoformat(), [0.0] * 24)[dt.hour] += x * factor
    return out


def add(store, hours, today):
    """{date: [24 kWh]} -> store; days before the recording started are all zero and are left out"""
    tage, h = store.setdefault("tage", {}), store.setdefault("h", {})
    started = bool(tage)
    for d in sorted(hours):
        if d >= today or not (started or sum(hours[d]) > 0):
            continue
        started = True
        tage[d], h[d] = round(sum(hours[d]), 2), [round(x, 3) for x in hours[d]]
    for part, n in ((tage, KEEP), (h, KEEP_H)):
        for d in sorted(part)[:-n]:
            part.pop(d)


def own(days, keys=PUMPS):
    """complete days of the own measurement -> {date: [24 kWh]}"""
    out = {}
    for d, e in days.items():
        dev = [x for k, x in (e.get("geraete") or {}).items() if k in keys and x.get("n", 0) >= MIN_N]
        if dev:
            out[d] = [sum(x["h"][i] for x in dev) for i in range(24)]
    return out


def expected(curve, temp):
    """electricity of one day at this mean temperature according to the line, kWh"""
    return curve["b"] + curve["k"] * max(0.0, curve["g"] - temp)


def learn(tage, temps, grenze):
    """-> {"k": kWh per degree and day, "g": heating starts below (°C), "b": use without heating, "n", "abw": mean error, "punkte": [(°C, kWh, date)]} or None"""
    pts = [(temps[d], x, d) for d, x in sorted(tage.items()) if temps.get(d) is not None and temps[d] <= WARM and not (x < 0.1 and temps[d] < 5)]
    if len(pts) < MIN_TAGE or not any(x > 0.1 for _, x, _ in pts):
        return None
    last = datetime.date.fromisoformat(pts[-1][2])
    w = [0.5 ** ((last - datetime.date.fromisoformat(d)).days / HALBWERT) for _, _, d in pts]
    mild = sorted(x for t, x, _ in pts if t >= max(17.0, grenze + 1))
    b = mild[len(mild) // 2] if len(mild) >= 5 else 0.0                 # e.g. hot water on the same meter
    span = max(t for t, _, _ in pts) - min(t for t, _, _ in pts)
    best = None
    for g in ([x / 2.0 for x in range(24, 45)] if span >= SPANNE else [grenze]):
        xs = [max(0.0, g - t) for t, _, _ in pts]
        xx = sum(a * x * x for a, x in zip(w, xs))
        if xx <= 0:
            continue
        k = sum(a * x * (y - b) for a, x, (_, y, _) in zip(w, xs, pts)) / xx
        err = sum(a * (y - b - k * x) ** 2 for a, x, (_, y, _) in zip(w, xs, pts))
        if k > 0 and (best is None or err < best[0]):
            best = (err, g, k)
    if not best:
        return None
    c = {"k": best[2], "g": best[1], "b": b, "n": len(pts), "punkte": pts}
    # the last week against the line: wind, more warmth wanted, holidays
    week = pts[-7:]
    soll = sum(expected(c, t) for t, _, _ in week)
    c["faktor"] = min(1.4, max(0.7, sum(y for _, y, _ in week) / soll)) if len(pts) >= 21 and soll > 7 and (last - datetime.date.fromisoformat(week[0][2])).days <= 10 else 1.0
    c["abw"] = sum(a * abs(expected(c, t) - y) for a, (t, y, _) in zip(w, pts)) / sum(w)
    return c


def power(store):
    """what the heat pumps draw while running: upper end of the hourly values, kW"""
    x = sorted(v for row in (store.get("h") or {}).values() for v in row if v > 0.2)
    return x[int(len(x) * 0.95)] if len(x) >= 30 else None


def hourly(curve, temps_h, means, start):
    """electricity for heating per hour of today and tomorrow; temps_h = {hour start: °C}, means = [today, tomorrow]"""
    out = []
    for i in range(48):
        t = temps_h.get(start + i * 3600, means[i // 24])
        out.append(0.0 if t is None else curve["k"] * curve.get("faktor", 1.0) * max(0.0, curve["g"] - t) / 24.0)
    return out


def compute(store, curve, temps, today):
    v, tage = {}, store.get("tage") or {}
    yes = (today - datetime.timedelta(days=1)).isoformat()
    if yes in tage:
        v["heiz_gestern_kwh"] = round(tage[yes], 1)
    begin = datetime.date(today.year - (today.month < 7), 7, 1).isoformat()
    season = [x for d, x in tage.items() if d >= begin]
    if season:
        v["heiz_saison_kwh"] = round(sum(season))
    if curve:
        v.update(heiz_je_grad_kwh=round(curve["k"], 2), heiz_grenze_gelernt=round(curve["g"], 1), heiz_abw_kwh=round(curve["abw"], 1), heiz_tage=curve["n"])
        if temps.get(yes) is not None:
            v["heiz_gestern_soll_kwh"] = round(expected(curve, temps[yes]), 1)
        week = [d for d in sorted(tage)[-7:] if temps.get(d) is not None]
        soll = sum(expected(curve, temps[d]) for d in week)
        if len(week) >= 5 and soll > 1:
            v["heiz_woche_abw_proz"] = round(sum(tage[d] for d in week) / soll * 100 - 100)
    return v
