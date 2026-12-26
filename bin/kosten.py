"""Was der Strom kostet: Netzbezug und Einspeisung je Stunde des Energiefahrplans in Euro, aufgeteilt auf die Geräte,
und daraus die erwarteten Stromkosten von heute und morgen, die Ersparnis und eine Warnung, wenn der Tag teurer wird."""
import datetime

import advisor
import fahrplan

GERAETE = ("autos", "wwpower", "wp1", "wp2")   # measured often enough to know the hour
WARN_EUR, WARN_ANTEIL = 1.0, 0.2  # both must be exceeded before the day counts as dearer
GRUENDE = {"autos": "Autos laden", "ww": "Warmwasser", "heiz": "Heizung", "haus": "übriges Haus"}
KEEP = 30                        # morning forecasts kept
FRUEH_H = 6                      # a forecast of the day counts as "in the morning" until this hour

VALUES = [
    ("kosten_erwartet_heute_eur", "Stromkosten heute erwartet", "€", True),
    ("kosten_erwartet_morgen_eur", "Stromkosten morgen erwartet", "€", True),
    ("erloes_erwartet_heute_eur", "Einspeiseerlös heute erwartet", "€", True),
    ("erloes_erwartet_morgen_eur", "Einspeiseerlös morgen erwartet", "€", True),
    ("ersparnis_heute_eur", "Ersparnis heute gegenüber Tagesschnittpreis", "€", True),
    ("ersparnis_monat_eur", "Ersparnis Monat gegenüber Tagesschnittpreis", "€", True),
    ("plan_ersparnis_eur", "Ersparnis laut Fahrplan gegenüber sofort", "€", True),
    ("kosten_warnung", "Tag wird teurer als erwartet (1/0)", "", True),
    ("kosten_warnung_text", "Tag wird teurer als erwartet: Grund", "", False),
    ("kosten_monat_seit", "Stromkosten Monat gezählt seit", "", False),
]


def per_hour(hours, lanes, stack=None):
    """-> {hour start: {"bezug": kWh, "lieferung": kWh, "kosten": €, "erloes": €, "pv": kWh, "teile": {(colour, name): €}, "kwh": {(colour, name): kWh}}}
    What the sun and the battery do not cover is bought; devices running in the same hour share it by their power, so that the parts add up."""
    stack, out = stack or fahrplan.layers(hours, lanes), {}
    gives = fahrplan.supply(hours, lanes, stack)
    for h in hours:
        ts, r = h["ts"], advisor.real(h)
        use = {(art, name): kw[ts] for art, name, kw in stack if ts in kw}
        load = sum(use.values())
        net = (load - h["pv"] - gives.get(ts, 0.0)) * h["part"]
        buy, sell = max(0.0, net), max(0.0, -net)
        cost = buy * r["bezug"] / 100
        out[ts] = {"bezug": buy, "lieferung": sell, "kosten": cost, "erloes": sell * r["lieferung"] / 100, "pv": h["pv"] * h["part"], "kwh": {k: kw * h["part"] for k, kw in use.items()},
                   "teile": {k: cost * kw / load for k, kw in use.items()} if load > 0 else {}}
    return out


def total(book, key):
    return sum(x[key] for x in book.values())


def expected(book, values, now):
    """-> values. Today = measured so far + the rest of the plan; tomorrow only when all of its prices are known"""
    today, v = datetime.date.fromtimestamp(now), {}
    day = lambda ts: datetime.date.fromtimestamp(ts)  # noqa: E731
    rest = {ts: x for ts, x in book.items() if day(ts) == today}
    # the plan has to reach midnight
    if rest and day(max(rest) + 3600) > today and values.get("kosten_heute_eur") is not None:
        v["kosten_erwartet_heute_eur"] = round(values["kosten_heute_eur"] + total(rest, "kosten"), 2)
        v["erloes_erwartet_heute_eur"] = round((values.get("erloes_heute") or 0) + total(rest, "erloes"), 2)
    nxt = today + datetime.timedelta(days=1)
    coming = {ts: x for ts, x in book.items() if day(ts) == nxt}
    if coming and min(coming) - 3600 in book and day(max(coming) + 3600) > nxt:
        v["kosten_erwartet_morgen_eur"], v["erloes_erwartet_morgen_eur"] = round(total(coming, "kosten"), 2), round(total(coming, "erloes"), 2)
    return v


