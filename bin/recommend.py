"""Ladeempfehlung für Strommanager.

Aus den bereits berechneten Werten (Gesamtpreis/Börse, PV-Überschuss, Auto-SOC)
ein einfaches Signal fürs Lastmanagement ableiten:

  laden_empfehlung  0 = warten, 1 = günstiger Netzstrom, 2 = PV-Überschuss
  laden_jetzt       1/0 (empfehlung > 0)
  laden_quelle      "PV" / "Netz"
  laden_grund       kurzer Text

Die Schwellen sind einstellbar. Reine Logik, kein I/O.
"""
import vehicles

# key, label, unit, is a number?
RECOMMEND_VALUES = [
    ("laden_empfehlung", "Ladeempfehlung (0 warten/1 günstig/2 PV)", "", True),
    ("laden_jetzt", "Jetzt laden (1/0)", "", True),
    ("laden_quelle", "Ladeempfehlung Quelle", "", False),
    ("laden_grund", "Ladeempfehlung Grund", "", False),
]

DEFAULTS = {
    "recommend_enabled": False,
    "recommend_price_mode": "plan",    # "plan" = günstigste Stunden laut Ladeplan, "fix" = immer bis recommend_price_ct
    "recommend_price_ct": 20.0,        # Netzstrom bis hier gilt als günstig (ct/kWh, Gesamtpreis)
    "recommend_pv_surplus_w": 1400.0,  # ab so viel Überschuss (Einspeisung + laufendes Autoladen) mit PV laden
    "recommend_soc_target": 80.0,      # unter diesem SOC braucht ein Auto Ladung
}
EINSPEISEN_AB_CT = 2.0
FLOATS = ("recommend_price_ct", "recommend_pv_surplus_w", "recommend_soc_target")


def surplus_w(values):
    """Power left for the cars: what is fed in plus what they already take. Otherwise the signal would drop as soon as a car starts."""
    out, grid = values.get("einspeisung_w"), values.get("bezug_w")
    if out is None and grid is None:
        return None
    return (out or 0) - (grid or 0) + (values.get("autos_kw") or 0) * 1000


def compute(values, cfg):
    if not cfg.get("recommend_enabled"):
        return {}
    g = values.get
    price = g("gesamt_ct")
    if price is None:
        price = g("bezug_ct")
    if price is None:
        price = g("boerse_ct")
    spare_w = surplus_w(values)
    socs = [g(k) for k in ("soc_auto1_proz", "soc_auto2_proz") if g(k) is not None]
    home = [(g(k), g("auto%d_ziel_proz" % i) or cfg.get("recommend_soc_target", 80.0), vehicles.min_soc(cfg, i)) for i, k in ((1, "soc_auto1_proz"), (2, "soc_auto2_proz")) if g(k) is not None and g("auto%d_zuhause" % i) != 0]
    need = (not socs) or any(s < ziel for s, ziel, _ in home)        # kein SOC bekannt -> Bedarf annehmen
    pv_ok = spare_w is not None and spare_w >= cfg.get("recommend_pv_surplus_w", 1400.0)
    cheap = price is not None and price <= cfg.get("recommend_price_ct", 20.0)
    plan = [g("auto%d_laden_jetzt" % i) for i in (1, 2) if g("auto%d_laden_jetzt" % i) is not None]
    if plan and cfg.get("recommend_price_mode") != "fix":                                                  # der Ladeplan kennt die Preise der nächsten Stunden
        cheap = any(plan)
    voll = [i for i in cfg.get("_voll", {}) if g("auto%d_laden_jetzt" % i) and g("auto%d_zuhause" % i) != 0]      # "Morgen voll" follows its plan, whatever the fixed price says
    cheap = cheap or bool(voll)
    autark = cfg.get("betriebsmodus") == "autarkie"
    if autark:                                                # Netzstrom nur bis zum Mindestladestand, zu den Stunden des Ladeplans
        low = any(s < least for s, _, least in home)
        cheap = low and (any(plan) if plan else True)

    # feeding in now and charging in a cheap hour can bring more than the own surplus
    later = [g("auto%d_laden_ct" % i) for i in (1, 2) if g("auto%d_laden_ct" % i) is not None and g("auto%d_zuhause" % i) != 0]
    sell = (pv_ok and not autark and cfg.get("recommend_price_mode") != "fix" and plan and not any(plan) and later and g("lieferung_ct") is not None
            and g("lieferung_ct") > max(later) + EINSPEISEN_AB_CT)

    if not need:
        level, quelle, grund = 0, "", "Autos auf Zielladung" if home else "kein Auto zuhause"
    elif sell:
        level, quelle, grund = 0, "", ("warten – Einspeisen bringt mehr (%.1f ct)" % g("lieferung_ct")).replace(".", ",")
    elif pv_ok:
        level, quelle, grund = 2, "PV", "PV-Überschuss"
    elif cheap and g("last_stufe") == 2:
        level, quelle, grund = 0, "", "warten – Bezugsgrenze erreicht"
    elif cheap and autark:
        level, quelle, grund = 1, "Netz", "voll bis zur Abfahrt gewünscht" if voll else "unter dem Mindestladestand"
    elif autark:
        level, quelle, grund = 0, "", "warten auf Sonnenstrom"
    elif cheap:
        level, quelle = 1, "Netz"
        grund = ("günstiger Strom (%.1f ct)" % price).replace(".", ",") if price is not None else "günstiger Strom"
    else:
        level, quelle, grund = 0, "", "warten – günstigere Stunden kommen noch" if plan and cfg.get("recommend_price_mode") != "fix" else "warten – kein PV-Überschuss, Strom teuer"

    out = {"laden_empfehlung": level, "laden_jetzt": 1 if level > 0 else 0, "laden_grund": grund}
    if quelle:
        out["laden_quelle"] = quelle
    return out
