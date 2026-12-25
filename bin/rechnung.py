"""Stromrechnung: Monat und Abrechnungsjahr hochgerechnet, mit allen Fixkosten.

Fertige Tage werden je Stunde aufgehoben (Bezug, Lieferung, Börsenpreis). Tage ohne Netzmessung werden aus Verbrauch, PV und
Speicher nachgerechnet, alle übrigen Tage kommen aus einem Jahresmodell: Verbrauch der letzten Wochen, Heizbedarf nach
typischer Monatstemperatur, PV-Ertrag nach Jahreszeit, Börsenpreise desselben Monats im letzten Jahr.
Alle Preise laufen durch dieselben Funktionen wie der Strompreis in der Übersicht; die Netztarife gelten je Datum.
"""
import calendar
import datetime
import math

import einspeisung
import prices

DEFAULTS = {"anbieter": "", "grundgebuehr_eur": 0.0, "lieferung_grund_eur": 0.0, "rechnung_monat_start": 1,
            "rechnung_bezug_kwh": 0.0, "rechnung_lieferung_kwh": 0.0}
FLOATS = {"grundgebuehr_eur": (0, 100), "lieferung_grund_eur": (0, 100), "rechnung_bezug_kwh": (0, 200000), "rechnung_lieferung_kwh": (0, 200000)}
KEEP_DAYS = 800
MIN_TAGE = 3
SPEICHER_ETA = 0.88
HEIZGRENZE = 15.0
MONATE = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
# typical values for the populated areas of Austria: mean temperature, share of the yearly PV yield in %, sunrise and sunset (local time)
TEMPERATUR = (0.0, 1.5, 6.0, 11.0, 15.5, 19.0, 21.0, 20.5, 16.0, 10.5, 5.0, 1.0)
PV_ANTEIL = (3.0, 5.2, 9.0, 11.6, 13.0, 13.3, 13.8, 12.2, 8.9, 5.6, 2.6, 1.8)
SONNE = einspeisung.SONNE
TAGESARTEN = (0.35, 1.0, 1.65)          # dull, normal and sunny day

VALUES = [
    ("rechnung_monat_bisher_eur", "Stromrechnung Monat bisher", "€", True),
    ("rechnung_monat_eur", "Stromrechnung Monat (Prognose)", "€", True),
    ("rechnung_monat_erloes_eur", "Einspeiseerlös Monat (Prognose)", "€", True),
    ("rechnung_jahr_eur", "Stromrechnung Jahr (Prognose)", "€", True),
    ("rechnung_jahr_erloes_eur", "Einspeiseerlös Jahr (Prognose)", "€", True),
    ("rechnung_jahr_bezug_kwh", "Netzbezug Jahr (Prognose)", "kWh", True),
    ("rechnung_folgejahr_eur", "Stromrechnung Folgejahr (Prognose)", "€", True),
    ("rechnung_jahr_gemessen_proz", "Stromrechnung Jahr: Anteil gemessen", "%", True),
]
PARTS = ("energie", "grund", "netz", "netz_fix", "leistung", "abgaben", "abgaben_fix")


def key(y, m):
    return "%04d-%02d" % (y, m)


def shift(y, m, n):
    i = y * 12 + m - 1 + n
    return i // 12, i % 12 + 1


def month_days(y, m):
    return [datetime.date(y, m, d) for d in range(1, calendar.monthrange(y, m)[1] + 1)]


# ------------------------------------------------------------------ exchange prices of the last year

def months_wanted(book, today):
    """complete months without prices, newest first (the last 13)"""
    have = book.get("boerse") or {}
    return [k for k in (key(*shift(today.year, today.month, -i)) for i in range(1, 14)) if k not in have]


