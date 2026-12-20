"""Austrian day-ahead exchange prices (EPEX Spot AT) from the free aWATTar API.

aWATTar returns hourly market prices in EUR/MWh, net (excl. VAT) -> ct/kWh = EUR_per_MWh / 10.
From the net exchange price the plugin computes a consumption price (Bezug) and a feed-in price (Lieferung)
with the user's own surcharges, because grid fees, taxes and supplier markups differ per contract.
No key needed. Not affiliated with aWATTar/EPEX; the user checks that it fits their tariff.
"""
import datetime
import json
import urllib.error
import urllib.request

URL = "https://api.awattar.at/v1/marketdata"
USER_AGENT = "LoxBerry-Plugin-Strommanager/0.4"
TIMEOUT = 30
STALE_AFTER = 6 * 3600          # a current hour must exist; the day-ahead list is published once a day
MAX_WINDOWS = 8

DEFAULTS = {
    "price_enabled": False,
    "bezug_aufschlag_ct": 0.0,   # net ct/kWh added on top of the exchange price (grid, taxes, supplier markup)
    "bezug_mwst_pct": 20.0,      # VAT on the consumption price
    "lieferung_faktor": 1.0,     # feed-in = exchange price x factor ...
    "lieferung_aufschlag_ct": 0.0,  # ... + this (may be negative, e.g. a marketing fee)
}
FLOAT_KEYS = [k for k in DEFAULTS if k != "price_enabled"]

# key, label, unit, is a number?
PRICE_VALUES = [
    ("boerse_ct", "Börsenpreis jetzt", "ct/kWh", True),
    ("bezug_ct", "Bezugspreis jetzt", "ct/kWh", True),
    ("lieferung_ct", "Lieferpreis jetzt", "ct/kWh", True),
    ("tarif_fenster", "Aktives Tarif-Zeitfenster", "", False),
    ("boerse_naechste_ct", "Börsenpreis nächste Stunde", "ct/kWh", True),
    ("boerse_min_ct", "Börsenpreis Tagestief", "ct/kWh", True),
    ("boerse_max_ct", "Börsenpreis Tageshoch", "ct/kWh", True),
    ("boerse_avg_ct", "Börsenpreis Tagesmittel", "ct/kWh", True),
    ("boerse_guenstig", "Günstig jetzt (1/0)", "", True),
    ("boerse_min_zeit", "Günstigste Stunde", "", False),
    ("boerse_max_zeit", "Teuerste Stunde", "", False),
]

# Only added to the Loxone values when a grid area is configured.
GRID_VALUES = [
    ("gesamt_ct", "Gesamtpreis Bezug (inkl. USt)", "ct/kWh", True),
    ("netzkosten_ct", "Netzkosten (Nutzung + Verlust)", "ct/kWh", True),
    ("abgaben_ct", "Steuern & Abgaben (ohne USt)", "ct/kWh", True),
    ("fixkosten_monat_eur", "Fixkosten pro Monat (inkl. USt)", "€", True),
]
GRID_CT_FIELDS = ("netznutzung_ct", "netzverlust_ct", "elektrizitaetsabgabe_ct", "oekostrom_foerderbeitrag_ct", "gebrauchsabgabe_ct")
GRID_FIX_FIELDS = ("messentgelt_monat_eur", "grundpauschale_jahr_eur", "oekostrompauschale_jahr_eur")


class PriceError(Exception):
    pass


def parse(raw):
    """aWATTar JSON bytes/str -> [{"start": sec, "end": sec, "ct": net ct/kWh}] sorted by time"""
    try:
        data = json.loads(raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else raw)
        rows = []
        for d in data["data"]:
            if str(d.get("unit", "")).lower() not in ("eur/mwh", ""):
                raise ValueError("unit")
            rows.append({"start": int(d["start_timestamp"]) // 1000, "end": int(d["end_timestamp"]) // 1000,
                         "ct": round(float(d["marketprice"]) / 10.0, 3)})
        rows.sort(key=lambda x: x["start"])
        if not rows:
            raise ValueError("empty")
        return rows
    except (ValueError, KeyError, TypeError):
        raise PriceError("Börsenpreise: unerwartetes Format") from None


