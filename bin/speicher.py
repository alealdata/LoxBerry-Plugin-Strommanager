"""Übersicht aller Speicher: Batterie und E-Autos (Strom), Warmwasser und Estrich (Wärme) in kWh und %.

Batterie und Autos: Ladestand × Akkugröße. Warmwasser: Wärme zwischen Mindest- und Höchsttemperatur.
Estrich: Wärme über dem Normalzustand. Strom und Wärme werden getrennt summiert, weil 1 kWh Strom je nach
Arbeitszahl mehrere kWh Wärme ergibt. „Potential“ (Platz) ist, was jetzt noch hineinpasst, umgerechnet in Strom.
"""
import re
from html import escape

import charts
import warmwasser
from fahrplan import _de

VALUES = [
    ("batterie_kwh", "Batterie Inhalt", "kWh", True),
    ("speicher_strom_kwh", "Speicher Strom gesamt (Batterie und Autos)", "kWh", True),
    ("speicher_strom_proz", "Speicher Strom gesamt", "%", True),
    ("speicher_waerme_kwh", "Speicher Wärme gesamt (Warmwasser und Estrich)", "kWh", True),
    ("speicher_waerme_proz", "Speicher Wärme gesamt", "%", True),
    ("speicher_gesamt_kwh", "Speicher Strom und Wärme gesamt", "kWh", True),
    ("speicher_gesamt_proz", "Speicher Strom und Wärme gesamt", "%", True),
    ("speicher_platz_strom_kwh", "Speicher Potential Batterie und Autos", "kWh", True),
    ("speicher_platz_waerme_kwh", "Speicher Potential Warmwasser und Estrich in Strom", "kWh", True),
    ("speicher_platz_kwh", "Speicher Potential gesamt in Strom", "kWh", True),
]
CSS = (".sp-s{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:6px}.sp-s div{padding:10px 12px;border-radius:12px;background:#2c2c2e}.sp-s span{display:block;font-size:13px;line-height:1.3;color:#a5a5aa}.sp-s b{display:block;font-size:20px;line-height:1.4;font-weight:600;white-space:nowrap;font-variant-numeric:tabular-nums}"
       ".sp-r{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:2px 12px;align-items:center;padding:12px 0;border-top:1px solid #3a3a3c}.sp-r:last-child{padding-bottom:0}.sp-r>i{grid-row:1/4;display:grid;place-items:center;width:44px;height:44px;border-radius:50%;border:2px solid #5fc043}.sp-r.w>i{border-color:#eba53c}.sp-r.off>i{border-color:#808086}"
       ".sp-r svg{width:24px;height:24px;fill:none;stroke:#fff;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.sp-r b{overflow-wrap:anywhere;font-size:16px;line-height:1.3;font-weight:600}.sp-r b.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}.sp-r b.n em{display:inline-block;min-width:52px;font-style:normal;color:#5fc043}.sp-r.w b.n em{color:#eba53c}.sp-r.off b.n em{color:#a5a5aa}"
       ".sp-b{position:relative;grid-column:2/4;height:10px;margin:5px 0;border-radius:5px;background:#3a3a3c}.sp-b s{display:block;height:100%;border-radius:5px;background:#5fc043}.sp-r.w .sp-b s{background:#eba53c}.sp-r.off .sp-b s{background:#808086}.sp-b u{position:absolute;top:-3px;bottom:-3px;width:2px;margin-left:-1px;background:#fff}"
       ".sp-r small{grid-column:2/4;font-size:13px;line-height:1.4;color:#a5a5aa}@media(max-width:480px){.sp-s{gap:6px}.sp-s div{padding:8px}.sp-s span{font-size:12px}.sp-s b{font-size:17px}}")