def month_profile(rows):
    """price rows of one month -> 24 hourly means in ct/kWh"""
    acc = [[0.0, 0] for _ in range(24)]
    for r in rows:
        a = acc[datetime.datetime.fromtimestamp(r["start"]).hour]
        a[0], a[1] = a[0] + r["ct"], a[1] + 1
    return [round(s / n, 3) for s, n in acc] if all(n for _, n in acc) else None


def spot_profile(book, recent, y, m, today):
    """24 hourly spot prices for a month without own prices: that month itself, the same month of another year, or the last weeks"""
    have = book.get("boerse") or {}
    if (y, m) == (today.year, today.month) and recent:
        return recent
    if key(y, m) in have:
        return have[key(y, m)]
    same = [k for k in have if int(k[5:]) == m and k < key(y, m)]
    return have[max(same)] if same else recent


# ------------------------------------------------------------------ energy of a day

def balance(load, pv, usable, kw, soc=0.0):
    """hourly load and PV through the battery -> (import, export, battery content at the end)"""
    imp, exp = [], []
    for need, sun in zip(load, pv):
        net = need - sun
        if net < 0:
            x = min(-net, kw, max(0.0, usable - soc) / SPEICHER_ETA)
            soc += x * SPEICHER_ETA
            imp.append(0.0)
            exp.append(-net - x)
        else:
            x = min(net, kw, soc)
            soc -= x
            imp.append(net - x)
            exp.append(0.0)
    return imp, exp, soc


def sun_shape(m):
    a, b = SONNE[m - 1]
    s = [max(0.0, math.sin(math.pi * (h + 0.5 - a) / (b - a))) ** 1.3 if a < h + 0.5 < b else 0.0 for h in range(24)]
    return [x / sum(s) for x in s]


def pv_year(actual, base, today):
    """expected yearly PV yield in kWh; actual = {date: kWh}, base = production before the own counting ({"d","monat","jahr"})"""
    def share(a, b):
        """expected share of the year from day a up to and including b"""
        out, d = 0.0, a
        while d <= b:
            out += PV_ANTEIL[d.month - 1] / 100 / calendar.monthrange(d.year, d.month)[1]
            d += datetime.timedelta(days=1)
        return out
    best = None
    for y in (today.year, today.year - 1):
        own = {d: x for d, x in actual.items() if d[:4] == str(y)}
        first, last = datetime.date(y, 1, 1), min(today - datetime.timedelta(days=1), datetime.date(y, 12, 31))
        if base and str(base.get("d", ""))[:4] == str(y) and base.get("jahr"):
            got = float(base["jahr"]) + sum(x for d, x in own.items() if d >= base["d"])
            part = share(first, last)
        elif own:
            got, part = sum(own.values()), sum(share(d, d) for d in (datetime.date.fromisoformat(k) for k in own))
        else:
            continue
        if part > 0.02 and (best is None or part > best[1] + 0.3):
            best = (got / part, part)
    return best[0] if best else (0.0 if actual else None)


def build(history, temps, k, pv_kwh, battery, grenze=HEIZGRENZE):
    """Model of a typical day per month -> {month: (24 import, 24 export)}; battery = (usable kWh, kW)"""
    days = [(d, e) for d, e in sorted(history.items()) if len(e.get("load") or []) == 24 and (e.get("n") or 0) >= 200][-56:]
    if len(days) < MIN_TAGE:
        return None
    level = sum(sum(e["load"]) for _, e in days) / len(days)
    cold = [max(0.0, grenze - temps.get(d, TEMPERATUR[int(d[5:7]) - 1])) for d, _ in days]
    mean_cold = sum(cold) / len(cold)
    shape = [sum(e["load"][h] for _, e in days) / len(days) / level if level else 1 / 24.0 for h in range(24)]
    out = {}
    for m in range(1, 13):
        load = max(0.35 * level, level + (k or 0.0) * (max(0.0, grenze - TEMPERATUR[m - 1]) - mean_cold))
        sun = pv_kwh * PV_ANTEIL[m - 1] / 100 / (365.25 / 12)
        day, imp, exp, soc = [x * load for x in shape], [0.0] * 24, [0.0] * 24, 0.0
        for turn in range(2):                                       # the first round only settles the battery
            for f in TAGESARTEN:
                a, b, soc = balance(day, [x * sun * f for x in sun_shape(m)], battery[0], battery[1], soc)
                if turn:
                    imp, exp = [x + y / len(TAGESARTEN) for x, y in zip(imp, a)], [x + y / len(TAGESARTEN) for x, y in zip(exp, b)]
        out[m] = (imp, exp)
    return out


