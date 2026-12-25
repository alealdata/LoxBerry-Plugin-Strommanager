"""PV-Prognose aus Solcast (Plugin PV Solcast NG) und Fronius Solar.web.

Beide Quellen kennen den Zustand der Anlage nicht (Schnee auf den Modulen, Verschattung). Darum wird jede Prognose
mit dem Verhältnis Ist/Prognose der letzten zwei Tage korrigiert. Rücktest an der echten Anlage (Nov/Dez 2026,
mit Schneephase): mittlerer Fehler 3,4 statt 12,2 kWh pro Tag; längere Fenster waren durchwegs schlechter.
"""
import datetime
import json
import os

KORREKTUR_TAGE = 2
FAKTOR_MIN, FAKTOR_MAX = 0.05, 1.3
KEEP_DAYS = 60

PV_VALUES = [
    ("pv_prognose_heute_kwh", "PV-Prognose heute (korrigiert)", "kWh", True),
    ("pv_prognose_rest_kwh", "PV-Prognose Rest heute (korrigiert)", "kWh", True),
    ("pv_prognose_morgen_kwh", "PV-Prognose morgen (korrigiert)", "kWh", True),
    ("pv_korrektur_proz", "PV-Korrektur aus den letzten Tagen", "%", True),
]
SOLCAST_VALUES = [
    ("solcast_heute_kwh", "Solcast heute", "kWh", True),
    ("solcast_morgen_kwh", "Solcast morgen", "kWh", True),
    ("solcast_heute_min_kwh", "Solcast heute vorsichtig (P10)", "kWh", True),
    ("solcast_heute_max_kwh", "Solcast heute optimistisch (P90)", "kWh", True),
]


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _hours(raw):
    try:
        h = [max(0.0, float(x or 0)) for x in raw]
    except (TypeError, ValueError):
        return None
    return h if len(h) == 24 else None


def read_solcast(folder, today):
    """-> {"today": [24], "tomorrow": [24], "p10": kWh, "p90": kWh, "past": {date: forecast kWh}} or {} when not installed/outdated"""
    st = _json(os.path.join(folder, "state.json"))
    td, tm = _hours(st.get("hourly_td_kw") or []), _hours(st.get("hourly_tm_kw") or [])
    lo, hi = _hours(st.get("hourly_td_kw_p10") or []), _hours(st.get("hourly_td_kw_p90") or [])
    day = str(st.get("day") or "")
    if day == (today - datetime.timedelta(days=1)).isoformat():   # not refreshed since midnight: yesterday's "tomorrow" is today
        td, tm = tm, None
        lo, hi = _hours(st.get("hourly_tm_kw_p10") or []), _hours(st.get("hourly_tm_kw_p90") or [])
    elif day != today.isoformat():
        return {}
    if td is None:
        return {}
    past = {}
    for d, e in (_json(os.path.join(folder, "history.json")).get("days") or {}).items():
        try:
            past[d] = float(e["sum"]["forecast_kwh"])
        except (KeyError, TypeError, ValueError):
            continue
    return {"today": td, "tomorrow": tm, "p10": sum(lo) if lo else None, "p90": sum(hi) if hi else None, "past": past}


def faktor(past, actual, today):
    """Actual / forecast over the last days that have both; None while unknown. Older than a week does not count."""
    f = a = n = 0
    for i in range(1, 8):
        d = (today - datetime.timedelta(days=i)).isoformat()
        if past.get(d) and actual.get(d) is not None:
            f, a, n = f + past[d], a + actual[d], n + 1
            if n == KORREKTUR_TAGE:
                break
    return min(FAKTOR_MAX, max(FAKTOR_MIN, a / f)) if f > 0 else None


def remember(store, today, fronius_today):
    """Keep the first Fronius forecast of each day, so that it can be corrected the same way later."""
    d = today.isoformat()
    if fronius_today is None or d in store:
        return False
    store[d] = round(float(fronius_today), 2)
    for k in sorted(store)[:-KEEP_DAYS]:
        store.pop(k)
    return True


def compute(solcast, fronius, fronius_past, actual, now):
    """fronius = (today, tomorrow) kWh or None; actual = {date: produced kWh}. -> (values, 48 hourly kWh or None)"""
    dt = datetime.datetime.fromtimestamp(now)
    today, v, days = dt.date(), {}, ([], [])
    fsol = faktor(solcast.get("past") or {}, actual, today) if solcast else None
    ffro = faktor(fronius_past, actual, today)
    if solcast:
        raw = (sum(solcast["today"]), sum(solcast["tomorrow"]) if solcast.get("tomorrow") else None)
        for key, x in (("solcast_heute_kwh", raw[0]), ("solcast_morgen_kwh", raw[1]),
                       ("solcast_heute_min_kwh", solcast.get("p10")), ("solcast_heute_max_kwh", solcast.get("p90"))):
            if x is not None:
                v[key] = round(x, 2)
        for i in (0, 1):
            if raw[i] is not None:
                days[i].append(raw[i] * (1 if fsol is None else fsol))
    for i in (0, 1):                                   # an uncorrected Fronius value would spoil a corrected Solcast value
        if fronius[i] is not None and (not days[i] or ffro is not None or fsol is None):
            days[i].append(fronius[i] * (1 if ffro is None else ffro))
    used = [x for x in (fsol, ffro) if x is not None]
    if used:
        v["pv_korrektur_proz"] = round(sum(used) / len(used) * 100)
    total = [sum(d) / len(d) if d else None for d in days]
    if total[0] is not None:
        v["pv_prognose_heute_kwh"] = round(total[0], 2)
    if total[1] is not None:
        v["pv_prognose_morgen_kwh"] = round(total[1], 2)
    if not solcast:
        return v, None
    hourly = []
    for part, t in ((solcast["today"], total[0]), (solcast.get("tomorrow"), total[1])):
        s = sum(part) if part else 0
        hourly += [x * t / s for x in part] if s > 0 and t is not None else [0.0 if part else None] * 24
    v["pv_prognose_rest_kwh"] = round(hourly[dt.hour] * (1 - dt.minute / 60.0) + sum(hourly[dt.hour + 1:24]), 2)
    return v, hourly
