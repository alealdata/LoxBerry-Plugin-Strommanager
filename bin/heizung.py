"""Heizplan nach aktueller und vorhergesagter Außentemperatur.

Je Stunde: Wärmebedarf = Heizgrenze minus Außentemperatur. Eine Luft-Wärmepumpe braucht dafür umso mehr Strom, je kälter es ist.
Das Haus speichert Wärme für einige Stunden, deshalb darf der Bedarf in günstigere oder mildere Stunden vorgezogen werden.
Der Strombedarf je Grad wird aus den Messwerten der Wärmepumpen gelernt (ersatzweise aus dem Verbrauchstrend).
Das Plugin empfiehlt nur; Raumtemperatur und Frostschutz bleiben Sache der Regelung.
"""
import datetime

import advisor

DEFAULTS = {"heiz_enabled": True, "heiz_grenze": 15.0, "heiz_puffer_h": 4.0, "heiz_hub_k": 1.0, "heiz_kw": 0.0, "heiz_luft": True}
FLOATS = {"heiz_grenze": (5, 25), "heiz_puffer_h": (0, 24), "heiz_hub_k": (0, 5), "heiz_kw": (0, 50)}
MIN_TAGE = 5
MIN_N = 250                      # 5-minute points of a complete day
NAH_H = 6.0                      # the difference between measured and forecast temperature fades within these hours
MARGE = 0.05                     # shifting must save at least this share
VERLUST = 0.015                  # of the stored heat per hour

VALUES = [
    ("aussen_min_24h", "Außentemperatur Minimum nächste 24 h", "°C", True),
    ("aussen_mittel_24h", "Außentemperatur Mittel nächste 24 h", "°C", True),
    ("heiz_bedarf_24h_kwh", "Heizung Strombedarf nächste 24 h", "kWh", True),
    ("heiz_bedarf_morgen_kwh", "Heizung Strombedarf morgen", "kWh", True),
    ("heiz_je_grad_kwh", "Heizung Strom je Grad und Tag (gelernt)", "kWh", True),
    ("heiz_noetig", "Heizen nötig in den nächsten 24 h (1/0)", "", True),
    ("heiz_modus", "Heizung (0 absenken, 1 normal, 2 vorheizen)", "", True),
    ("heiz_anhebung_k", "Heizung Sollwert-Verschiebung", "K", True),
    ("heiz_zeit", "Heizung beste Zeit zum Vorheizen", "", False),
]


def cop_rel(temp, luft=True):
    """efficiency compared with 7 °C outside; ground and water heat pumps do not depend on the air"""
    return min(1.4, max(0.5, 1 + 0.027 * (temp - 7))) if luft else 1.0


