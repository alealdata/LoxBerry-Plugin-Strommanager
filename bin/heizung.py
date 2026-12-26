"""Heizplan nach aktueller und vorhergesagter Außentemperatur.

Je Stunde: Strombedarf = k · (Heizgrenze − Außentemperatur) / 24. Die Kennlinie kommt aus heizbedarf.py (gemessener Strom der Wärmepumpen),
ersatzweise aus dem Verbrauchstrend. Der Estrich speichert Wärme für einige Stunden, deshalb darf der Bedarf in günstigere Stunden vorgezogen
werden; bei einer Luft-Wärmepumpe auch in mildere, weil sie dann mehr Wärme je kWh Strom liefert.
Das Plugin empfiehlt nur; Raumtemperatur und Frostschutz bleiben Sache der Regelung.
"""
import datetime

import advisor
import fahrplan

DEFAULTS = {"heiz_enabled": True, "heiz_grenze": 15.0, "heiz_puffer_h": 4.0, "heiz_hub_k": 1.0, "heiz_kw": 0.0, "heiz_luft": True, "heiz_cop": 4.0, "estrich_m2": 0.0, "estrich_cm": 6.5, "raum_max": 24.0, "heiz_gelernt": True}
FLOATS = {"heiz_grenze": (5, 25), "heiz_puffer_h": (0, 24), "heiz_hub_k": (0, 5), "heiz_kw": (0, 50), "heiz_cop": (1, 8), "estrich_m2": (0, 2000), "estrich_cm": (2, 15), "raum_max": (15, 30)}
ESTRICH_KWH = 0.0056              # heat of 1 m² screed, 1 cm thick, per K
NAH_H = 6.0                      # the difference between measured and forecast temperature fades within these hours
MARGE = 0.05                     # shifting must save at least this share
BAND = 0.5                       # °C the rooms may swing while expensive hours are bridged
VERLUST = 0.015                  # of the stored heat per hour

VALUES = [
    ("aussen_min_24h", "Außentemperatur Minimum nächste 24 h", "°C", True),
    ("aussen_mittel_24h", "Außentemperatur Mittel nächste 24 h", "°C", True),
    ("heiz_bedarf_24h_kwh", "Heizung Strombedarf nächste 24 h", "kWh", True),
    ("heiz_bedarf_morgen_kwh", "Heizung Strombedarf morgen", "kWh", True),
    ("heiz_noetig", "Heizen nötig in den nächsten 24 h (1/0)", "", True),
    ("heiz_modus", "Heizung (0 absenken, 1 normal, 2 vorheizen)", "", True),
    ("heiz_anhebung_k", "Heizung Sollwert-Verschiebung", "K", True),
    ("heiz_plan_kw", "Heizung geplante Leistung jetzt", "kW", True),
    ("heiz_vorheizen_kwh", "Heizung Strom zum Vorheizen (geplant)", "kWh", True),
    ("heiz_puffer_gelernt_h", "Haus hält die Wärme (gelernt)", "h", True),
    ("estrich_kwh", "Estrich gespeicherte Wärme", "kWh", True),
    ("estrich_proz", "Estrich Füllstand", "%", True),
    ("estrich_max_kwh", "Estrich Speichergröße (Wärme)", "kWh", True),
    ("raum_temp", "Raumtemperatur (für das Vorheizen)", "°C", True),
    ("heiz_zeit", "Heizung beste Zeit zum Vorheizen", "", False),
]


def cop_rel(temp, luft=True):
    """efficiency compared with 7 °C outside; ground and water heat pumps do not depend on the air"""
    return min(1.4, max(0.5, 1 + 0.027 * (temp - 7))) if luft else 1.0


