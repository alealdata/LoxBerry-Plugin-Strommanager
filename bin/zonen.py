"""Vier Preiszonen je Tag: zusammenhängende Zeitfenster mit Preisstufe 1 (günstigste) bis 4 (teuerste).

Automatisch werden die Grenzen so gelegt, dass die Preise innerhalb einer Zone möglichst ähnlich sind; alternativ gelten feste
Uhrzeiten. Die Empfehlung einer Zone fasst die Stundenpläne von Speicher, Autos, Warmwasser, Heizung und Geräten zusammen.
"""
import datetime

import advisor
import prices

N = 4
MIN_H = 2                          # shortest zone of the automatic mode
FLACH_CT = 2.0                     # smaller differences between the zones are not worth shifting anything
DEFAULTS = {"zonen_modus": "auto", "zone2_ab": 6, "zone3_ab": 10, "zone4_ab": 17}
STARTS = ("zone2_ab", "zone3_ab", "zone4_ab")
STUFEN = {1: "am günstigsten", 2: "günstig", 3: "teurer", 4: "am teuersten"}


def defs():
    out = [("zone_nr", "Preiszone jetzt (1 bis 4)", "", True), ("zone_stufe", "Preisstufe jetzt (1 günstigste bis 4 teuerste)", "", True),
           ("zone_ende", "Preiszone jetzt gilt bis", "", False), ("zone_rat", "Preiszone jetzt: Empfehlung", "", False)]
    for day, name in (("heute", "heute"), ("morgen", "morgen")):
        for i in range(1, N + 1):
            k, la = "%s_zone%d_" % (day, i), "Preiszone %d %s" % (i, name)
            out += [(k + "zeit", la + " Zeit", "", False), (k + "stufe", la + " Stufe (0 noch unbekannt)", "", True),
                    (k + "ct", la + " Bezugspreis", "ct/kWh", True), (k + "rat", la + " Empfehlung", "", False)]
    return out


def split(values, n=N, least=MIN_H):
    """-> start indexes of n neighbouring groups with the smallest squared deviation inside the groups"""
    m = len(values)
    s1, s2 = [0.0], [0.0]
    for x in values:
        s1.append(s1[-1] + x)
        s2.append(s2[-1] + x * x)
    cost = lambda a, b: s2[b] - s2[a] - (s1[b] - s1[a]) ** 2 / (b - a)  # noqa: E731
    best = {(0, 0): (0.0, [])}
    for g in range(1, n + 1):
        for b in range(g * least, m - (n - g) * least + 1):
            opts = [(best[(g - 1, a)][0] + cost(a, b), best[(g - 1, a)][1] + [a]) for a in range((g - 1) * least, b - least + 1) if (g - 1, a) in best]
            best[(g, b)] = min(opts, key=lambda o: (round(o[0], 6), o[1]))
    return best[(n, m)][1]


def bounds(rows, cfg):
    if cfg.get("zonen_modus") == "fix":
        hour = [datetime.datetime.fromtimestamp(r["ts"]).hour for r in rows]
        return [0] + [next(i for i, h in enumerate(hour) if h >= int(cfg[k])) for k in STARTS]
    return split([r["bezug"] for r in rows])


def _hm(ts, end=False):
    t = datetime.datetime.fromtimestamp(ts).strftime("%H:%M")
    return "24:00" if end and t == "00:00" else t


def advice(rows, stufe, flat, sun, actions, now):
    """what the hourly plans want in this zone, as list; without a plan a hint from the price"""
    if rows[-1]["ts"] + 3600 <= now:
        return ["vorbei"]
    open_ = [r["ts"] for r in rows if r["ts"] + 3600 > now]
    out = []
    for text, stamps, *_ in actions:
        hit = [t for t in open_ if t in stamps]
        if hit:
            out.append(text if len(hit) == len(open_) else "%s %s" % (text, advisor.spans(hit, now).replace("morgen ", "").replace("–00:00", "–24:00")))
    if out:
        return out
    if sun:
        return ["Sonnenstrom nutzen"]
    if flat:
        return ["Normalbetrieb"]
    return [{1: "Gute Zeit für große Verbraucher", 4: "Große Verbraucher vermeiden"}.get(stufe, "Normalbetrieb")]


