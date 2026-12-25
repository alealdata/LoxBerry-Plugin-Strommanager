"""Handlungsempfehlungen für Speicher, Autos und Geräte aus Preisen, PV-Prognose und Verbrauchsprognose.

Speicher: Für alle Stunden mit bekanntem Preis wird der günstigste Fahrplan berechnet (dynamische Programmierung über den
Ladestand) und mit dem normalen Eigenverbrauchsbetrieb verglichen. Nur wenn das mindestens MIN_VORTEIL_CT bringt, weicht
die Empfehlung vom Normalbetrieb ab. Das Plugin schaltet nichts, es liefert nur Werte.
Einheiten: kWh je Stunde und ct/kWh; Speicherinhalt = nutzbar abgegebene Energie.
"""
import datetime
import math

DEFAULTS = {"advisor_enabled": True, "battery_kwh": 0.0, "battery_min_soc": 20.0, "battery_kw": 5.0, "battery_wear_ct": 3.0,
            "battery_grid_charge": True, "car_kw": 11.0, "car_ready": "07:00"}
FLOATS = {"battery_kwh": (0, 200), "battery_min_soc": (0, 90), "battery_kw": (0.5, 50), "battery_wear_ct": (0, 50), "car_kw": (1, 22)}
LADEN_ETA = 0.88                # grid -> battery -> house
STEP = 0.25                     # kWh grid of the optimisation
MIN_VORTEIL_CT = 10.0
GERAETE_STUNDEN = 2
MODES = {0: "Normalbetrieb", 1: "Speicher halten", 2: "Speicher aus dem Netz laden"}


def defs(names):
    out = [("speicher_modus", "Speicher-Empfehlung (0 normal/1 halten/2 Netzladen)", "", True),
           ("speicher_text", "Speicher-Empfehlung", "", False),
           ("speicher_netzladen_kwh", "Speicher Netzladen geplant", "kWh", True),
           ("speicher_vorteil_ct", "Speicher Vorteil gegenüber Normalbetrieb", "ct", True),
           ("geraete_jetzt", "Geräte jetzt einschalten (1/0)", "", True), ("geraete_zeit", "Beste Zeit für Geräte", "", False)]
    for i in (1, 2):
        n = names.get(i) or "Auto %d" % i
        out += [("auto%d_laden_jetzt" % i, n + " jetzt laden (1/0)", "", True), ("auto%d_laden_zeit" % i, n + " beste Ladezeit", "", False),
                ("auto%d_laden_ct" % i, n + " Ladepreis im Plan", "ct/kWh", True)]
    return out


def build_hours(prices, pv, load, day_start, now):
    """Hours from now on with known price: [{"ts","part","bezug","lieferung","pv","load"}]. Stops at the first gap."""
    out = []
    for r in prices:
        i = (r["ts"] - day_start) // 3600
        if r["ts"] + 3600 <= now:
            continue
        if not 0 <= i < 48 or load is None or load[i] is None or (out and r["ts"] != out[-1]["ts"] + 3600):
            break
        out.append({"ts": r["ts"], "part": min(1.0, (r["ts"] + 3600 - now) / 3600.0), "bezug": r["bezug"], "lieferung": r["lieferung"],
                    "pv": (pv[i] if pv and pv[i] is not None else 0.0), "load": load[i]})
    return out


def _cost(grid, h):
    return grid * (h["bezug"] if grid > 0 else h["lieferung"])


