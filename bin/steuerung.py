"""Empfehlungen als Stellwerte für die Loxone-Bausteine.

Überschuss -> Energiemanager:  em_offset_kw an "O", em_min_soc_proz an "MinSoc", em_max_speicher_kw an "MaxSpwr"
Netzbezug  -> Lastmanager:     lm_max_kw an "MaxP"
Ladeplan   -> Wallbox Manager: wb_eco_kw an "Peco" (größerer Wert aus Überschuss und Plan), wb_max_kw als Obergrenze an "Pmax"
Im Zweifel (keine aktuellen Daten) stehen hier immer die neutralen Werte des Normalbetriebs.
"""
import datetime

DEFAULTS = {"limit_expensive_kw": 0.0}
FLOATS = {"limit_expensive_kw": (0, 200)}

VALUES = [
    ("em_offset_kw", "Energiemanager O: erlaubter Netzbezug", "kW", True),
    ("em_min_soc_proz", "Energiemanager MinSoc", "%", True),
    ("em_max_speicher_kw", "Energiemanager MaxSpwr", "kW", True),
    ("em_grund", "Energiemanager Grund", "", False),
    ("lm_max_kw", "Lastmanager MaxP", "kW", True),
    ("lm_grund", "Lastmanager Grund", "", False),
    ("wb_eco_kw", "Wallbox Ladeleistung laut Plan", "kW", True),
    ("wb_max_kw", "Wallbox Obergrenze laut Plan", "kW", True),
    ("wb_gesperrt", "Wallbox Netzladen gesperrt (1/0)", "", True),
    ("wb_grund", "Wallbox Grund", "", False),
    ("lebenszeichen", "Lebenszeichen (ändert sich alle 5 min)", "", True),
    ("ueberschuss_rest_kwh", "PV-Überschuss Rest heute (Prognose)", "kWh", True),
    ("ueberschuss_morgen_kwh", "PV-Überschuss morgen (Prognose)", "kWh", True),
]


def surplus(base, pv, now):
    """-> (rest of today, tomorrow) in kWh"""
    dt = datetime.datetime.fromtimestamp(now)
    x = [max(0.0, (p or 0.0) - b) for p, b in zip(pv, base)]
    return x[dt.hour] * (1 - dt.minute / 60.0) + sum(x[dt.hour + 1:24]), sum(x[24:])