def since(totals, today):
    """first day of this month with a cost, "" when it is the 1st or nothing is known"""
    keys = sorted(d for d, t in totals.items() if d[:7] == today.isoformat()[:7] and "kosten" in t)
    return "" if not keys or keys[0].endswith("-01") else "%d.%d." % (int(keys[0][8:]), int(keys[0][5:7]))


def balance(book, values, now):
    """expected kWh of today, measured so far + rest of the plan: {"autos", "ww", "heiz", "haus", "pv"}. A device without meter counts as part of the house."""
    g, today, out = values.get, datetime.date.fromtimestamp(now), {}
    if g("verbrauch_heute_kwh") is None:
        return None
    rest = [x for ts, x in book.items() if datetime.date.fromtimestamp(ts) == today]
    load = {}
    for x in rest:
        for (art, _), kwh in x["kwh"].items():
            load[art] = load.get(art, 0.0) + kwh
    house, coming = g("verbrauch_heute_kwh"), sum(load.values())
    for key, arts, meters in (("autos", (3, 4), ("autos_heute_kwh",)), ("ww", (2,), ("ww_strom_heute_kwh",)), ("heiz", (1,), ("wp1_heute_kwh", "wp2_heute_kwh"))):
        done = [g(m) for m in meters if g(m) is not None]
        if done:
            plan = sum(load.get(a, 0.0) for a in arts)
            out[key] = round(sum(done) + plan, 2)
            house, coming = house - sum(done), coming - plan
    out["haus"], out["pv"] = round(max(0.0, house + coming), 2), round((g("produktion_heute") or 0.0) + sum(x["pv"] for x in rest), 2)
    return out


def _de(x, d=2):
    return ("%.*f" % (d, x)).replace(".", ",")


def warning(book, now_kwh, values, hours_book, now):
    """Is the day getting clearly dearer than expected in the morning, and why? -> (values, tip or None). book = {date: {"eur", "kwh"}}"""
    v, x = {"kosten_warnung": 0, "kosten_warnung_text": "–"}, values.get("kosten_erwartet_heute_eur")
    first = book.get(datetime.date.fromtimestamp(now).isoformat())
    if x is None or not first or x - first["eur"] < max(WARN_EUR, WARN_ANTEIL * first["eur"]):
        return v, None
    today = datetime.date.fromtimestamp(now)
    buy = (values.get("bezug_heute_kwh") or 0.0) + sum(h["bezug"] for ts, h in hours_book.items() if datetime.date.fromtimestamp(ts) == today)
    ct, why, was = 100 * x / buy if buy > 0.1 else 0.0, [], first.get("kwh") or {}
    for key, name in GRUENDE.items():
        if key in was and key in (now_kwh or {}):
            why.append((now_kwh[key] - was[key], "%s: %s kWh mehr" % (name, _de(now_kwh[key] - was[key], 1))))
    if "pv" in was and now_kwh:
        why.append((was["pv"] - now_kwh["pv"], "Sonne: %s kWh weniger" % _de(was["pv"] - now_kwh["pv"], 1)))
    why = [(kwh, t) for kwh, t in sorted(why, reverse=True) if kwh >= 1.0][:2]
    text = "Erwartet sind jetzt %s € statt %s € am Morgen." % (_de(x), _de(first["eur"]))
    text += " Grund: %s." % ", ".join("%s (rund %s €)" % (t, _de(kwh * ct / 100)) for kwh, t in why) if why else " Der Grund ist aus den Messwerten nicht eindeutig."
    return {"kosten_warnung": 1, "kosten_warnung_text": text}, {"titel": "Heute wird es teurer als erwartet", "text": text, "aktiv": True, "art": "warnung"}


def measured(day, date, prices):
    """What the devices really cost on one day -> {device: {"kwh", "eur", "spart"}}.
    spart = against the same kWh from the grid at the mean price of the day; own sunshine and cheap hours both count."""
    d, out = datetime.date.fromisoformat(date), {}
    ct = [(prices.get(int(datetime.datetime(d.year, d.month, d.day, h).timestamp())) or (None,))[0] for h in range(24)]
    known = [x for x in ct if x is not None]
    if len(known) < 23 or (day.get("netz_n") or 0) <= 0:
        return out
    mean = sum(known) / len(known)
    for k in GERAETE:
        g = (day.get("geraete") or {}).get(k)
        if not g or sum(g["h"]) < 0.1:
            continue
        kwh = cost = 0.0
        for h, x in enumerate(g["h"]):
            if x > 0 and ct[h] is not None:
                load = max(day["load"][h], x)
                kwh, cost = kwh + x, cost + x * min(1.0, day["bezug"][h] / load) * ct[h] / 100
        out[k] = {"kwh": round(kwh, 2), "eur": round(cost, 3), "spart": round(kwh * mean / 100 - cost, 3)}
    return out


