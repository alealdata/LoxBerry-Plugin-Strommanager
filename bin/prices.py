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
USER_AGENT = "LoxBerry-Plugin-Solarweb/0.1"
TIMEOUT = 30
STALE_AFTER = 6 * 3600          # a current hour must exist; the day-ahead list is published once a day

DEFAULTS = {
    "price_enabled": False,
    "bezug_aufschlag_ct": 0.0,   # net ct/kWh added on top of the exchange price (grid, taxes, supplier markup)
    "bezug_mwst_pct": 20.0,      # VAT on the consumption price
    "lieferung_faktor": 1.0,     # feed-in = exchange price x factor ...
    "lieferung_aufschlag_ct": 0.0,  # ... + this (may be negative, e.g. a marketing fee)
}

# key, label, unit, is a number?
PRICE_VALUES = [
    ("boerse_ct", "Börsenpreis jetzt", "ct/kWh", True),
    ("bezug_ct", "Bezugspreis jetzt", "ct/kWh", True),
    ("lieferung_ct", "Lieferpreis jetzt", "ct/kWh", True),
    ("boerse_naechste_ct", "Börsenpreis nächste Stunde", "ct/kWh", True),
    ("boerse_min_ct", "Börsenpreis Tagestief", "ct/kWh", True),
    ("boerse_max_ct", "Börsenpreis Tageshoch", "ct/kWh", True),
    ("boerse_avg_ct", "Börsenpreis Tagesmittel", "ct/kWh", True),
    ("boerse_guenstig", "Günstig jetzt (1/0)", "", True),
    ("boerse_min_zeit", "Günstigste Stunde", "", False),
    ("boerse_max_zeit", "Teuerste Stunde", "", False),
]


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
    for k, d in DEFAULTS.items():
        if k == "price_enabled":
            continue
        try:
            out[k] = float(cfg.get(k, d))
        except (TypeError, ValueError):
            out[k] = d
    return out


def bezug_price(spot_ct, m):
    return round((spot_ct + m["bezug_aufschlag_ct"]) * (1 + m["bezug_mwst_pct"] / 100.0), 2)


def lieferung_price(spot_ct, m):
    return round(spot_ct * m["lieferung_faktor"] + m["lieferung_aufschlag_ct"], 2)


def compute(rows, cfg, now):
    """-> {key: value}. Empty when no current hour is covered (data missing or stale)."""
    if not rows:
        return {}
    cur = next((r for r in rows if r["start"] <= now < r["end"]), None)
    if cur is None or now - rows[0]["start"] > STALE_AFTER + 24 * 3600:
        return {}
    m = _markups(cfg)
    v = {"boerse_ct": cur["ct"], "bezug_ct": bezug_price(cur["ct"], m), "lieferung_ct": lieferung_price(cur["ct"], m)}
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