def compute(cfg, values, limit, plan, hours, pv_hours, now):
    """plan = {"auto_kw", "netz_kw", "cap", "modus", "ziel_soc", "speicher_kw"} from the advisor ({} when there is no advice)"""
    v = {"em_offset_kw": 0.0, "em_min_soc_proz": round(float(cfg.get("battery_min_soc", 20))), "em_max_speicher_kw": round(float(cfg.get("battery_kw", 5)), 1),
         "em_grund": "Normalbetrieb: nur PV-Überschuss verwenden"}
    fresh = bool(values.get("daten_ok"))
    if hours and pv_hours:
        a, b = surplus(hours["base"], pv_hours, now)
        v["ueberschuss_rest_kwh"], v["ueberschuss_morgen_kwh"] = round(a, 1), round(b, 1)
    if fresh and plan:
        mode, why = plan.get("modus", 0), []
        if mode == 3:
            v["em_max_speicher_kw"] = 0.1                    # 0 could be read as "no limit"
            why.append("zuerst einspeisen, Speicher später laden")
        elif mode and plan.get("ziel_soc") is not None:
            v["em_min_soc_proz"] = max(v["em_min_soc_proz"], min(100, int(round(plan["ziel_soc"]))))
            why.append("Speicher halten" if mode == 1 else "Speicher bis %d %% laden" % v["em_min_soc_proz"])
            if mode == 2 and plan.get("speicher_kw"):
                v["em_max_speicher_kw"] = round(min(v["em_max_speicher_kw"], plan["speicher_kw"]), 1)
        ps = plan.get("ps") or {}
        if ps.get("modus") == 2:                                 # cover the peak now, whatever the battery was kept for
            v["em_min_soc_proz"] = round(float(cfg.get("battery_min_soc", 20)))
            why = [x for x in why if not x.startswith("Speicher")] + ["Speicher deckt eine Leistungsspitze"]
        elif ps.get("reserve", 0) >= 0.3 and values.get("batterie_soc") is not None:
            keep = min(int(values["batterie_soc"]), int(values.get("ps_reserve_proz") or 0))       # hold only, never charge for it
            if keep > v["em_min_soc_proz"]:
                v["em_min_soc_proz"] = keep
                why.append("Reserve für Leistungsspitzen")
        water = float(cfg.get("ww_kw") or 0) if values.get("ww_heizen_jetzt") else 0.0
        if cfg.get("betriebsmodus") == "autarkie" and values.get("ww_temp", 0) >= float(cfg.get("ww_min") or 0):
            water = 0.0                                      # heat with sunshine only, unless the water gets too cold
        buy = (plan.get("netz_kw") or 0.0) + water
        if limit:
            buy = min(buy, max(0.0, values.get("leistung_frei_kw", limit) + (values.get("bezug_w") or 0) / 1000.0))
        if buy >= 0.1 and values.get("last_stufe", 0) < 2:
            v["em_offset_kw"] = round(buy, 1)
            why.append("%s für %s erlaubt" % ("Netzstrom" if cfg.get("betriebsmodus") == "autarkie" else "günstiger Netzstrom", " und ".join(["Autos"] * bool(plan.get("netz_kw")) + ["Warmwasser"] * bool(water))))
        if why:
            v["em_grund"] = ", ".join(why)
            v["em_grund"] = v["em_grund"][0].upper() + v["em_grund"][1:]
    if limit:
        top, why = limit, "maximale Bezugsleistung"
        cap = plan.get("cap") if plan else None
        if cap is not None and cap < top - 0.05:
            top, why = cap, "Peak Shaving: eingestellte Grenze" if (plan.get("ps") or {}).get("fest") else "Leistungspreis: höhere Spitze lohnt sich nicht"
        low = float(cfg.get("limit_expensive_kw") or 0)
        if fresh and low and low < top and values.get("boerse_guenstig") == 0 and not (plan or {}).get("netz_kw") and not values.get("ww_heizen_jetzt"):
            top, why = low, "teure Stunde"
        v["lm_max_kw"], v["lm_grund"] = round(max(1.0, top), 1), why
    return v


def wallbox(cfg, values, limit, plan, hours, blind, now):
    """Charging power by plan for the Wallbox Manager. Without a reliable plan nothing is locked: wb_max_kw is then the full power.
    blind = a car at home does not report its level. Sunshine is added in Loxone, which knows the surplus every second."""
    full = float(limit or 2 * float(cfg.get("car_kw") or 11))
    v = {"wb_eco_kw": 0.0, "wb_max_kw": round(full, 1), "wb_gesperrt": 0, "lebenszeichen": int(now // 60 % 60)}
    known = [i for i in (1, 2) if values.get("auto%d_laden_jetzt" % i) is not None]
    if not values.get("daten_ok") or not hours or not known:
        v["wb_grund"] = "Kein Ladeplan: Laden ist nicht begrenzt"
        return v
    kw = (plan.get("auto_kw") or {}).get(hours[0]["ts"], 0.0) if hours[0]["ts"] <= now else 0.0
    over = values.get("last_stufe", 0) >= 2
    v["wb_eco_kw"] = 0.0 if over else round(min(kw, full), 1)
    if blind:
        v["wb_grund"] = "Ein Auto meldet keinen Ladestand: Laden ist nicht begrenzt"
    elif over:
        v["wb_max_kw"], v["wb_gesperrt"], v["wb_grund"] = 0.0, 1, "Bezugsgrenze überschritten"
    elif kw > 0:
        v["wb_max_kw"], v["wb_grund"] = v["wb_eco_kw"], "Laden laut Plan"
    else:
        later = [values["auto%d_laden_zeit" % i] for i in known if values.get("auto%d_laden_zeit" % i) not in (None, "unterwegs", "voll genug", "bei PV-Überschuss")]
        v["wb_max_kw"], v["wb_gesperrt"] = 0.0, 1
        v["wb_grund"] = "Nur Sonnenstrom, Netzladen laut Plan: " + later[0] if later else "Nur Sonnenstrom, kein Netzladen nötig"
    return v
