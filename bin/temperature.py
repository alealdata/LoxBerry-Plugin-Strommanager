"""Außentemperatur für den Verbrauchstrend.

Vergangene Tagesmittel: GeoSphere Austria (freie Messdaten), Station der Landeshauptstadt zum eingestellten Netzgebiet –
übertragen wird nur die Stationsnummer. Heute und morgen: Vorhersage des Plugins Weather4Lox. Der Unterschied zwischen
Station und Vorhersageort wird aus gemeinsamen Tagen gelernt.
"""
import datetime
import json
import urllib.error
import urllib.request

URL = "https://dataset.api.hub.geosphere.at/v1/station/historical/klima-v2-1d?parameters=tl_mittel&station_ids=%s&start=%s&end=%s"
STATIONS = {"oberoesterreich": 56, "linz": 56, "vorarlberg": 15, "kleinwalsertal": 15, "burgenland": 22, "steiermark": 30, "graz": 30, "tirol": 39,
            "innsbruck": 39, "kaernten": 48, "klagenfurt": 48, "niederoesterreich": 93, "salzburg": 145, "wien": 105}
KEEP = 400

TEMP_VALUES = [
    ("temperatur_heute_mittel", "Tagesmittel heute", "°C", True),
    ("temperatur_morgen_mittel", "Tagesmittel morgen", "°C", True),
]


class TemperatureError(Exception):
    pass


def parse(raw):
    try:
        d = json.loads(raw)
        data = d["features"][0]["properties"]["parameters"]["tl_mittel"]["data"]
        out = {t[:10]: float(x) for t, x in zip(d["timestamps"], data) if x is not None and -50 < float(x) < 50}
    except (ValueError, KeyError, IndexError, TypeError):
        raise TemperatureError("Außentemperatur: unerwartetes Format") from None
    return out


def fetch(station, start, end, timeout=20):
    """-> {date: daily mean}"""
    req = urllib.request.Request(URL % (int(station), start.isoformat(), end.isoformat()), headers={"User-Agent": "LoxBerry-Plugin-Strommanager", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return parse(r.read(1024 * 1024).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise TemperatureError("Außentemperatur: HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise TemperatureError("Außentemperatur nicht erreichbar (%s)" % type(getattr(e, "reason", e)).__name__) from None


def remember(store, hourly, now):
    """hourly = {hour start: °C} from the forecast. Past hours keep their last forecast, so every day ends up complete."""
    local = store.setdefault("lokal", {})
    for ts, t in hourly.items():
        dt = datetime.datetime.fromtimestamp(ts)
        if 0 <= (dt.date() - datetime.date.fromtimestamp(now)).days <= 1:
            local.setdefault(dt.date().isoformat(), [None] * 24)[dt.hour] = round(t, 1)
    for part in (local, store.setdefault("station", {})):
        for k in sorted(part)[:-KEEP]:
            part.pop(k)


def _mean(row):
    x = [t for t in row or [] if t is not None]
    return sum(x) / len(x) if len(x) >= 12 else None


def days(store, minmax, now):
    """-> ({date: mean} in station terms incl. today and tomorrow, {values})"""
    station, local = store.get("station") or {}, store.get("lokal") or {}
    today = datetime.date.fromtimestamp(now)
    pairs = [(_mean(local.get(d)), t) for d, t in sorted(station.items())[-21:] if _mean(local.get(d)) is not None and sum(x is not None for x in local[d]) >= 20]
    offset = sum(a - b for a, b in pairs) / len(pairs) if len(pairs) >= 3 else 0.0
    out, v = dict(station), {}
    for d, row in local.items():
        if d < today.isoformat() and d not in out and _mean(row) is not None:
            out[d] = _mean(row) - offset                  # the station publishes a day late
    for i, name in enumerate(("heute", "morgen")):
        d = (today + datetime.timedelta(days=i)).isoformat()
        row = local.get(d)
        t = _mean(row) if sum(x is not None for x in row or []) >= 20 else None
        if t is None and minmax.get(d):
            t = sum(minmax[d]) / 2
        if t is not None:
            v["temperatur_%s_mittel" % name] = round(t, 1)
            out[d] = t - offset
    return out, v