def scale(model, records, cfg, today):
    """Fit the model to the last yearly bill (when entered) or to the days known so far -> (factor import, factor export)"""
    out = []
    for i, name, field in ((0, "b", "rechnung_bezug_kwh"), (1, "l", "rechnung_lieferung_kwh")):
        year = float(cfg.get(field) or 0)
        if year:
            total = sum(sum(model[m][i]) * calendar.monthrange(2027, m)[1] for m in model)
            out.append(year / total if total > 1 else 1.0)
            continue
        known = [d for d in sorted(records) if d >= (today - datetime.timedelta(days=42)).isoformat()]
        real, est = sum(sum(records[d][name]) for d in known), sum(sum(model[int(d[5:7])][i]) for d in known)
        out.append(min(1.4, max(0.7, real / est)) if len(known) >= 7 and est > 5 else 1.0)
    return out


def remember(book, history, series, recent, battery, today):
    """Add the finished days to the book -> changed?"""
    rec, changed = book.setdefault("tage", {}), False
    known = {r["start"]: r["ct"] for r in series}
    soc = 0.0
    for d, e in sorted(history.items()):
        if d >= today.isoformat() or len(e.get("load") or []) != 24:
            continue
        measured = (e.get("netz_n") or 0) >= 260
        if (d in rec and (rec[d]["m"] or not measured)) or (not measured and (e.get("n") or 0) < 200):
            continue
        if measured:
            imp, exp = e["bezug"], e["lieferung"]
        else:
            imp, exp, soc = balance(e["load"], e.get("pv") or [0.0] * 24, battery[0], battery[1], soc)
        day = datetime.date.fromisoformat(d)
        prof = spot_profile(book, recent, day.year, day.month, today)
        if not prof:
            continue
        t0 = datetime.datetime(day.year, day.month, day.day)
        spot = [known.get(int((t0 + datetime.timedelta(hours=h)).timestamp()), prof[h]) for h in range(24)]
        rec[d] = {"b": [round(x, 3) for x in imp], "l": [round(x, 3) for x in exp], "p": [round(x, 2) for x in spot], "m": int(measured)}
        changed = True
    for d in sorted(rec)[:-KEEP_DAYS]:
        rec.pop(d)
    return changed


# ------------------------------------------------------------------ the bill

class Tariff:
    """Prices per hour, resolved once per day and tariff zone (a year has 8760 hours)"""

    def __init__(self, tarife, cfg, feed=None):
        self.tarife, self.cfg, self.store = tarife, cfg, {}
        self.feed = feed or einspeisung.Feed(cfg, einspeisung.merged(tarife, None))
        self.others = [t for t in self.feed.markt["tarife"] if t is not self.feed.tarif]      # what the same feed-in would have paid elsewhere
        self.tables, self.windows = {}, bool(cfg.get("price_windows"))
        self.changes = sorted(str(e.get("gueltig_ab")) for e in (tarife or {}).get("ab") or [])
        self.edges = sorted({int(x) for z in [z for t in [tarife or {}] + list((tarife or {}).get("ab") or []) for z in t.get("zeittarife") or []]
                             for x in (str(z.get("von", "0")).split(":")[0], str(z.get("bis", "0")).split(":")[0]) if x.isdigit()})

    def grid(self, dt):
        """tariff at dt; the same within a month, a table period and a part of the day"""
        part = (sum(1 for c in self.changes if c <= dt.date().isoformat()), dt.year, dt.month, sum(1 for e in self.edges if e <= dt.hour))
        if part not in self.store:
            self.store[part] = prices.resolve_grid(self.tarife, self.cfg, dt)
        return self.store[part]

    def markup(self, dt):
        return prices.markups_for(self.cfg, dt)[0]