def rows(cfg, v, size, names):
    """names = {"batterie","auto1","auto2","ww"}; size = kWh of the battery or None.
    -> [{"key","name","art" (strom/waerme),"kwh","voll","proz","platz" (kWh electricity), "rein" (the same as kWh in the storage),"marke" (%),"text","weg"}]"""
    out = []

    def add(key, name, kind, kwh, full, share, room, text, mark=None, away=False, heat=None):
        out.append({"key": key, "name": name, "art": kind, "kwh": round(kwh, 1), "voll": round(full, 1), "proz": round(min(100.0, max(0.0, share))), "platz": max(0.0, room), "rein": max(0.0, room if heat is None else heat), "marke": mark, "text": text, "weg": away})
    soc = v.get("batterie_soc")
    if soc is not None and size:
        keep = float(cfg["battery_min_soc"])
        room = (100 - soc) / 100 * size
        add("batterie", names["batterie"], "strom", soc / 100 * size, size, soc, room,
            "von %s kWh · nutzbar %s kWh über der Reserve von %d %% · Platz %s kWh" % (_de(size), _de(max(0.0, soc - keep) / 100 * size), keep, _de(room)), keep)
    for i in (1, 2):
        soc, full = v.get("soc_auto%d_proz" % i), v.get("auto%d_akku_kwh" % i)
        if soc is None or not full:
            continue
        away, need, goal = v.get("auto%d_zuhause" % i) == 0, v.get("auto%d_bedarf_kwh" % i) or 0.0, v.get("auto%d_ziel_proz" % i)
        add("auto%d" % i, names["auto%d" % i], "strom", soc / 100 * full, full, soc, 0.0 if away else need,
            "von %s kWh · %s" % (_de(full), "unterwegs" if away else "Ladeziel %d %% erreicht" % goal if goal and need < 0.05 else "%s kWh bis zum Ladeziel %d %%" % (_de(need), goal or 100)), goal, away)
    t = v.get("ww_temp")
    if cfg.get("ww_enabled") and t is not None and float(cfg["ww_max"]) > float(cfg["ww_min"]):
        lo, hi = float(cfg["ww_min"]), float(cfg["ww_max"])
        k = float(cfg["ww_liter"]) * warmwasser.WH_JE_LITER_K / 1000
        room = max(0.0, hi - t) * k
        power = max(0.0, hi - t) * warmwasser.per_degree(dict(cfg, ww_je_grad=v.get("ww_kwh_je_grad")))
        add("ww", names["ww"], "waerme", max(0.0, t - lo) * k, (hi - lo) * k, (t - lo) / (hi - lo) * 100, power,
            "von %s kWh Wärme · jetzt %s °C, genutzt von %d bis %d °C · Platz %s kWh Wärme = %s kWh Strom" % (_de((hi - lo) * k), _de(t), lo, hi, _de(room), _de(power)), heat=room)
    kwh, full = v.get("estrich_kwh"), v.get("estrich_max_kwh")
    if cfg.get("heiz_enabled") and kwh is not None and full:
        free = min(1.0, max(0.0, float(cfg.get("raum_max") or 24) - v["raum_temp"])) if v.get("raum_temp") is not None else 1.0
        room = max(0.0, full * free - kwh)
        power = room / max(0.5, float(cfg["heiz_cop"]))
        add("estrich", "Estrich", "waerme", kwh, full, kwh / full * 100, power,
            "von %s kWh Wärme über normal, %s · Platz %s kWh Wärme = %s kWh Strom%s" % (_de(full), "gemessen" if v.get("estrich_gemessen") else "berechnet", _de(room), _de(power),
                                                                  " · für genauere Werte die Estrichfläche eintragen" if not cfg.get("estrich_m2") else ""), heat=room)
    return out


def compute(items):
    """-> values for Loxone"""
    v = {"batterie_kwh": r["kwh"] for r in items if r["key"] == "batterie"}
    for kind in ("strom", "waerme"):
        part = [r for r in items if r["art"] == kind]
        if part:
            v["speicher_%s_kwh" % kind] = round(sum(r["kwh"] for r in part), 1)
            v["speicher_%s_proz" % kind] = round(min(100.0, 100 * sum(r["kwh"] for r in part) / sum(r["voll"] for r in part)))
            v["speicher_platz_%s_kwh" % kind] = round(sum(r["platz"] for r in part), 1)
    if v:                                                             # from the rounded parts: what is shown adds up
        both = ("strom", "waerme")
        v["speicher_gesamt_kwh"] = round(sum(v.get("speicher_%s_kwh" % k, 0.0) for k in both), 1)
        v["speicher_gesamt_proz"] = round(min(100.0, 100 * sum(r["kwh"] for r in items) / sum(r["voll"] for r in items)))
        v["speicher_platz_kwh"] = round(sum(v.get("speicher_platz_%s_kwh" % k, 0.0) for k in both), 1)
    return v


def html(items):
    """the inside of the card, the same for plugin and app page"""
    if not items:
        return ""
    v, top = compute(items), []

    def tile(name, kwh, text):
        top.append("<div><span>%s</span><b>%s kWh</b><span>%s</span></div>" % (name, _de(kwh), text))
    kinds = [(k, n) for k, n in (("strom", "Strom"), ("waerme", "Wärme")) if "speicher_%s_kwh" % k in v]
    for kind, name in kinds:
        tile("%s gespeichert" % name, v["speicher_%s_kwh" % kind], "%d %% voll" % v["speicher_%s_proz" % kind])
    if len(kinds) > 1:
        tile("Summe gespeichert", v["speicher_gesamt_kwh"], "%d %% voll" % v["speicher_gesamt_proz"])
    for kind, name in kinds:
        tile("Potential %s" % ("Strom\u00adspeicher" if kind == "strom" else "Wärme\u00adspeicher"), v["speicher_platz_%s_kwh" % kind], "Strom, ergibt %s kWh Wärme" % _de(sum(r["rein"] for r in items if r["art"] == kind)) if kind == "waerme"
             else "Autos bis zum Ladeziel" if any(r["key"].startswith("auto") for r in items) else "passt noch hinein")
    if len(kinds) > 1:
        tile("Potential gesamt", v["speicher_platz_kwh"], "Strom passt noch hinein")
    out = ['<div class="sp-s">%s</div>' % "".join(top)]
    icon = {"batterie": "akku", "auto1": "auto", "auto2": "auto", "ww": "ww", "estrich": "wp"}
    for r in items:
        out.append('<div class="sp-r%s%s"><i><svg viewBox="0 0 24 24" aria-hidden="true"><path d="%s"/></svg></i><b>%s</b><b class="n">%s kWh <em>%d %%</em></b><span class="sp-b"><s style="width:%d%%"></s>%s</span><small>%s</small></div>'
                   % (" w" if r["art"] == "waerme" else "", " off" if r["weg"] else "", charts.ICONS[icon[r["key"]]], re.sub(r"(?<=\w)(speicher)", "\u00ad\\1", escape(r["name"])), _de(r["kwh"]), r["proz"], r["proz"],
                      '<u style="left:%d%%"></u>' % r["marke"] if r["marke"] else "", re.sub(r"(?<=\d) (?=kWh|%|°C)", "\u00a0", escape(r["text"]))))
    return "".join(out)
