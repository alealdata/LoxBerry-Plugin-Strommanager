"""Wetter aus dem Plugin Weather4Lox -> benannte Werte für Loxone. Ohne das Plugin fehlen diese Werte einfach."""
import datetime
import json
import os
import re

DAYS = 9
MAX_AGE = 6 * 3600
CODES = {0: "unbekannt", 1: "sonnig", 2: "teils bewölkt", 3: "bewölkt", 4: "Regenschauer", 5: "Regen",
         6: "Schnee", 7: "Schneeregen", 8: "Gewitter", 9: "Nebel"}

# key, label, unit, is a number?
WEATHER_VALUES = [
    ("temperatur", "Temperatur", "°C", True),
    ("wetter_code", "Wetter (Code 0-9)", "", True),
    ("wetter_text", "Wetter", "", False),
    ("wind", "Wind", "m/s", True),
    ("niederschlag", "Niederschlag", "mm", True),
    ("einstrahlung", "Einstrahlung", "W/m²", True),
    ("sonnenaufgang", "Sonnenaufgang", "", False),
    ("sonnenuntergang", "Sonnenuntergang", "", False),
    ("sonnenaufgang_min", "Sonnenaufgang (Minuten seit Mitternacht)", "min", True),
    ("sonnenuntergang_min", "Sonnenuntergang (Minuten seit Mitternacht)", "min", True),
]
for _n in range(DAYS):
    _d = ("Heute", "Morgen")[_n] if _n < 2 else "In %d Tagen" % _n
    WEATHER_VALUES += [("tag%d_temp_min" % _n, _d + " Tiefstwert", "°C", True), ("tag%d_temp_max" % _n, _d + " Höchstwert", "°C", True),
                       ("tag%d_code" % _n, _d + " Wetter (Code 0-9)", "", True), ("tag%d_text" % _n, _d + " Wetter", "", False)]


def code_of(name):
    """weather4lox name (cloudy_shower_2, overcast_rain_2, partlycloudy_day ...) -> own code"""
    s = str(name or "").lower()

    def has(*words):
        return any(w in s for w in words)
    sun, cloud = has("sun", "moon", "clear", "partly", "few", "scattered", "mostly_c"), has("cloud", "overcast")
    if has("thunder", "lightning", "tstorm"):
        return 8
    if has("sleet") or (has("snow") and has("rain")):
        return 7
    if has("snow"):
        return 6
    if has("shower"):
        return 4
    if has("rain", "drizzle", "hail", "pouring"):
        return 4 if sun else 5
    if has("fog", "mist", "haze"):
        return 9
    if sun:
        return 2 if cloud else 1
    return 3 if cloud else 0


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _get(o, *path):
    for p in path:
        o = o.get(p) if isinstance(o, dict) else None
    return o


def _load(folder, name):
    try:
        with open(os.path.join(folder, name + ".json"), encoding="utf-8") as f:
            d = json.load(f)
        return d.get(name) if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def minutes(hhmm):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(hhmm or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def read(folder, now):
    """-> (values, {hour start: °C}, {date: (min, max)}); empty when missing or outdated"""
    v, hourly, minmax = {}, {}, {}
    cur = _load(folder, "current")
    if isinstance(cur, dict) and abs(now - (_num(_get(cur, "time", "epoch")) or 0)) <= MAX_AGE:
        def put(key, x, d=1):
            if _num(x) is not None:
                v[key] = round(float(x), d)
        put("temperatur", _get(cur, "temperature", "air"))
        speed = _num(_get(cur, "wind", "speed"))
        put("wind", None if speed is None else speed / 3.6)          # km/h
        put("niederschlag", _get(cur, "precipitation", "rain1hr"))
        put("einstrahlung", _get(cur, "solarRadiation"), 0)
        code = code_of(_get(cur, "weatherCode", "weather4lox"))
        v["wetter_code"] = code
        v["wetter_text"] = re.sub(r"\s+", " ", str(_get(cur, "weatherCode", "description") or CODES[code])).strip()[:60]
        for key, src in (("sonnenaufgang", "sunrise"), ("sonnenuntergang", "sunset")):
            m = minutes(cur.get(src))
            if m is not None:
                v[key], v[key + "_min"] = "%02d:%02d" % divmod(m, 60), m
    today = datetime.date.fromtimestamp(now)
    for d in _load(folder, "dailyforecast") or []:
        ts = _num(_get(d, "time", "epoch"))
        if ts is None:
            continue
        day = datetime.date.fromtimestamp(ts + 3600)
        n, lo, hi = (day - today).days, _num(_get(d, "temperature", "min", "air")), _num(_get(d, "temperature", "max", "air"))
        if not 0 <= n < DAYS:
            continue
        if lo is not None and hi is not None:
            v["tag%d_temp_min" % n], v["tag%d_temp_max" % n], minmax[day.isoformat()] = round(lo, 1), round(hi, 1), (lo, hi)
        code = code_of(_get(d, "weatherCode", "weather4lox"))
        v["tag%d_code" % n], v["tag%d_text" % n] = code, CODES[code]
    for h in _load(folder, "hourlyforecast") or []:
        ts, t = _num(_get(h, "time", "epoch")), _num(_get(h, "temperature", "air"))
        if ts is not None and t is not None and -3600 <= ts - now <= 48 * 3600:
            hourly[int(ts)] = t
    return v, hourly, minmax