def fetch(timeout=TIMEOUT):
    req = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(1024 * 1024)
    except urllib.error.HTTPError as e:
        raise PriceError("Börsenpreise: HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise PriceError("Börsenpreise nicht erreichbar (%s)" % type(getattr(e, "reason", e)).__name__) from None
    return parse(raw)


def _markups(cfg):
    out = {}
    for k in FLOAT_KEYS:
        try:
            out[k] = float(cfg.get(k, DEFAULTS[k]))
        except (TypeError, ValueError):
            out[k] = DEFAULTS[k]
    return out


def fetch_tarife(url, timeout=TIMEOUT):
    """Download an updated grid-tariff table (JSON). https only; must contain a non-empty 'gebiete' map."""
    if not str(url).lower().startswith("https://"):
        raise PriceError("Tarif-Update: nur https erlaubt")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(512 * 1024)
    except urllib.error.HTTPError as e:
        raise PriceError("Tarif-Update: HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise PriceError("Tarif-Update nicht erreichbar (%s)" % type(getattr(e, "reason", e)).__name__) from None
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise PriceError("Tarif-Update: kein gültiges JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("gebiete"), dict) or not data["gebiete"]:
        raise PriceError("Tarif-Update: unerwarteter Inhalt") from None
    return data


def parse_hm(s):
    """'HH:MM' -> minutes of day (0..1439), or None"""
    try:
        h, m = str(s).split(":")
        h, m = int(h), int(m)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except (ValueError, AttributeError):
        pass
    return None


def in_window(minute_of_day, frm, to):
    """frm/to in minutes of day. frm == to means the whole day; to < frm wraps past midnight."""
    if frm == to:
        return True
    if frm < to:
        return frm <= minute_of_day < to
    return minute_of_day >= frm or minute_of_day < to


def active_window(windows, dt):
    """First window (in order) that covers dt, else None."""
    mod = dt.hour * 60 + dt.minute
    for w in windows or []:
        if not isinstance(w, dict):
            continue
        frm, to = parse_hm(w.get("from")), parse_hm(w.get("to"))
        if frm is None or to is None:
            continue
        if in_window(mod, frm, to):
            return w
    return None


def markups_for(cfg, dt):
    """Base markups, overlaid by the first matching time window. -> (markups, window name)"""
    m = _markups(cfg)
    w = active_window(cfg.get("price_windows"), dt)
    if not w:
        return m, "Standard"
    for k in FLOAT_KEYS:
        if k in w and w[k] not in (None, ""):
            try:
                m[k] = float(w[k])
            except (TypeError, ValueError):
                pass
    return m, (str(w.get("name")).strip() or "Fenster")


def _f(x, d):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def resolve_grid(tarife, cfg):
    """Effective grid/levy components for the configured area, with user overrides. None if off/unknown."""
    if not cfg.get("grid_enabled"):
        return None
    tarife = tarife or {}
    area = (tarife.get("gebiete") or {}).get(cfg.get("grid_area"))
    if not area:
        return None
    ab = tarife.get("abgaben") or {}
    fx = tarife.get("fixkosten") or {}
    g = {
        "name": area.get("name", cfg.get("grid_area")),
        "netznutzung_ct": _f(area.get("netznutzung_ct"), 0.0),
        "netzverlust_ct": _f(area.get("netzverlust_ct", tarife.get("netzverlust_default_ct")), 0.0),
        "elektrizitaetsabgabe_ct": _f(ab.get("elektrizitaetsabgabe_ct"), 0.0),
        "oekostrom_foerderbeitrag_ct": _f(ab.get("oekostrom_foerderbeitrag_ct"), 0.0),
        "gebrauchsabgabe_ct": _f(ab.get("gebrauchsabgabe_ct"), 0.0),
        "messentgelt_monat_eur": _f(fx.get("messentgelt_monat_eur"), 0.0),
        "grundpauschale_jahr_eur": _f(fx.get("grundpauschale_jahr_eur"), 0.0),
        "oekostrompauschale_jahr_eur": _f(fx.get("oekostrompauschale_jahr_eur"), 0.0),
    }
    ov = cfg.get("grid_override") or {}
    for k in GRID_CT_FIELDS + GRID_FIX_FIELDS:
        if k in ov and ov[k] not in (None, ""):
            g[k] = _f(ov[k], g[k])
    return g


def bezug_price(spot_ct, m):
    return round((spot_ct + m["bezug_aufschlag_ct"]) * (1 + m["bezug_mwst_pct"] / 100.0), 2)


def lieferung_price(spot_ct, m):
    return round(spot_ct * m["lieferung_faktor"] + m["lieferung_aufschlag_ct"], 2)


def compute(rows, cfg, now, grid=None):
    """-> {key: value}. Empty when no current hour is covered (data missing or stale).

    grid (from resolve_grid) adds the total consumption price including grid fees and levies.
    """
    if not rows:
        return {}
    cur = next((r for r in rows if r["start"] <= now < r["end"]), None)
    if cur is None or now - rows[0]["start"] > STALE_AFTER + 24 * 3600:
        return {}
    m, fenster = markups_for(cfg, datetime.datetime.fromtimestamp(cur["start"]))
    v = {"boerse_ct": cur["ct"], "bezug_ct": bezug_price(cur["ct"], m),
         "lieferung_ct": lieferung_price(cur["ct"], m), "tarif_fenster": fenster}
    if grid:
        fac = 1 + m["bezug_mwst_pct"] / 100.0
        net_sum = (cur["ct"] + m["bezug_aufschlag_ct"] + grid["netznutzung_ct"] + grid["netzverlust_ct"]
                   + grid["elektrizitaetsabgabe_ct"] + grid["oekostrom_foerderbeitrag_ct"] + grid["gebrauchsabgabe_ct"])
        v["gesamt_ct"] = round(net_sum * fac, 2)
        v["netzkosten_ct"] = round(grid["netznutzung_ct"] + grid["netzverlust_ct"], 3)
        v["abgaben_ct"] = round(grid["elektrizitaetsabgabe_ct"] + grid["oekostrom_foerderbeitrag_ct"] + grid["gebrauchsabgabe_ct"], 3)
        v["fixkosten_monat_eur"] = round((grid["messentgelt_monat_eur"]
                                          + (grid["grundpauschale_jahr_eur"] + grid["oekostrompauschale_jahr_eur"]) / 12.0) * fac, 2)
    nxt = next((r for r in rows if r["start"] >= cur["end"]), None)
    if nxt:
        v["boerse_naechste_ct"] = nxt["ct"]
    today = datetime.date.fromtimestamp(now)
    day = [r for r in rows if datetime.date.fromtimestamp(r["start"]) == today]
    if day:
        lo = min(day, key=lambda r: r["ct"])
        hi = max(day, key=lambda r: r["ct"])
        avg = round(sum(r["ct"] for r in day) / len(day), 3)
        v["boerse_min_ct"], v["boerse_max_ct"], v["boerse_avg_ct"] = lo["ct"], hi["ct"], avg
        v["boerse_guenstig"] = int(cur["ct"] <= avg)
        v["boerse_min_zeit"] = datetime.datetime.fromtimestamp(lo["start"]).strftime("%H:00")
        v["boerse_max_zeit"] = datetime.datetime.fromtimestamp(hi["start"]).strftime("%H:00")
    return v