def day(series, start, cfg, pv, load, t0, actions, now):
    """Zones of the day that begins at `start`; [] while its prices are not complete"""
    date = datetime.date.fromtimestamp(start)
    rows = [r for r in series if datetime.date.fromtimestamp(r["ts"]) == date]
    if len(rows) < 23:
        return []
    cut = bounds(rows, cfg) + [len(rows)]
    zones = []
    for i, (a, b) in enumerate(zip(cut, cut[1:]), 1):
        part = rows[a:b]
        over = 0.0
        for r in part:
            h = int((r["ts"] - t0) // 3600)
            if pv and load and 0 <= h < min(len(pv), len(load)) and pv[h] is not None and load[h] is not None:
                over += max(0.0, pv[h] - load[h])
        zones.append({"nr": i, "von": part[0]["ts"], "bis": part[-1]["ts"] + 3600, "zeit": "%s–%s" % (_hm(part[0]["ts"]), _hm(part[-1]["ts"] + 3600, True)),
                      "stunden": len(part), "ct": round(sum(r["bezug"] for r in part) / len(part), 1), "lieferung": round(sum(r["lieferung"] for r in part) / len(part), 1),
                      "ueberschuss": round(over, 1), "teile": prices.parts(part), "rows": part})
    for stufe, z in enumerate(sorted(zones, key=lambda z: (z["ct"], z["nr"])), 1):
        z["stufe"], z["text"] = stufe, STUFEN[stufe]
    flat = max(z["ct"] for z in zones) - min(z["ct"] for z in zones) < FLACH_CT
    for z in zones:
        z["aktionen"] = advice(z.pop("rows"), z["stufe"], flat, z["ueberschuss"] >= 0.5, actions, now)
        z["rat"] = "; ".join(z["aktionen"])
        z["jetzt"], z["flach"] = int(z["von"] <= now < z["bis"]), int(flat)
    return zones


def compute(series, cfg, pv, load, t0, actions, now):
    """-> (values, {"heute": zones, "morgen": zones})"""
    next_day = datetime.datetime.combine(datetime.date.fromtimestamp(now) + datetime.timedelta(days=1), datetime.time()).timestamp()
    days, v = {"heute": day(series, t0, cfg, pv, load, t0, actions, now), "morgen": day(series, next_day, cfg, pv, load, t0, actions, now)}, {}
    for name, zones in days.items():
        for i in range(1, N + 1):
            z, k = zones[i - 1] if zones else None, "%s_zone%d_" % (name, i)
            v[k + "zeit"], v[k + "stufe"], v[k + "rat"] = (z["zeit"], z["stufe"], z["rat"]) if z else ("–", 0, "Preise noch nicht bekannt")
            v[k + "ct"] = z["ct"] if z else 0.0
    cur = next((z for z in days["heute"] if z["jetzt"]), None)
    if cur:
        v.update(zone_nr=cur["nr"], zone_stufe=cur["stufe"], zone_ende=cur["zeit"].split("–")[1], zone_rat=cur["rat"])
    else:
        v.update(zone_nr=0, zone_stufe=0, zone_ende="–", zone_rat="Preise noch nicht bekannt")
    return v, days


def clean(cfg, new):
    """settings from the web page -> new values, checked"""
    out = {}
    if "zonen_modus" in new:
        if new["zonen_modus"] not in ("auto", "fix"):
            raise ValueError("Preiszonen: Auswahl ungültig")
        out["zonen_modus"] = new["zonen_modus"]
    for k in STARTS:
        if k in new:
            try:
                out[k] = int(new[k])
            except (TypeError, ValueError):
                raise ValueError("Preiszonen: volle Stunde wählen") from None
    a, b, c = (dict(cfg, **out).get(k, DEFAULTS[k]) for k in STARTS)
    if not 0 < a < b < c < 24:
        raise ValueError("Preiszonen: Jede Zone muss später beginnen als die vorige")
    return out
