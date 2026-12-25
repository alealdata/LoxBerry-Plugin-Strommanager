"""Feed-in tariffs (Einspeisung): what one kWh sent to the grid pays.

Kinds of tariffs: hourly exchange price ("spot"), a fixed price ("fix"), the monthly reference market value of E-Control ("rmw")
and the market price of OeMAG ("oemag"). The monthly ones are only known after the month: until then the value is estimated
from the exchange prices weighted with the sunshine, fitted to the last published months.
"""
import datetime
import html
import io
import math
import re
import urllib.error
import urllib.request
import zipfile

URL_OEMAG = "https://www.oem-ag.at/marktpreis"
URL_QUARTAL = "https://www.e-control.at/marktteilnehmer/oeko-energie/marktpreis"
URL_RMW = "https://www.e-control.at/documents/1785851/10823410/Referenzmarktwert_Entwicklung.xlsx"
USER_AGENT = "LoxBerry-Plugin-Strommanager"
TIMEOUT = 20
MAX_BYTES = 2 * 1024 * 1024
TABLES = ("oemag", "rmw", "quartal", "ausgleich")
DEFAULTS = {"einspeisetarif": ""}         # "" = exchange price with own factor/markup, "fix" = own fixed price, "rmw" = reference market value with own factor/markup, else id of the table
OWN = {"": "Börsenpreis je Stunde", "fix": "Fixpreis", "rmw": "Referenzmarktwert"}
VALUES = [("lieferung_tarif", "Einspeisetarif", "", False), ("lieferung_geschaetzt", "Lieferpreis geschätzt (1/0)", "", True)]
MONATE = ("jänner", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")
# sunrise and sunset in Austria per month, local time
SONNE = ((7.7, 16.6), (7.1, 17.3), (6.2, 18.2), (6.3, 19.8), (5.4, 20.5), (5.0, 21.0), (5.3, 20.8), (6.0, 20.1), (6.7, 19.0), (7.3, 18.0), (7.1, 16.5), (7.7, 16.2))


def key(y, m):
    return "%04d-%02d" % (y, m)


def shift(y, m, n):
    i = y * 12 + m - 1 + n
    return i // 12, i % 12 + 1


def quarter(y, m):
    return "%04d-%d" % (y, (m + 2) // 3)


def sun_mean(profile, m):
    """24 hourly prices -> mean weighted with the usual course of the sun"""
    a, b = SONNE[m - 1]
    w = [math.sin(math.pi * (h + 0.5 - a) / (b - a)) ** 1.5 if a < h + 0.5 < b else 0.0 for h in range(24)]
    return sum(p * x for p, x in zip(profile, w)) / sum(w)


def merged(table, data):
    """table shipped with the plugin (or its online update), newer values fetched by the plugin on top"""
    base = (table or {}).get("einspeisung") or {}
    return dict({k: dict(base.get(k) or {}, **((data or {}).get(k) or {})) for k in TABLES}, tarife=base.get("tarife") or [], stand=base.get("stand") or "")


class Feed:
    def __init__(self, cfg, markt, spot=None):
        """spot(y, m) -> 24 hourly exchange prices of a month or None"""
        self.markt, self.spot, self.cache = markt, spot or (lambda y, m: None), {}
        tid = str(cfg.get("einspeisetarif") or "")
        self.tarif = self.find(tid) or {"id": "", "art": "spot"}
        self.fix_ct = cfg.get("lieferung_fix_ct")

    def find(self, tid):
        if tid in OWN:
            return {"id": tid, "art": tid or "spot"}
        return next((t for t in self.markt["tarife"] if t.get("id") == tid), None)

    def fit(self):
        """real reference market value / own estimate, from the last published months"""
        if "fit" not in self.cache:
            r = []
            for k in sorted(self.markt["rmw"], reverse=True)[:6]:
                p = self.spot(int(k[:4]), int(k[5:]))
                est = sun_mean(p, int(k[5:])) if p else 0
                if est > 2:
                    r.append(self.markt["rmw"][k] / est)
            r = sorted(r[:3])
            self.cache["fit"] = min(1.1, max(0.6, r[len(r) // 2])) if r else 0.92
        return self.cache["fit"]

    def month(self, art, y, m):
        """-> (ct, published?) of the monthly value 'oemag' or 'rmw'; (None, False) when nothing is known"""
        k = (art, y, m)
        if k not in self.cache:
            self.cache[k] = self._month(art, y, m)
        return self.cache[k]

    def _month(self, art, y, m):
        have = self.markt[art].get(key(y, m))
        if have is not None:
            return have, True
        limit = self.markt["quartal"].get(quarter(y, m))
        same = self.markt[art].get(key(y - 1, m)) or self.markt[art].get(key(y - 2, m))
        today = datetime.date.today()
        if (y, m) > (today.year, today.month) and same is not None and not (art == "oemag" and limit):
            return same, False                                   # later months: like last year, just as the exchange prices of the bill
        p = self.spot(y, m)
        if art == "rmw":
            return (round(sun_mean(p, m) * self.fit(), 3), False) if p else (same, False)
        value = self.month("rmw", y, m)[0]
        if value is None:
            return same, False
        years = self.markt["ausgleich"]
        less = years.get(str(y), years[max(years)] if years else 0.0)
        if limit:                                                # § 13 Abs. 3 iVm § 41 ÖSG: between 60 and 100 % of the quarterly market price
            value = min(limit, max(0.6 * limit, value))
        return round(value - less, 3), False

    def price(self, spot_ct, m, dt, tarif=None):
        """ct/kWh paid at dt; m = own markups (prices.markups_for)"""
        t = tarif or self.tarif
        art = t.get("art")
        if art == "fix":
            return round(m["lieferung_fix_ct"], 2)
        base = spot_ct
        if art in ("rmw", "oemag"):
            base = self.month(art, dt.year, dt.month)[0]
            if base is None:                                     # nothing known at all: better the exchange price than no price
                base = spot_ct
        if t["id"] in OWN:
            return round(base * m["lieferung_faktor"] + m["lieferung_aufschlag_ct"], 2)
        less = max(abs(base) * float(t.get("abschlag_pct") or 0) / 100, float(t.get("abschlag_ct") or 0))
        ct = base - less
        return round(max(ct, float(t["min_ct"])) if t.get("min_ct") is not None else ct, 2)

    def published(self, dt):
        """price of this moment settled? Monthly tariffs are estimated until the month is published"""
        art = self.tarif.get("art")
        return self.month(art, dt.year, dt.month)[1] if art in ("rmw", "oemag") else True

    def name(self, tarif=None):
        t = tarif or self.tarif
        return OWN[t["id"]] if t["id"] in OWN else ("%s %s" % (t.get("name", ""), t.get("tarif", ""))).strip()


# ------------------------------------------------------------------ official values

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read(MAX_BYTES)
    except urllib.error.HTTPError as e:
        raise ValueError("HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise ValueError("nicht erreichbar (%s)" % type(getattr(e, "reason", e)).__name__) from None


def text(raw):
    s = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", raw.decode("utf-8", "replace"))
    return re.sub(r"[\s|]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))


def _ct(s):
    x = float(s.replace(".", "").replace(",", "."))
    if not 0 <= x < 100:
        raise ValueError("unplausibler Wert")
    return x


def parse_oemag(raw):
    """-> {"oemag": {month: ct}, "ausgleich": {year: ct}}; first column = photovoltaics"""
    t = text(raw)
    head = re.search(r"Marktpreise (20\d\d) Monat ", t)
    if not head:
        raise ValueError("Tabelle nicht gefunden")
    out = {"oemag": {}, "ausgleich": {}}
    for name, ct in re.findall(r"(%s) (\d+,\d+) ct/kWh \d+,\d+ ct/kWh" % "|".join(MONATE), t[head.end():head.end() + 6000], re.I):
        out["oemag"].setdefault(key(int(head.group(1)), MONATE.index(name.lower()) + 1), _ct(ct))
    less = re.search(r"Photovoltaik und andere Energieträger (\d,\d+) ct/kWh", t)
    if less:
        out["ausgleich"][head.group(1)] = _ct(less.group(1))
    return out


def parse_quartal(raw):
    t = text(raw)
    m = re.search(r"([1-4])\. Quartal (20\d\d) Gültigkeit hat.{0,200}?beträgt demzufolge (\d+,\d+) Euro/MWh", t)
    if not m:
        raise ValueError("Quartalsmarktpreis nicht gefunden")
    ct = float(m.group(3).replace(",", ".")) / 10
    if not 0 < ct < 100:
        raise ValueError("unplausibler Wert")
    return {"quartal": {"%s-%s" % (m.group(2), m.group(1)): round(ct, 3)}}


def parse_rmw(raw):
    """Excel file of E-Control: column A = month, D = photovoltaics"""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if z.getinfo("xl/worksheets/sheet1.xml").file_size > 4 * MAX_BYTES:
                raise ValueError("Datei zu groß")
            s = z.read("xl/worksheets/sheet1.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError):
        raise ValueError("keine lesbare Excel-Datei") from None
    out = {}
    for row in re.findall(r"(?s)<row\b[^>]*>(.*?)</row>", s):
        c = {a: v for a, v in re.findall(r'<c r="([A-Z]+)\d+"(?![^>]*t="s")[^>]*><v>([^<]*)</v>', row)}
        try:
            day, ct = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(c["A"]))), float(c["D"])
        except (KeyError, ValueError, OverflowError):
            continue
        if 2022 <= day.year < 2100 and -20 < ct < 100:
            out[key(day.year, day.month)] = round(ct, 3)
    if not out:
        raise ValueError("Tabelle nicht gefunden")
    return {"rmw": {k: out[k] for k in sorted(out)[-36:]}}


def wanted(markt, today):
    """which official values are due -> [(name, url, parser)]"""
    prev = key(*shift(today.year, today.month, -1))
    out = []
    if prev not in markt["oemag"]:
        out.append(("OeMAG-Marktpreis", URL_OEMAG, parse_oemag))
    if prev not in markt["rmw"]:
        out.append(("Referenzmarktwert", URL_RMW, parse_rmw))
    if quarter(today.year, today.month) not in markt["quartal"]:
        out.append(("Quartalsmarktpreis", URL_QUARTAL, parse_quartal))
    return out


def update(data, markt, today, load=get):
    """Fetch what is missing -> (new data, error text)"""
    data, errors = {k: dict((data or {}).get(k) or {}) for k in TABLES}, []
    for name, url, parse in wanted(markt, today):
        try:
            for k, x in parse(load(url)).items():
                data[k].update(x)
        except ValueError as e:
            errors.append("%s: %s" % (name, e))
    return data, "; ".join(errors)


def overview(feed, today, months=13):
    """for the settings and the chart: published values and the estimate of this month"""
    rows = []
    for i in range(1 - months, 1):
        y, m = shift(today.year, today.month, i)
        a, b = feed.month("oemag", y, m), feed.month("rmw", y, m)
        rows.append({"monat": key(y, m), "oemag": a[0], "oemag_fix": a[1], "rmw": b[0], "rmw_fix": b[1]})
    return rows