def plan_battery(hours, stored, usable, kw, wear, grid_charge=True):
    """stored/usable in kWh above the reserve. -> (list of {"charge","discharge","grid_charge"}, saving in ct)"""
    n = max(1, int(round(usable / STEP)))
    step = usable / n
    start = min(n, max(0, int(round(stored / step))))
    # what is left at the end is worth a cheap purchase, otherwise the plan would always empty the battery
    cheap = sorted(h["bezug"] for h in hours)[:max(1, len(hours) // 4)]
    rest_value = max(0.0, sum(cheap) / len(cheap) * LADEN_ETA)

    def options(h, s):
        net = (h["load"] - h["pv"]) * h["part"]
        most = kw * h["part"]
        yield 0, _cost(net, h)
        room = min(n - s, int(most * LADEN_ETA / step + 1e-9))
        for k in range(1, room + 1):
            need = k * step / LADEN_ETA
            if not grid_charge and need > max(0.0, -net) + 1e-9:
                break
            yield k, _cost(net + need, h)
        if net > 0:
            for k in range(1, min(s, math.ceil(min(net, most) / step - 1e-9)) + 1):
                out = min(k * step, net, most)
                yield -k, _cost(net - out, h) + wear * out

    best = [-rest_value * s * step for s in range(n + 1)]
    choice = []
    for h in reversed(hours):
        now_best, now_choice = [], []
        for s in range(n + 1):
            # equal cost: rather use the battery (as in normal operation), then leave it, charge last
            c, k = min(((cost + best[s + k], k) for k, cost in options(h, s)), key=lambda x: (round(x[0], 6), x[1]))
            now_best.append(c)
            now_choice.append(k)
        best = now_best
        choice.append(now_choice)
    choice.reverse()
    plan, s = [], start
    for h, ch in zip(hours, choice):
        k = ch[s]
        net = (h["load"] - h["pv"]) * h["part"]
        need = k * step / LADEN_ETA if k > 0 else 0.0
        plan.append({"charge": need, "discharge": min(-k * step, max(net, 0.0)) if k < 0 else 0.0,
                     "grid_charge": max(0.0, need - max(0.0, -net)), "net": net, "soc": s * step})
        s += k
    # normal operation: surplus into the battery, demand out of the battery
    normal, b = 0.0, start * step
    for h in hours:
        net, most = (h["load"] - h["pv"]) * h["part"], kw * h["part"]
        if net < 0:
            x = min(-net, most, (usable - b) / LADEN_ETA)
            normal, b = normal + _cost(net + x, h), b + x * LADEN_ETA
        else:
            x = min(net, most, b)
            normal, b = normal + _cost(net - x, h) + wear * x, b - x
    normal -= rest_value * b
    return plan, normal - best[start]


def _hm(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%H:%M")


def spans(stamps, now):
    """hour starts -> '22:00–02:00, 04:00–05:00' (tomorrow marked)"""
    out, stamps = [], sorted(stamps)
    today = datetime.date.fromtimestamp(now)
    i = 0
    while i < len(stamps):
        j = i
        while j + 1 < len(stamps) and stamps[j + 1] == stamps[j] + 3600:
            j += 1
        a = "jetzt" if stamps[i] <= now else _hm(stamps[i])
        if datetime.date.fromtimestamp(stamps[i]) > today:
            a = "morgen " + a
        out.append("%s–%s" % (a, _hm(stamps[j] + 3600)))
        i = j + 1
    return ", ".join(out)


def _eff(h, kw):
    """Average price of an extra load: own surplus only costs the lost feed-in"""
    own = min(kw, max(0.0, h["pv"] - h["load"]))
    return (own * h["lieferung"] + (kw - own) * h["bezug"]) / kw


def plan_car(hours, need, kw, ready_ts):
    """cheapest hours before ready_ts -> (hour starts, average ct)"""
    left, picked, cost = need, [], 0.0
    for h in sorted((h for h in hours if h["ts"] + 3600 <= ready_ts and h["part"] > 0.2), key=lambda h: (_eff(h, kw), h["ts"])):
        if left <= 0.05:
            break
        e = min(left, kw * h["part"])
        picked.append(h["ts"])
        cost += e * _eff(h, kw)
        left -= e
    done = need - max(0.0, left)
    return sorted(picked), (cost / done if done > 0 else None), max(0.0, left)


def _ct(x):
    return ("%.1f ct" % x).replace(".", ",").replace("-", "−")


def _kwh(x):
    return ("%.1f kWh" % x).replace(".", ",")


def compute(hours, soc, battery_kwh, cars, names, cfg, now):
    """-> (values, [{"titel","text","aktiv"}])"""
    v, tips = {}, []
    if len(hours) < 3:
        return v, tips
    end = "bis " + ("Mitternacht" if _hm(hours[-1]["ts"] + 3600) == "00:00" else _hm(hours[-1]["ts"] + 3600))
    low = float(cfg.get("battery_min_soc", 20))
    if soc is not None and battery_kwh and battery_kwh > 1 and low < 100:
        usable, stored = battery_kwh * (100 - low) / 100, battery_kwh * max(0.0, soc - low) / 100
        plan, gain = plan_battery(hours, stored, usable, float(cfg.get("battery_kw", 5)), float(cfg.get("battery_wear_ct", 3)),
                                  bool(cfg.get("battery_grid_charge", True)))
        load_h = [h["ts"] for h, p in zip(hours, plan) if p["grid_charge"] > 0.2]
        hold_h = [h["ts"] for h, p in zip(hours, plan) if p["net"] > 0.1 and p["soc"] > 0.5 and p["discharge"] < 0.05 and p["charge"] == 0]
        use_h = [(h["bezug"], h["ts"]) for h, p in zip(hours, plan) if p["discharge"] > 0.2]
        kwh = sum(p["grid_charge"] for p in plan)
        mode, worth = 0, gain >= MIN_VORTEIL_CT
        if worth:
            mode = 2 if hours[0]["ts"] in load_h else 1 if hours[0]["ts"] in hold_h else 0
        v["speicher_modus"], v["speicher_vorteil_ct"] = mode, round(gain if worth else 0)
        v["speicher_netzladen_kwh"] = round(kwh if worth else 0, 1)
        parts = []
        if worth and load_h:
            parts.append("Aus dem Netz laden: %s (%s)." % (spans(load_h, now), _kwh(kwh)))
        if worth and hold_h:
            parts.append("Halten: %s." % spans(hold_h, now))
        if worth and use_h and (load_h or hold_h):
            parts.append("Entladen zu den teuren Stunden: %s." % spans([t for _, t in use_h], now))
        if worth and parts:
            parts.append("Vorteil %s rund %s." % (end, _ct(gain) if gain < 100 else ("%.2f €" % (gain / 100)).replace(".", ",")))
        elif stored < 0.5 and not any(h["pv"] > h["load"] for h in hours):
            parts = ["Der Speicher ist leer und Netzladen lohnt sich %s nicht." % end]
        else:
            parts = ["Normalbetrieb ist %s am günstigsten." % end]
        v["speicher_text"] = " ".join(parts)
        tips.append({"titel": MODES[mode], "text": v["speicher_text"], "aktiv": mode > 0, "art": "speicher"})
    try:
        hh, mm = (int(x) for x in str(cfg.get("car_ready") or "07:00").split(":"))
    except ValueError:
        hh, mm = 7, 0
    ready = datetime.datetime.fromtimestamp(now).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if ready.timestamp() <= now + 3600:
        ready += datetime.timedelta(days=1)
    for i in (1, 2):
        need, name = cars.get("auto%d_bedarf_kwh" % i), names.get(i) or "Auto %d" % i
        if need is None:
            continue
        away = cars.get("auto%d_zuhause" % i) == 0
        if need < 0.5 or away:
            v["auto%d_laden_jetzt" % i] = 0
            v["auto%d_laden_zeit" % i] = "unterwegs" if away else "voll genug"
            tips.append({"titel": name + (": unterwegs" if away else ": kein Laden nötig"), "aktiv": False, "art": "auto",
                         "text": "Ladestand %d %%%s." % (cars.get("soc_auto%d_proz" % i, 0), ", Bedarf bis zum Ziel %s" % _kwh(need) if need >= 0.5 else "")})
            continue
        kw = float(cfg.get("car_kw", 11))
        picked, ct, left = plan_car(hours, need, kw, ready.timestamp())
        if not picked:
            continue
        on = picked[0] <= now
        v["auto%d_laden_jetzt" % i], v["auto%d_laden_zeit" % i], v["auto%d_laden_ct" % i] = int(on), spans(picked, now), round(ct, 1)
        text = "%s: %s laden, im Schnitt %s/kWh." % (spans(picked, now), _kwh(need - left), _ct(ct))
        if left > 0.5:
            text += " Es fehlen noch %s – die Zeit bis %s reicht dafür nicht." % (_kwh(left), _hm(ready.timestamp()))
        if hours[-1]["ts"] + 3600 < ready.timestamp():
            text += " Die Preise für morgen fehlen noch (kommen am frühen Nachmittag)."
        tips.append({"titel": name + (": jetzt laden" if on else ": später laden"), "text": text, "aktiv": on, "art": "auto"})
    k = GERAETE_STUNDEN
    wins = [(sum(_eff(h, 1.0) for h in hours[a:a + k]) / k, hours[a]["ts"]) for a in range(len(hours) - k + 1) if 6 <= datetime.datetime.fromtimestamp(hours[a]["ts"]).hour < 22]
    if wins:
        ct, ts = min(wins)
        v["geraete_zeit"], v["geraete_jetzt"] = spans([ts + 3600 * a for a in range(k)], now), int(ts <= now)
        tips.append({"titel": "Geräte: jetzt einschalten" if ts <= now else "Geräte: später einschalten", "aktiv": ts <= now, "art": "geraete",
                     "text": "Waschmaschine, Geschirrspüler und Warmwasser am günstigsten %s (%s/kWh)." % (v["geraete_zeit"], _ct(ct))})
    neg = [h["ts"] for h in hours if h["lieferung"] < 0 and h["pv"] > h["load"]]
    if neg:
        tips.append({"titel": "Einspeisen kostet Geld", "text": "%s ist der Lieferpreis negativ: Überschuss selbst verbrauchen oder speichern." % spans(neg, now).capitalize(),
                     "aktiv": neg[0] <= now, "art": "einspeisung"})
    return v, tips
