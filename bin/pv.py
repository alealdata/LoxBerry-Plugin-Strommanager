"""PV-Prognose aus Solcast (Plugin PV Solcast NG).

Solcast kennt den Zustand der Anlage nicht (Schnee auf den Modulen, Verschattung). Darum wird die Prognose
mit dem Verhältnis Ist/Prognose der letzten zwei Tage korrigiert. Rücktest an der echten Anlage (Nov/Dez 2026,
mit Schneephase): mittlerer Fehler 3,4 statt 12,2 kWh pro Tag; längere Fenster waren durchwegs schlechter.
"""
import datetime
import json
import os

KORREKTUR_TAGE = 2
FAKTOR_MIN, FAKTOR_MAX = 0.05, 1.3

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


def compute(solcast, actual, now):
    """actual = {date: produced kWh}. -> (values, 48 hourly kWh or None)"""
    if not solcast:
        return {}, None
    dt = datetime.datetime.fromtimestamp(now)
    v, f = {}, faktor(solcast.get("past") or {}, actual, dt.date())
    tomorrow = solcast.get("tomorrow")
    for key, x in (("solcast_heute_kwh", sum(solcast["today"])), ("solcast_morgen_kwh", sum(tomorrow) if tomorrow else None),
                   ("solcast_heute_min_kwh", solcast.get("p10")), ("solcast_heute_max_kwh", solcast.get("p90"))):
        if x is not None:
            v[key] = round(x, 2)
    if f is not None:
        v["pv_korrektur_proz"] = round(f * 100)
    f = 1.0 if f is None else f
    hourly = [x * f for x in solcast["today"]] + ([x * f for x in tomorrow] if tomorrow else [None] * 24)
    v["pv_prognose_heute_kwh"] = round(sum(hourly[:24]), 2)
    if tomorrow:
        v["pv_prognose_morgen_kwh"] = round(sum(hourly[24:]), 2)
    v["pv_prognose_rest_kwh"] = round(hourly[dt.hour] * (1 - dt.minute / 60.0) + sum(hourly[dt.hour + 1:24]), 2)
    return v, hourly