def temperatures(hourly, measured, now):
    """forecast corrected with the temperature measured now -> {hour start: °C}"""
    first = int(now // 3600) * 3600
    diff = measured - hourly[first] if measured is not None and first in hourly else 0.0
    return {ts: t + diff * max(0.0, 1 - (ts - first) / 3600.0 / NAH_H) for ts, t in hourly.items() if ts >= first}


def learn(days, temps, cfg):
    """-> (kWh electric per degree and day at 7 °C, days used) from the measured heat pumps"""
    xy = xx = 0.0
    n = 0
    for d, e in days.items():
        dev = [x for k, x in (e.get("geraete") or {}).items() if k in ("wp1", "wp2") and x.get("n", 0) >= MIN_N]
        if not dev or temps.get(d) is None or temps[d] >= cfg["heiz_grenze"] - 1:
            continue
        x = (cfg["heiz_grenze"] - temps[d]) / cop_rel(temps[d], cfg["heiz_luft"])
        xy, xx, n = xy + x * sum(sum(q["h"]) for q in dev), xx + x * x, n + 1
    return (xy / xx if n >= MIN_TAGE and xy > 0 else None), n


def demand(temp, k, cfg):
    """heat for one hour, in kWh of electricity at 7 °C"""
    return k * max(0.0, float(cfg["heiz_grenze"]) - temp) / 24.0


def plan(hours, temp, k, stock, cfg):
    """-> (heat needed per hour, heat planned per hour), same units as demand(). stock = heat already stored in the house."""
    need = [demand(temp[h["ts"]], k, cfg) * h["part"] for h in hours]
    full = [demand(temp[h["ts"]], k, cfg) for h in hours]
    mean = sum(full) / len(full)
    room = float(cfg["heiz_puffer_h"]) * mean
    rel = [cop_rel(temp[h["ts"]], cfg["heiz_luft"]) for h in hours]
    top = [(float(cfg["heiz_kw"]) * r if cfg.get("heiz_kw") else max(2 * mean, 1.2 * max(full))) * h["part"] for h, r in zip(hours, rel)]
    kw = [t / r / h["part"] if h["part"] else 0.0 for t, r, h in zip(top, rel, hours)]
    price = [advisor._eff(h, max(0.1, p)) / r for h, p, r in zip(hours, kw, rel)]
    left, run, level = list(need), [0.0] * len(need), [0.0] * len(need)
    ahead = int(round(float(cfg["heiz_puffer_h"])))
    # stored heat replaces the most expensive of the next hours
    for i in sorted(range(min(len(need), ahead)), key=lambda i: -price[i]):
        x = min(left[i], max(0.0, stock))
        left[i], stock = left[i] - x, stock - x
    # every hour takes the cheapest hour before it (or itself); level = heat stored at the end of an hour
    for i, q in enumerate(left):
        for j in sorted(range(max(0, i - ahead), i + 1), key=lambda j: (price[j] * (1 + VERLUST * (i - j)) + (MARGE * abs(price[j]) if j < i else 0.0), -j)):
            if q <= 1e-9:
                break
            space = min([room - level[m] for m in range(j, i)] or [q])
            x = q if j == i else min(q, max(0.0, top[j] - run[j]), max(0.0, space))
            run[j], q = run[j] + x, q - x
            for m in range(j, i):
                level[m] += x
    return need, run


def compute(cfg, hourly, measured, days, temps, offset, book, hours, values, now, times=None):
    """hourly = {hour start: °C}; offset = local minus station temperature; book keeps the stored heat between two runs. -> (values, tips)"""
    v, tips = {}, []
    temp = temperatures(hourly, measured, now)
    next24 = [t for ts, t in sorted(temp.items()) if ts < now + 86400]
    if len(next24) < 12:
        return v, tips
    v["aussen_min_24h"], v["aussen_mittel_24h"] = round(min(next24), 1), round(sum(next24) / len(next24), 1)
    k, _ = learn(days, {d: t + offset for d, t in temps.items()}, cfg)
    if k:
        v["heiz_je_grad_kwh"] = round(k, 2)
    elif values.get("verbrauch_je_grad_kwh"):
        k = values["verbrauch_je_grad_kwh"]
    el = lambda ts: demand(temp[ts], k or 1.0, cfg) / cop_rel(temp[ts], cfg["heiz_luft"])  # noqa: E731
    need24 = [el(ts) for ts in temp if ts < now + 86400]
    v["heiz_noetig"] = int(sum(need24) > 0)
    if k:
        v["heiz_bedarf_24h_kwh"] = round(sum(need24) * 24.0 / len(need24), 1)
        t1 = datetime.date.fromtimestamp(now) + datetime.timedelta(days=1)
        day = [el(ts) for ts in temp if datetime.date.fromtimestamp(ts) == t1]
        if len(day) >= 20:
            v["heiz_bedarf_morgen_kwh"] = round(sum(day) * 24.0 / len(day), 1)
    v["heiz_modus"], v["heiz_anhebung_k"] = 1, 0.0
    rows = []
    for h in hours:
        if h["ts"] not in temp:
            break
        rows.append(h)
    # what the last recommendation has stored in the meantime (unit: hours of today's mean demand, independent of k)
    stock = float(book.get("stand") or 0.0) + float(book.get("rate") or 0.0) * min(1.0, max(0.0, (now - (book.get("ts") or now)) / 3600.0))
    stock = min(float(cfg["heiz_puffer_h"]), max(0.0, stock))
    book.update({"stand": round(stock, 3), "rate": 0.0, "ts": int(now)})
    if len(rows) < 3 or not v["heiz_noetig"] or not cfg.get("heiz_puffer_h"):
        return v, tips
    mean = sum(demand(temp[h["ts"]], k or 1.0, cfg) for h in rows) / len(rows)
    if mean <= 0:
        return v, tips
    need, run = plan(rows, temp, k or 1.0, stock * mean, cfg)
    part = max(rows[0]["part"], 1e-6)
    pre = [h["ts"] for h, n, r in zip(rows, need, run) if r > n * 1.2 + 0.1 * mean * h["part"]]
    if pre:
        v["heiz_zeit"] = advisor.spans(pre, now)
        if times is not None:
            times.append(("Vorheizen", pre))
    full = values.get("last_stufe") == 2
    if rows[0]["ts"] in pre and not full:
        v["heiz_modus"] = 2
    elif run[0] < need[0] * 0.5:
        v["heiz_modus"] = 0
    v["heiz_anhebung_k"] = round((v["heiz_modus"] - 1) * float(cfg["heiz_hub_k"]), 1)
    if v["heiz_modus"] != 1:
        book["rate"] = round((run[0] - need[0]) / mean / part, 3)
    look = "Außen jetzt %s °C, in den nächsten 24 h bis %s °C." % tuple(("%.0f" % (x + 0.0)).replace("-0", "0") if abs(x) < 0.5 else "%.0f" % x for x in (next24[0], min(next24)))
    if v["heiz_modus"] == 2:
        tips.append({"titel": "Heizung: jetzt vorheizen", "aktiv": True, "art": "heizung", "text": "%s Wärme ist %s am günstigsten." % (look, v["heiz_zeit"])})
    elif v["heiz_modus"] == 0:
        tips.append({"titel": "Heizung: absenken möglich", "aktiv": True, "art": "heizung", "text": look + " Das Haus ist vorgeheizt, der Strom gerade teurer."})
    elif pre:
        tips.append({"titel": "Heizung: später vorheizen", "aktiv": False, "art": "heizung", "text": "%s Günstigste Zeit zum Vorheizen: %s." % (look, v["heiz_zeit"])})
    return v, tips