def empty(tariff):
    return dict({p: 0.0 for p in PARTS}, erloes=0.0, bezug=0.0, lieferung=0.0, nieder=0.0, **{"tarif:" + t["id"]: 0.0 for t in tariff.others})


def add_day(sums, day, imp, exp, spot, tariff, hours=range(24)):
    """net € of the hours of one day"""
    m = None
    for h in hours:
        dt = datetime.datetime(day.year, day.month, day.day, h)
        if m is None or tariff.windows:
            m = tariff.markup(dt)
        b, x = imp[h], exp[h]
        sums["bezug"], sums["lieferung"] = sums["bezug"] + b, sums["lieferung"] + x
        sums["energie"] += b * (spot[h] + m["bezug_aufschlag_ct"]) / 100
        if x:
            sums["erloes"] += x * tariff.feed.price(spot[h], m, dt) / 100
            for t in tariff.others:
                sums["tarif:" + t["id"]] += x * tariff.feed.price(spot[h], m, dt, t) / 100
        g = tariff.grid(dt)
        if g:
            sums["netz"] += b * (g["netznutzung_ct"] + g["netzverlust_ct"]) / 100
            sums["abgaben"] += b * (g["elektrizitaetsabgabe_ct"] + g["oekostrom_foerderbeitrag_ct"] + g["gebrauchsabgabe_ct"]) / 100
            if g["niedertarif"]:
                sums["nieder"] += b


def add_fixed(sums, y, m, peak, tariff, cfg, power_cost):
    """net € per month: base fee of the supplier, flat fees of the grid, price of the highest quarter hour"""
    sums["grund"] += float(cfg.get("grundgebuehr_eur") or 0)
    sums["erloes"] -= float(cfg.get("lieferung_grund_eur") or 0)
    for t in tariff.others:
        sums["tarif:" + t["id"]] -= float(t.get("grund_eur") or 0)
    g = tariff.grid(datetime.datetime(y, m, 15, 12))
    if g:
        sums["netz_fix"] += g["messentgelt_monat_eur"] + g["grundpauschale_jahr_eur"] / 12.0
        sums["abgaben_fix"] += g["oekostrompauschale_jahr_eur"] / 12.0
        if g["leistung_eur_kw"] > 0:
            sums["leistung"] += power_cost(peak, g, 0)


def finish(sums, mwst):
    """gross amounts; the feed-in is paid out without VAT"""
    f = 1 + mwst / 100.0
    net = sum(sums[p] for p in PARTS)
    out = {"energie": sums["energie"], "grund": sums["grund"], "netz": sums["netz"] + sums["netz_fix"], "leistung": sums["leistung"],
           "abgaben": sums["abgaben"] + sums["abgaben_fix"], "ust": net * (f - 1), "summe": net * f, "erloes": sums["erloes"], "saldo": net * f - sums["erloes"],
           "bezug_kwh": sums["bezug"], "lieferung_kwh": sums["lieferung"]}
    return {k: round(x, 2 if not k.endswith("kwh") else 0) for k, x in out.items()}


def feed_in(tariff, total):
    """the feed-in of the year with every known tariff, best first"""
    kwh = total["lieferung"]
    if kwh < 1:
        return []
    rows = [{"name": tariff.feed.name(), "eur": total["erloes"], "aktiv": 1}]
    rows += [{"name": tariff.feed.name(t), "eur": total["tarif:" + t["id"]], "hinweis": t.get("hinweis") or "", "aktiv": 0} for t in tariff.others]
    return [dict(r, eur=round(r["eur"]), ct=round(r["eur"] / kwh * 100, 2)) for r in sorted(rows, key=lambda r: -r["eur"])]