def month(totals, today, names):
    """sums of this month -> {"zeilen": [{"name", "kwh", "eur", "spart"}], "seit"} or None"""
    days_ = {d: t["geraete_eur"] for d, t in totals.items() if d[:7] == today.isoformat()[:7] and t.get("geraete_eur")}
    if not days_:
        return None
    rows = []
    for k in GERAETE:
        x = [t[k] for t in days_.values() if k in t]
        if x:
            rows.append(dict({"name": names.get(k) or k}, **{f: round(sum(y[f] for y in x), 2) for f in ("kwh", "eur", "spart")}))
    first = min(days_)
    return {"zeilen": rows, "seit": "%d.%d." % (int(first[8:]), int(first[5:7]))}


def _extra(hours, kws, used):
    """€ that running kws = {hour start: kW} adds to the bill, lost feed-in included; used = kW already taken by other devices, is added up"""
    out = 0.0
    for h in hours:
        kw, r, busy = kws.get(h["ts"], 0.0), advisor.real(h), used.get(h["ts"], 0.0)
        if kw > 0:
            own = min(kw, max(0.0, h["pv"] - h["load"] - busy))
            out += (own * r["lieferung"] + (kw - own) * r["bezug"]) * h["part"] / 100
            used[h["ts"]] = busy + kw
    return out


def _at_once(hours, kwh, kw, limit, used):
    """{hour: kW} when the same amount starts right away, as fast as the limit of the grid leaves room beside the other devices"""
    out = {}
    for h in hours:
        if kwh <= 0.01:
            break
        p = min(kw, kwh / max(0.05, h["part"]), max(0.0, limit + h["pv"] - h["load"] - used.get(h["ts"], 0.0)) if limit else kw)
        if p > 0:
            out[h["ts"]] = p
            kwh -= p * h["part"]
    return out if kwh <= 0.01 else None


def against_now(hours, lanes, car_kw, limit=None):
    """{name: €} the timetable saves against switching everything on at once; hot water against its usual hours"""
    out, part, planned, direct = {}, {h["ts"]: h["part"] for h in hours}, {}, {}
    for la in lanes:
        run = {ts: kw for ts, (kw, _) in la["h"].items() if kw and ts in part}
        kwh = sum(kw * part[ts] for ts, kw in run.items())
        if la.get("art") not in (2, 3, 4, 6) or kwh < 0.1:
            continue
        if la["art"] == 2:
            usual = la.get("sonst") or {}
            whole = sum(kw * part[ts] for ts, kw in usual.items() if ts in part)
            if whole < 0.1:
                continue
            other = {ts: kw * kwh / whole for ts, kw in usual.items()}
        else:
            other = _at_once(hours, kwh, car_kw if la["art"] != 6 else kwh / 2, limit, direct)
            if other is None:                                             # would not get done in the known hours: nothing to compare
                continue
        out[la["name"]] = round(_extra(hours, other, direct) - _extra(hours, run, planned), 2)
    return out


def remember(book, values, now, kwh=None):
    """Keep what the day was expected to cost in the morning -> True when added"""
    d, x = datetime.datetime.fromtimestamp(now), values.get("kosten_erwartet_heute_eur")
    key = d.date().isoformat()
    if x is None or d.hour >= FRUEH_H or key in book:
        return False
    book[key] = {"eur": x, "kwh": kwh}
    for k in sorted(book)[:-KEEP]:
        book.pop(k)
    return True


def days(totals, book, today, n=14):
    """[{"tag", "kosten", "erloes", "bezug", "lieferung", "plan"}] of the last complete days that were measured almost completely"""
    keys = sorted(d for d, t in totals.items() if d < today.isoformat() and d >= (today - datetime.timedelta(days=n)).isoformat() and "kosten" in t and (t.get("netz_anteil") or 0) >= 0.9)
    return [{"tag": d, "plan": (book.get(d) or {}).get("eur"), **{k: totals[d].get(k) or 0.0 for k in ("kosten", "erloes", "bezug", "lieferung")}} for d in keys]