def temperatures(hourly, measured, now):
    """forecast corrected with the temperature measured now -> {hour start: °C}"""
    first = int(now // 3600) * 3600
    if first not in hourly and first + 3600 in hourly:                   # the forecast often starts with the next hour
        hourly = {**hourly, first: hourly[first + 3600] if measured is None else measured}
    diff = measured - hourly[first] if measured is not None and first in hourly else 0.0
    return {ts: t + diff * max(0.0, 1 - (ts - first) / 3600.0 / NAH_H) for ts, t in hourly.items() if ts >= first}


def demand(temp, k, cfg):
    """heat for one hour, in kWh of electricity at 7 °C (the measured line already contains the poorer efficiency in the cold)"""
    return k * max(0.0, float(cfg["heiz_grenze"]) - temp) / 24.0 * cop_rel(temp, cfg["heiz_luft"])


def capacity(cfg, mean):
    """heat the screed takes, same unit as demand(); mean = mean demand per hour"""
    if cfg.get("estrich_m2"):
        return float(cfg["estrich_m2"]) * float(cfg["estrich_cm"]) * ESTRICH_KWH * float(cfg.get("estrich_k") or cfg["heiz_hub_k"]) / float(cfg["heiz_cop"])
    return float(cfg["heiz_puffer_h"]) * mean


def plan(hours, temp, k, stock, cfg):
    """-> (heat needed per hour, heat planned per hour), same units as demand(). stock = heat already stored in the house."""
    need = [demand(temp[h["ts"]], k, cfg) * h["part"] for h in hours]
    full = [demand(temp[h["ts"]], k, cfg) for h in hours]
    mean = sum(full) / len(full)
    room = capacity(cfg, mean) * cfg.get("raum_frei", 1.0)
    rel = [cop_rel(temp[h["ts"]], cfg["heiz_luft"]) for h in hours]
    top = [(float(cfg["heiz_kw"]) * r if cfg.get("heiz_kw") else max(2 * mean, 1.2 * max(full))) * h["part"] for h, r in zip(hours, rel)]
    # shifted heat must not raise the quarter-hour peak
    top = [max(n, min(t, n + max(0.0, h["platz"]) * r * h["part"])) if h.get("platz") is not None else t for h, n, t, r in zip(hours, need, top, rel)]
    kw = [t / r / h["part"] if h["part"] else 0.0 for t, r, h in zip(top, rel, hours)]
    price = [advisor._eff(h, max(0.1, p)) / r for h, p, r in zip(hours, kw, rel)]
    house, loss, extra = cfg.get("haus"), VERLUST, [1.0] * len(hours)
    if house:                                                          # learned: how long the heat stays, and what a warmer flow costs
        loss = 1.0 / house["tau"]
        extra = [1 + 0.025 * house["vorlauf"] * max(0.0, p - f / r) / (k / 24.0) for p, f, r in zip(kw, full, rel)]
    left, run, level = list(need), [0.0] * len(need), [0.0] * len(need)
    ahead = int(round(float(cfg["heiz_puffer_h"])))
    # stored heat replaces the most expensive of the next hours
    for i in sorted(range(min(len(need), ahead)), key=lambda i: -price[i]):
        x = min(left[i], max(0.0, stock))
        left[i], stock = left[i] - x, stock - x
    # every hour takes the cheapest hour before it (or itself); level = heat stored at the end of an hour
    for i, q in enumerate(left):
        for j in sorted(range(max(0, i - ahead), i + 1), key=lambda j: (price[j] * (extra[j] if j < i else 1.0) * (1 + loss * (i - j)) + (MARGE * abs(price[j]) if j < i else 0.0), -j)):
            if q <= 1e-9:
                break
            space = min([room - level[m] for m in range(j, i)] or [q])
            x = q if j == i else min(q, max(0.0, top[j] - run[j]), max(0.0, space))
            run[j], q = run[j] + x, q - x
            for m in range(j, i):
                level[m] += x
    return need, run


def compute(cfg, hourly, measured, curve, book, hours, values, now, times=None, lauf=None, out=None, kw=None, messung=None, raum=None, haus=None):
    """hourly = {hour start: °C}; curve = heizbedarf.learn() or None; book keeps the stored heat between two runs; kw = measured power of the
    heat pump; messung = level of the screed from estrich.compute();
    haus = {"tau" h, "vorlauf"}: learned, replaces heiz_puffer_h;
    raum = °C in the rooms: less preheating within the last degree below raum_max, none above. `out` gets the plan: {"h": {hour: kW}, "mehr": {hour: additional kW}, "pegel": [(ts, kWh heat)], "voll": kWh}. -> (values, tips)"""
    v, tips = {}, []
    cfg = dict(cfg, heiz_kw=cfg.get("heiz_kw") or kw or 0.0, estrich_k=messung["hub"] if messung else None)
    if raum is not None:
        v["raum_temp"] = round(raum, 1)
        cfg["raum_frei"] = min(1.0, max(0.0, float(cfg.get("raum_max") or 24) - raum))
    warm = cfg.get("raum_frei") == 0
    if haus and curve and cfg.get("heiz_gelernt"):
        cold = [t for ts, t in sorted(temperatures(hourly, measured, now).items()) if ts < now + 86400]
        cold = curve["g"] - sum(cold) / len(cold) if cold else 0.0
        if cold > 0:
            cfg.update(haus=haus, heiz_puffer_h=round(min(24.0, max(2.0, BAND * haus["tau"] / cold)), 1))
            v["heiz_puffer_gelernt_h"] = cfg["heiz_puffer_h"]
    temp = temperatures(hourly, measured, now)
    next24 = [t for ts, t in sorted(temp.items()) if ts < now + 86400]
    if len(next24) < 12:
        return v, tips
    v["aussen_min_24h"], v["aussen_mittel_24h"] = round(min(next24), 1), round(sum(next24) / len(next24), 1)
    k = None
    if curve:
        k, cfg["heiz_grenze"] = curve["k"] * curve.get("faktor", 1.0), curve["g"]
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
        rows.append(h if k else {x: y for x, y in h.items() if x != "platz"})      # without a known demand there are no kW
    # what the last recommendation has stored in the meantime (unit: hours of today's mean demand, independent of k)
    stock = float(book.get("stand") or 0.0) + float(book.get("rate") or 0.0) * min(1.0, max(0.0, (now - (book.get("ts") or now)) / 3600.0))
    mean = sum(demand(temp[h["ts"]], k or 1.0, cfg) for h in rows) / len(rows) if rows else 0.0
    full_h = capacity(cfg, mean) / mean if mean > 0 else 0.0             # hours the full screed lasts
    stock = min(full_h, max(0.0, stock)) if messung is None else full_h * messung["anteil"]
    book.update({"stand": round(stock, 3), "rate": 0.0, "ts": int(now)})
    if len(rows) < 3 or not v["heiz_noetig"] or not cfg.get("heiz_puffer_h"):
        return v, tips
    if mean <= 0 or full_h <= 0:
        return v, tips
    need, run = plan(rows, temp, k or 1.0, stock * mean, cfg)
    part = max(rows[0]["part"], 1e-6)
    pre = [h["ts"] for h, n, r in zip(rows, need, run) if r > n * 1.2 + 0.1 * mean * h["part"]]
    ran, least = fahrplan.running(lauf, "heizung", now), fahrplan.least(cfg, "lauf_heiz_h")
    hold = ran is not None and ran < least and not warm and rows[0]["ts"] not in pre      # just started: keep going
    if hold:
        pre.insert(0, rows[0]["ts"])
    pre = [ts for b in fahrplan.blocks(pre) if len(b) >= least or (b[0] == rows[0]["ts"] and ran is not None) for ts in b]      # too short to be worth a start
    kws = [r / cop_rel(temp[h["ts"]], cfg["heiz_luft"]) / max(0.05, h["part"]) for h, r in zip(rows, run)]
    more = {h["ts"]: max(0.0, x - n / cop_rel(temp[h["ts"]], cfg["heiz_luft"]) / max(0.05, h["part"])) for h, x, n in zip(rows, kws, need) if h["ts"] in pre}
    if k:
        heat, level, b = float(cfg["heiz_cop"]), [(now, stock * mean)], stock * mean
        for h, n, r in zip(rows, need, run):
            b = max(0.0, b + r - n)
            level.append((h["ts"] + 3600, b))
        v["heiz_plan_kw"], v["heiz_vorheizen_kwh"] = round(kws[0], 2), round(sum(x * h["part"] for h in rows for ts, x in more.items() if ts == h["ts"]), 1)
        v["estrich_max_kwh"] = round(full_h * mean * heat, 1)
        v["estrich_kwh"], v["estrich_proz"] = round(stock * mean * heat, 1), round(100 * stock / full_h)
        if out is not None:
            out.update(h={h["ts"]: round(x, 2) for h, x in zip(rows, kws)}, mehr=more, pegel=[(ts, x * heat) for ts, x in level], voll=full_h * mean * heat,
                       kwh=sum(x * h["part"] for h, x in zip(rows, kws)))
    if pre:
        v["heiz_zeit"] = advisor.spans(pre, now)
        if times is not None:
            e = sum(more[h["ts"]] * h["part"] for h in rows if h["ts"] in more) if k else 0.0
            ct = sum(more[h["ts"]] * h["part"] * advisor._eff(advisor.real(h), max(0.1, more[h["ts"]])) for h in rows if h["ts"] in more) / e if e > 0.05 else None
            times.append(("Vorheizen", pre, {"kw": max(kws[i] for i, h in enumerate(rows) if h["ts"] in pre), "kwh": e, "ct": ct} if k else {}))
    full = values.get("last_stufe") == 2
    if rows[0]["ts"] in pre and not full:
        v["heiz_modus"] = 2
    elif run[0] < need[0] * 0.5:
        v["heiz_modus"] = 0
    fahrplan.mark(lauf, "heizung", v["heiz_modus"] == 2, now)
    v["heiz_anhebung_k"] = round((v["heiz_modus"] - 1) * float(cfg["heiz_hub_k"]), 1)
    if v["heiz_modus"] != 1:
        book["rate"] = 0.5 if hold and v["heiz_modus"] == 2 else round((run[0] - need[0]) / mean / part, 3)
    look = "Außen jetzt %s °C, in den nächsten 24 h bis %s °C." % tuple(("%.0f" % (x + 0.0)).replace("-0", "0") if abs(x) < 0.5 else "%.0f" % x for x in (next24[0], min(next24)))
    if v["heiz_modus"] == 2:
        tips.append({"titel": "Heizung: jetzt vorheizen", "aktiv": True, "art": "heizung", "text": "%s Wärme ist %s am günstigsten." % (look, v["heiz_zeit"])})
    elif v["heiz_modus"] == 0:
        tips.append({"titel": "Heizung: absenken möglich", "aktiv": True, "art": "heizung", "text": look + " Das Haus ist vorgeheizt, der Strom gerade teurer."})
    elif warm:
        tips.append({"titel": "Heizung: nicht vorheizen", "aktiv": False, "art": "heizung", "text": "%s In den Räumen sind es schon %s °C." % (look, ("%.1f" % raum).replace(".", ","))})
    elif pre:
        tips.append({"titel": "Heizung: später vorheizen", "aktiv": False, "art": "heizung", "text": "%s Günstigste Zeit zum Vorheizen: %s." % (look, v["heiz_zeit"])})
    return v, tips