def compute(cfg, book, tarife, history, today_done, series, model, peaks, now, power_cost, feed=None):
    """today_done = running day from the meter or None; peaks = {"monate": {"YYYY-MM": kW measured}, "typisch": kW}
    -> (values, details for the page) or ({}, None) while there is not enough data"""
    today = datetime.date.fromtimestamp(now)
    recent = month_profile([r for r in series if now - 14 * 86400 <= r["start"]])
    rec, hour = book.get("tage") or {}, datetime.datetime.fromtimestamp(now).hour
    if not model or not (recent or book.get("boerse")):
        return {}, None
    fb, fl = scale(model, rec, cfg, today)
    tariff, mwst = Tariff(tarife, cfg, feed), float(cfg.get("bezug_mwst_pct") or 0)
    known = {r["start"]: r["ct"] for r in series}
    typical = {m: ([x * fb for x in model[m][0]], [x * fl for x in model[m][1]]) for m in model}

    def month(y, m):
        """-> (sums of the month, sums up to now, measured days)"""
        total, sofar, measured = empty(tariff), empty(tariff), 0
        prof = spot_profile(book, recent, y, m, today)
        if not prof:
            return None
        for day in month_days(y, m):
            r = rec.get(day.isoformat())
            if r and day < today:
                add_day(total, day, r["b"], r["l"], r["p"], tariff)
                measured += r["m"]
            elif day == today:
                imp, exp = typical[m]
                t0 = datetime.datetime(y, m, day.day)
                spot = [known.get(int((t0 + datetime.timedelta(hours=h)).timestamp()), prof[h]) for h in range(24)]
                if today_done and (today_done.get("netz_n") or 0) > 0:
                    done = (today_done["bezug"], today_done["lieferung"])
                    add_day(total, day, done[0], done[1], spot, tariff, range(hour + 1))
                    sofar = dict(total)
                    add_day(total, day, imp, exp, spot, tariff, range(hour + 1, 24))
                    measured += 1
                else:
                    add_day(total, day, imp, exp, spot, tariff)
            else:
                add_day(total, day, typical[m][0], typical[m][1], prof, tariff)
            if day < today:
                sofar = dict(total)
        k = key(y, m)
        peak = peaks["monate"].get(k)
        if peak is None or (y, m) == (today.year, today.month):
            peak = max(peak or 0.0, peaks["typisch"])
        for s in (total, sofar):
            add_fixed(s, y, m, peak, tariff, cfg, power_cost)
        return total, sofar, measured

    cache = {}

    def get(y, m):
        if (y, m) not in cache:
            cache[(y, m)] = month(y, m)
        return cache[(y, m)]

    def year(y, m):
        """12 months from y-m on"""
        rows, total, measured, days = [], empty(tariff), 0, 0
        for i in range(12):
            a, b = shift(y, m, i)
            got = get(a, b)
            if got is None:
                return None
            for p in total:
                total[p] += got[0][p]
            f = finish(got[0], mwst)
            n = len(month_days(a, b))
            measured, days = measured + got[2], days + n
            rows.append({"monat": key(a, b), "name": MONATE[b - 1][:3], "summe": f["summe"], "erloes": f["erloes"], "gemessen": round(got[2] / float(n), 2)})
        return dict(finish(total, mwst), einspeisung=feed_in(tariff, total), monate=rows, gemessen=round(100.0 * measured / days), von="%s %d" % (MONATE[m - 1], y),
                    bis="%s %d" % (MONATE[rows and int(rows[-1]["monat"][5:]) - 1], int(rows[-1]["monat"][:4])))

    this = get(today.year, today.month)
    if this is None:
        return {}, None
    first = int(cfg.get("rechnung_monat_start") or 1)
    y0 = today.year if today.month >= first else today.year - 1
    jahr, folge = year(y0, first), year(y0 + 1, first)
    mon, bis = finish(this[0], mwst), finish(this[1], mwst)
    v = {"rechnung_monat_bisher_eur": bis["summe"], "rechnung_monat_eur": mon["summe"], "rechnung_monat_erloes_eur": mon["erloes"]}
    if jahr:
        v.update(rechnung_jahr_eur=jahr["summe"], rechnung_jahr_erloes_eur=jahr["erloes"], rechnung_jahr_bezug_kwh=jahr["bezug_kwh"], rechnung_jahr_gemessen_proz=jahr["gemessen"])
    if folge:
        v["rechnung_folgejahr_eur"] = folge["summe"]
    return v, {"monat": dict(mon, name="%s %d" % (MONATE[today.month - 1], today.year), gemessen=round(100.0 * this[2] / len(month_days(today.year, today.month)))),
               "bisher": bis, "jahr": jahr, "folgejahr": folge, "netz_neu": compare(tarife, cfg, typical, peaks["typisch"], mwst, power_cost),
               "angepasst": bool(cfg.get("rechnung_bezug_kwh")), "stand": int(now)}


