"""Solarweb answer -> named values for Loxone (no I/O in here).

Three groups:
- weather + forecast (GetWeatherWidgetData)
- production + earnings (GetPvSystemProductionsAndEarnings)
- live power flow (GetCompareDataForPvSystem), including the single consumers (heat pump, hot water ...)
"""
import datetime
import re

DAYS = 9
STALE_AFTER = 3 * 3600
CODES = {0: "unbekannt", 1: "sonnig", 2: "teils bewölkt", 3: "bewölkt", 4: "Regenschauer", 5: "Regen",
         6: "Schnee", 7: "Schneeregen", 8: "Gewitter", 9: "Nebel"}

# key, label, unit, is a number?
WEATHER_VALUES = [
    ("ertrag_heute", "Erwarteter Ertrag heute", "kWh", True),
    ("ertrag_morgen", "Erwarteter Ertrag morgen", "kWh", True),
    ("ertrag_rest", "Erwarteter Restertrag heute", "kWh", True),
    ("produktion_heute", "Produktion heute bisher", "kWh", True),
    ("produktion_monat", "Produktion Monat", "kWh", True),
    ("produktion_jahr", "Produktion Jahr", "kWh", True),
    ("erloes_heute", "Erlös heute", "", True),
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

ENERGY_VALUES = [
    ("pv_w", "PV-Leistung", "W", True),
    ("verbrauch_w", "Hausverbrauch", "W", True),
    ("netz_w", "Netz (− = Einspeisung)", "W", True),
    ("einspeisung_w", "Einspeisung", "W", True),
    ("bezug_w", "Netzbezug", "W", True),
    ("batterie_w", "Batterie (− = Entladen)", "W", True),
    ("batterie_soc", "Batterie-Ladestand", "%", True),
    ("autark", "Autarkie", "%", True),
    ("online", "Anlage online (1/0)", "", True),
]
META_VALUES = [("daten_ok", "Daten aktuell (1/0)", "", True), ("alter_min", "Alter der Daten", "min", True)]


def slug(label):
    s = re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_")
    return s or "verbraucher"


def consumer_defs(data):
    """value defs of the single consumers currently reported (heat pump, hot water ...)"""
    out, seen = [], set()
    for i, c in enumerate(((data or {}).get("compare") or {}).get("Consumers") or []):
        if not isinstance(c, dict):
            continue
        key = "last_" + slug(c.get("Label") or ("verbraucher_%d" % (i + 1)))
        while key in seen:
            key += "_"
        seen.add(key)
        out.append((key, str(c.get("Label") or "Verbraucher").strip()[:40] + " (Leistung)", "W", True))
    return out


def value_defs(data=None, extra=()):
    return WEATHER_VALUES + ENERGY_VALUES + consumer_defs(data) + list(extra) + META_VALUES


def code_of(image):
    """Solarweb icon name -> own code. Seen: cloud_rain, clouds_sun, cloud_sun_rain; the rest matched by words."""
    s = str(image or "").lower()

    def has(*words):
        return any(w in s for w in words)
    sun, cloud = has("sun", "moon", "clear"), has("cloud", "overcast")
    if has("thunder", "lightning", "storm"):
        return 8
    if has("sleet") or (has("snow") and has("rain")):
        return 7
    if has("snow"):
        return 6
    if has("rain", "drizzle", "shower", "hail", "pouring"):
        return 4 if sun else 5
    if has("fog", "mist", "haze"):
        return 9
    if sun:
        return 2 if cloud else 1
    return 3 if cloud else 0


def number(text):
    """Solarweb sends formatted numbers: 12,95 / 1.559,40 / 12.95 / -368.9"""
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    s = re.sub(r"[^\d,.\-]", "", str(text or ""))
    neg = s.startswith("-")
    s = s.lstrip("-")
    i = max(s.rfind(","), s.rfind("."))
    if i >= 0:
        s = re.sub(r"[,.]", "", s[:i]) + "." + s[i + 1:]
    try:
        return -float(s) if neg else float(s)
    except ValueError:
        return None


def quantity(obj):
    v = obj.get("Value") if isinstance(obj, dict) else None
    return round(float(v), 2) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def to_kwh(value, unit):
    f = {"wh": 0.001, "kwh": 1, "mwh": 1000, "gwh": 1e6}.get(str(unit or "").strip().lower())
    return None if value is None or f is None else round(value * f, 2)


def minutes(hhmm):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(hhmm or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def forecast_by_date(weather):
    out = {}
    for d in weather.get("Forecast") or []:
        try:
            out[datetime.datetime.fromtimestamp(d["TimeStamp"] / 1000, datetime.timezone.utc).date()] = d
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return out


def _energy(v, compare):
    """fixed power-flow values + one value per single consumer. Fronius signs:
    P_Grid > 0 = draw from grid, < 0 = feed-in; P_Batt > 0 = discharging, < 0 = charging (confirmed by the energy balance)."""
    def w(key):
        n = number(compare.get(key))
        return None if n is None else round(n, 1)
    pv, grid, load, batt = w("P_PV"), w("P_Grid"), w("P_Load"), w("P_Batt")
    if pv is not None:
        v["pv_w"] = max(0.0, pv)
    if load is not None:
        v["verbrauch_w"] = abs(load)
    if grid is not None:
        v["netz_w"], v["bezug_w"], v["einspeisung_w"] = grid, max(0.0, grid), max(0.0, -grid)
    if batt is not None:
        v["batterie_w"] = round(-batt, 1)                       # − = entladen, + = laden
    soc = number(compare.get("SOC"))
    if soc is not None:
        v["batterie_soc"] = round(soc)
    if load is not None and grid is not None and abs(load) > 1:
        v["autark"] = max(0, min(100, round((1 - max(0.0, grid) / abs(load)) * 100)))
    if "IsOnline" in compare:
        v["online"] = int(bool(compare.get("IsOnline")))
    seen = set()                                                # keys must match consumer_defs()
    for i, c in enumerate(compare.get("Consumers") or []):
        if not isinstance(c, dict):
            continue
        key = "last_" + slug(c.get("Label") or ("verbraucher_%d" % (i + 1)))
        while key in seen:
            key += "_"
        seen.add(key)
        p = number(c.get("P"))
        if p is not None:
            v[key] = round(p, 1)


def compute(data, fetched, now):
    """-> {key: number or text}. Values Solarweb does not deliver are left out. Days are matched by date,
    so last night's data is not shown as today's forecast after midnight."""
    age = max(0, now - fetched) if fetched else None
    v = {"daten_ok": int(bool(data) and age is not None and age <= STALE_AFTER)}
    if age is not None:
        v["alter_min"] = int(age // 60)
    if not data:
        return v
    today = datetime.date.fromtimestamp(now)
    same_day = datetime.date.fromtimestamp(fetched) == today
    w = data.get("weather") or {}
    cur, by_date = w.get("Current") or {}, forecast_by_date(w)
    extra = cur.get("AdditionalData") or {}

    def put(key, value):
        if value is not None:
            v[key] = value
    for n in range(DAYS):
        d = by_date.get(today + datetime.timedelta(days=n))
        if not d:
            continue
        if n < 2:
            put(("ertrag_heute", "ertrag_morgen")[n], quantity(d.get("ExpectedEnergyYield")))
        put("tag%d_temp_min" % n, quantity(d.get("TempMin")))
        put("tag%d_temp_max" % n, quantity(d.get("TempMax")))
        code = code_of(d.get("Image"))
        v["tag%d_code" % n], v["tag%d_text" % n] = code, CODES[code]
    prod = (data.get("production") or {}).get("Productions") or {}
    earn = (data.get("production") or {}).get("Earnings") or {}
    if same_day:                                                # yesterday's counter says nothing about today
        put("produktion_heute", to_kwh(number(prod.get("Today")), prod.get("TodayUnit")))
        put("erloes_heute", round(number(earn.get("Today")), 2) if number(earn.get("Today")) is not None else None)
    put("produktion_monat", to_kwh(number(prod.get("Month")), prod.get("MonthUnit")))
    put("produktion_jahr", to_kwh(number(prod.get("Year")), prod.get("YearUnit")))
    if "ertrag_heute" in v and "produktion_heute" in v:
        v["ertrag_rest"] = round(max(0.0, v["ertrag_heute"] - v["produktion_heute"]), 2)
    put("temperatur", quantity(cur.get("Temperature")))
    put("wind", quantity(cur.get("WindSpeed")))
    put("niederschlag", quantity(extra.get("Precipitation")))
    put("einstrahlung", quantity(extra.get("Insolation")))
    if cur:
        code = code_of(cur.get("Image"))
        v["wetter_code"] = code
        v["wetter_text"] = re.sub(r"\s+", " ", str(cur.get("TextSummary") or CODES[code])).strip()[:80]
    for key, src in (("sonnenaufgang", "SunriseTime"), ("sonnenuntergang", "SunsetTime")):
        m = minutes(extra.get(src))
        if m is not None:
            v[key], v[key + "_min"] = "%02d:%02d" % divmod(m, 60), m
    if isinstance(data.get("compare"), dict):
        _energy(v, data["compare"])
    return v