def grid_year(area, table, normal, low, peak, power_cost):
    """net grid costs of one year: energy, losses, flat fee and price for the peak"""
    fx = table.get("fixkosten") or {}
    flat = float(area.get("messentgelt_monat_eur", fx.get("messentgelt_monat_eur") or 0)) * 12 + float(area.get("grundpauschale_jahr_eur", fx.get("grundpauschale_jahr_eur") or 0))
    ct = float(area.get("netznutzung_ct") or 0)
    loss = float(area.get("netzverlust_ct", table.get("netzverlust_default_ct") or 0))
    return (normal * ct + low * float(area.get("netznutzung_snap_ct", ct)) + (normal + low) * loss) / 100 + flat + (12 * power_cost(peak, area, 0) if area.get("leistung_eur_kw") else 0.0)


def compare(tarife, cfg, typical, peak, mwst, power_cost):
    """Old grid tariff against the new one with a price for the monthly peak, like the check of E-Control. None when already in force or unknown."""
    name = cfg.get("grid_area")
    if not cfg.get("grid_enabled"):
        return None
    entries = sorted((tarife or {}).get("ab") or [], key=lambda e: e.get("gueltig_ab", ""))
    new = next((e for e in entries if ((e.get("gebiete") or {}).get(name) or {}).get("leistung_eur_kw")), None)
    if not new:
        return None
    start = datetime.date.fromisoformat(new["gueltig_ab"])
    old = prices.tarife_at(tarife, start - datetime.timedelta(days=1))
    normal = low = 0.0
    for m in range(1, 13):
        n = calendar.monthrange(2027, m)[1]
        for h, x in enumerate(typical[m][0]):
            if prices.low_tariff(new, datetime.datetime(max(2028, start.year), m, 15, h)):
                low += x * n
            else:
                normal += x * n
    f, area = 1 + mwst / 100.0, new["gebiete"][name]
    before = old["gebiete"][name]
    if cfg.get("power_tariff"):
        before = dict(before, **(before.get("gemessen") or {}))
    a = grid_year(before, old, normal, low, peak, power_cost) * f
    cost = lambda kw: grid_year(area, new, normal, low, kw, power_cost) * f  # noqa: E731
    return {"ab": new["gueltig_ab"], "alt": round(a), "neu": round(cost(peak)), "spitze_kw": round(peak, 1), "je_kw": round(cost(peak) - cost(max(0.0, peak - 1))),
            "eur_kw": area["leistung_eur_kw"], "eur_kw_ueber10": area.get("leistung_ueber10_eur_kw"), "min_kw": area.get("leistung_min_kw") or 0,
            "entwurf": "Entwurf" in str(new.get("stand", ""))}
