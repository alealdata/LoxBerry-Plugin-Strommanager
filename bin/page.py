"""Weather page for the Loxone app (one self-contained HTML file in the style of the Loxone app, no scripts, nothing from the internet)."""
import datetime
import re
from html import escape

import charts
import absenkung
import fahrplan
import peak
import speicher

WD = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")

SUN = '<circle cx="24" cy="24" r="8"/><path d="M24 6v5M24 37v5M6 24h5M37 24h5M11.3 11.3l3.5 3.5M33.2 33.2l3.5 3.5M36.7 11.3l-3.5 3.5M14.8 33.2l-3.5 3.5"/>'
SUN_SMALL = '<path class="s" d="M32 6v3M43 17h-3M39.8 9.2l-2.1 2.1M24.2 9.2l2.1 2.1M25.5 14.2a7 7 0 0 1 12.9 5"/>'
CLOUD = '<path d="M15 %d a8 8 0 0 1 .6-16 a11 11 0 0 1 20.6 3.2 a6.6 6.6 0 0 1-1.2 12.8z"/>'
DROPS = '<path class="r" d="M17 36l-2 5M25 36l-2 5M33 36l-2 5"/>'
FLAKES = '<path class="r" d="M16 36v6M13.4 37.5l5.2 3M18.6 37.5l-5.2 3M32 36v6M29.4 37.5l5.2 3M34.6 37.5l-5.2 3"/>'
ICON_PREIS = "M17 6.5A7 7 0 1 0 17 17.5M4 10.5h9M4 13.5h9"
ICON_WASCHEN = "M5 3h14v18H5zM5 7h14M8 5h2M12 18a4 4 0 1 0 0-8 4 4 0 0 0 0 8z"
PANES = (("haus", "Übersicht", charts.ICONS["haus"]), ("fahrplan", "Fahrplan", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3.5 2"), ("preise", "Preise", ICON_PREIS), ("geraete", "Geräte", charts.ICONS["wp"]), ("energie", "Energie", "M4 20V10M10 20V4M16 20v-7M21 20H3"))
SHAPES = {
    0: '<circle cx="24" cy="24" r="15"/><path d="M19.5 20a4.5 4.5 0 1 1 6.5 4c-1.5.9-2 1.7-2 3.5M24 32.5v.2"/>',
    1: '<g class="s">' + SUN + "</g>", 2: SUN_SMALL + CLOUD % 37, 3: CLOUD % 36, 4: SUN_SMALL + CLOUD % 32 + DROPS, 5: CLOUD % 31 + DROPS,
    6: CLOUD % 31 + FLAKES, 7: CLOUD % 31 + '<path class="r" d="M17 36l-2 5M32 36v6M29.4 37.5l5.2 3M34.6 37.5l-5.2 3"/>',
    8: CLOUD % 31 + '<path class="s" d="M26 33l-5 6h6l-4 6"/>', 9: CLOUD % 28 + '<path d="M11 34h26M14 40h20"/>',
}

CSS = """
:root{--bg:#000;--surface:#1c1c1e;--surface-2:#2c2c2e;--line:#3a3a3c;--ink:#fff;--muted:#a5a5aa;--pv:#5fc043;--pv-text:#5fc043;--forecast:#3a3a3c;--import:#eba53c;--battery:#5fc043;--rain:#a5a5aa;--export:#5fc043;--ch-ink:#a5a5aa;--ch-grid:#333336;--flow-bg:#1c1c1e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);-webkit-tap-highlight-color:transparent;font:400 16px/1.5 system-ui,"Segoe UI",Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:12px 12px 24px}
h1,h2,.fig,.xl{font-family:system-ui,"Segoe UI",Roboto,sans-serif;font-variant-numeric:tabular-nums}
h1{font-size:clamp(21px,5vw,28px);line-height:1.2;font-weight:600;margin:8px 4px 16px;text-wrap:balance}
h2{font-size:18px;line-height:1.25;font-weight:600;margin:0 0 12px}
.wrap{display:flex;flex-wrap:wrap;gap:12px}.card{background:var(--surface);border-radius:14px;padding:18px;margin-bottom:12px;min-width:0}
.now{flex:1 1 300px}.pv{flex:1 1 300px}.week{flex:1 1 100%}
.big{display:flex;align-items:center;gap:16px}.big svg{width:88px;height:88px;flex:none}
.xl{font-size:30px;line-height:1.1;font-weight:600;white-space:nowrap}.fig{font-size:20px;line-height:1.3;font-weight:600;white-space:nowrap}
.lab{color:var(--muted);font-size:14px;line-height:1.4}
.facts{margin-top:12px}.facts>div{display:flex;justify-content:space-between;align-items:baseline;gap:14px;padding:10px 0;border-top:1px solid var(--line)}.facts>div:last-child{padding-bottom:0}.facts .lab{font-size:15px;color:var(--ink)}.facts .fig{font-size:16px;color:var(--muted);text-align:right}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:6px 4px 14px}.head h1{margin:0}.lv{flex:none;font-size:13px;color:var(--muted);white-space:nowrap}.lv::before{content:"";display:inline-block;width:8px;height:8px;margin-right:7px;border-radius:50%;background:#808086}.lv.on::before{background:var(--export)}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(158px,1fr));gap:10px;margin-bottom:12px}
.tile{display:flex;align-items:center;gap:12px;min-height:76px;margin:0;padding:12px;border:0;border-radius:14px;background:var(--surface);color:var(--ink);font:inherit;text-align:left;cursor:pointer;min-width:0}.tile:active{background:var(--surface-2)}
.tile i{flex:none;display:grid;place-items:center;width:44px;height:44px;border-radius:50%;border:2px solid #808086}.tile svg{width:24px;height:24px;stroke-width:1.7}.tile.on i{border-color:var(--export)}.tile.use i{border-color:var(--import)}
.tile span{min-width:0}.tile b{display:block;font-size:15px;line-height:1.25;font-weight:600;overflow-wrap:anywhere;hyphens:auto}.tile small{display:block;font-size:14px;line-height:1.3;color:var(--muted)}.tile.on small{color:var(--export)}.tile.use small{color:var(--import)}
.nav{display:none}.js .nav{position:sticky;z-index:5;top:0;display:flex;gap:4px;margin:0 -12px 12px;padding:8px 12px;background:rgba(0,0,0,.92)}.js .pane{display:none}.js .pane.on{display:block}
.nav button{flex:1;display:flex;align-items:center;justify-content:center;gap:9px;min-width:0;margin:0;padding:9px 4px;border:0;border-radius:12px;background:none;color:var(--muted);font:inherit;font-size:14px;cursor:pointer}.nav svg{width:24px;height:24px;stroke:currentColor;stroke-width:1.7;flex:none}.nav button[aria-current=true]{color:var(--export);background:var(--surface)}
button:focus-visible{outline:2px solid var(--export);outline-offset:2px}
@media(min-width:900px){.js .pane.on{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;align-items:start}.pane>.card{margin:0}.pane>.full,.pane>.card:has(.ch),.pane>.card:has(.tl){grid-column:1/-1}.live{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:12px}.live>*{margin:0;align-content:start}.tips{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}.tips .tip{margin:0}}
@media(max-width:640px){.js main{padding-bottom:86px}.js .nav{position:fixed;top:auto;bottom:0;left:0;right:0;margin:0;padding:6px 6px calc(6px + env(safe-area-inset-bottom));background:var(--surface);border-top:1px solid var(--line)}.nav button{flex-direction:column;gap:2px;padding:5px 0;font-size:11px}.nav button[aria-current=true]{background:none}.card{padding:16px}.head{display:block}.head h1{font-size:19px}.lv{display:block;margin-top:4px}.tile{padding:12px 10px;gap:10px}}
svg{fill:none;stroke:var(--ink);stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}.s{stroke:var(--pv-text)}.r{stroke:var(--rain)}
.two{display:flex;flex-wrap:wrap;gap:12px 32px}.two .xl{color:var(--pv-text)}
.bar{height:14px;border-radius:7px;background:var(--forecast);overflow:hidden;margin:20px 0 8px}.bar i{display:block;height:100%;background:var(--pv);border-radius:7px}
ul{list-style:none;margin:0;padding:0}li{display:grid;grid-template-columns:64px 36px 1fr 46px minmax(70px,2fr) 46px;gap:8px;align-items:center;padding:8px 12px;border-radius:16px}
li:nth-child(odd){background:var(--surface-2)}li svg{width:36px;height:36px}li b{font-weight:700}.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.rng{position:relative;height:8px;border-radius:4px;background:var(--line)}.rng i{position:absolute;top:0;bottom:0;border-radius:4px;background:var(--battery)}
.warn{border:2px solid var(--import);color:var(--import);border-radius:16px;padding:12px 16px;margin:0 0 12px}
footer{color:var(--muted);font-size:13px;margin:16px 4px}
.flow{flex:1 1 100%}
.dev{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.chip{display:flex;align-items:center;gap:8px;background:var(--surface-2);border-radius:999px;padding:6px 14px;font-size:14px}
.cdot{width:9px;height:9px;border-radius:50%;flex:none}.con{background:var(--export)}.coff{background:var(--off,#808086)}
.chip b{font-variant-numeric:tabular-nums}
.pch{--ch-a:var(--import);--ch-b:var(--export)}.ech{--ch-a:var(--export);--ch-b:var(--import)}h3{font-size:16px;margin:20px 0 8px}
.tip{background:var(--surface-2);border-radius:12px;padding:12px 16px;margin-top:10px;border-left:4px solid var(--line)}.tip.on{border-color:var(--export)}.tip b{display:block;font-size:16px;font-weight:600}
.export{color:var(--export)}.import{color:var(--import)}
@media(max-width:520px){li{grid-template-columns:52px 34px 38px 1fr 38px;padding:8px}li .t{display:none}.xl{font-size:30px}}
.tip.bad{border-color:var(--import)}
.vl{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:14px}.vl b,.vl small{display:block}.vl b{font-weight:600}.vl small{font-size:14px;color:var(--muted)}
.vl button{flex:none;min-height:44px;padding:0 18px;border:0;border-radius:22px;background:var(--surface-2);color:var(--ink,#fff);font:inherit;font-weight:600;cursor:pointer}.vl button[aria-pressed=true]{background:var(--export);color:#000}.vl button:disabled{opacity:.6}
.sv{width:100%;border-collapse:collapse;margin-top:16px;font-size:15px}.sv th{font-weight:400;font-size:14px;color:var(--muted)}.sv th,.sv td{padding:8px 0 8px 12px;border-bottom:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.sv th:first-child,.sv td:first-child{padding-left:0;text-align:left;white-space:normal}.sv small{display:block;font-size:14px;color:var(--muted)}.sv .ok{color:var(--export)}.svn{font-size:14px;color:var(--muted);margin:8px 0 12px}.hot .tip{margin:0 0 10px}
""" + charts.CSS + charts.FLOW_CSS + fahrplan.CSS + speicher.CSS + absenkung.CSS


# parts at the bottom like in the Loxone app; energy flow and tiles every 10 s, the rest as soon as it was computed again. Without JavaScript everything stands one below the other.
SCRIPT = """
(function(){var D=document,H=D.documentElement,T=0,cur;H.className='js';
function show(k,top){if(!D.querySelector('[data-pane="'+k+'"]'))k='haus';cur=k;D.querySelectorAll('.pane').forEach(function(p){p.classList.toggle('on',p.dataset.pane===k)});
D.querySelectorAll('.nav button').forEach(function(b){b.setAttribute('aria-current',b.dataset.go===k)});if(top){history.replaceState(null,'','#'+k);scrollTo(0,0)}place()}
function place(){D.querySelectorAll('.ch').forEach(function(c){var s=c.querySelector('svg'),n=c.querySelector('path.now'),w=c.scrollWidth-c.clientWidth,m=n&&/^M([\\d.]+) [\\d.]+V/.exec(n.getAttribute('d')),k,a;
if(!s||w<=0||!c.clientWidth||c.dataset.p)return;c.dataset.p=1;k=s.viewBox.baseVal.width/c.scrollWidth;a=[].filter.call(s.querySelectorAll('text[text-anchor=end]'),function(t){return+t.getAttribute('x')<60});
a.forEach(function(t){t.classList.add('ax');s.appendChild(t)});c.addEventListener('scroll',function(){a.forEach(function(t){t.setAttribute('transform','translate('+c.scrollLeft*k+')')})});
c.scrollLeft=m?m[1]/k-c.clientWidth/4:c.dataset.at?c.dataset.at/k-c.clientWidth/3:c.classList.contains('end')?w:0})}
function url(x){return location.pathname+location.search+x}
function chip(on,t){var c=D.querySelector('.lv');c.className='lv'+(on?' on':'');c.textContent=t}
function part(h,i){var l=D.getElementById(i);if(h&&l&&l.innerHTML!==h&&!l.contains(D.activeElement))l.innerHTML=h}
function next(){clearTimeout(T);if(!D.hidden)T=setTimeout(poll,10000)}
function poll(){clearTimeout(T);if(D.hidden)return;
fetch(url('&live=1'),{cache:'no-store'}).then(function(r){return r.json()}).then(function(d){if(!d.ok)throw 0;
var ok=!d.fehler&&d.values.daten_ok;function done(){chip(ok,ok?'live, '+new Date(d.gesehen*1000).toLocaleTimeString('de-AT'):d.fehler||'keine aktuellen Messwerte');part(d.app,'live');part(d.speicher,'speicher')}
if(d.ts<=TS)return done();
return fetch(url(''),{cache:'no-store'}).then(function(r){return r.ok?r.text():''}).then(function(t){var n=new DOMParser().parseFromString(t,'text/html').querySelector('main');
if(n){D.querySelector('main').replaceWith(D.adoptNode(n));TS=d.ts;show(cur)}done()})}).catch(function(){chip(false,'keine Verbindung')}).then(next)}
D.addEventListener('click',function(e){var h=e.target.closest('.hit');if(h){var g=h.closest('.tl-g,.ch'),i=g.nextElementSibling,on=h.classList.contains('on');if(i&&i.className==='tl-i')i.remove();
g.querySelectorAll('.hit.on').forEach(function(x){x.classList.remove('on')});if(!on){var t=h.querySelector('title');h.classList.add('on');i=D.createElement('div');i.className='tl-i';i.setAttribute('role','status');
(t?t.textContent:h.title).split('\\n').forEach(function(z,n){i.appendChild(D.createElement(n?'span':'b')).textContent=z});g.after(i)}return}
var f=e.target.closest('[data-voll]');if(f){var an=f.getAttribute('aria-pressed')!=='true',tx=f.parentNode.querySelector('small');f.disabled=true;
fetch(url('&ingest=voll'+f.dataset.voll+'&value='+(an?1:0)),{cache:'no-store'}).then(function(r){if(!r.ok)throw 0;f.setAttribute('aria-pressed',an);tx.textContent=(an?'Eingeschaltet':'Ausgeschaltet')+'. Der Plan folgt in wenigen Sekunden.';clearTimeout(T);T=setTimeout(poll,4000)})
.catch(function(){tx.textContent='Nicht übernommen – bitte noch einmal versuchen.'}).then(function(){f.disabled=false;f.blur()});return}
var b=e.target.closest('[data-go]');if(b){show(b.dataset.go,true);b.blur()}});
D.addEventListener('visibilitychange',poll);addEventListener('hashchange',function(){show(location.hash.slice(1))});show(location.hash.slice(1));poll()})();
"""


def icon(code, label):
    return '<svg viewBox="0 0 48 48" role="img" aria-label="%s">%s</svg>' % (escape(label), SHAPES.get(code, SHAPES[0]))


def num(v, digits=0, unit=""):
    if v is None:
        return "–"
    s = ("%.*f" % (digits, v)).replace(".", ",").replace("-", "−")
    if s.strip("−0,") == "":
        s = s.replace("−", "")
    return s + ("\u00a0" + unit if unit else "")


def headline(v):
    eur, eur2 = v.get("kosten_erwartet_heute_eur"), v.get("kosten_erwartet_morgen_eur")
    if eur is not None:
        return "Strom heute rund %s" % num(eur, 2, "€") + (", morgen %s" % num(eur2, 2, "€") if eur2 is not None else "")
    h, m = v.get("pv_prognose_heute_kwh"), v.get("pv_prognose_morgen_kwh")
    s = "Strom im Haus" if v.get("wetter_text") is None else "%s, %s" % (v["wetter_text"], num(v.get("temperatur"), 0, "°C"))
    if h is not None and m is not None and max(h, m) > 0:
        if m >= h * 1.15:
            s += " – morgen mehr Sonnenstrom"
        elif m <= h * 0.85:
            s += " – morgen weniger Sonnenstrom"
        else:
            s += " – morgen ähnlich viel Sonnenstrom"
    return s


def energy_card(v, flow):
    g = v.get
    if not flow:
        return ""
    facts = [(a, num(g(k), 1 if u == "kWh" else 0, u)) for a, k, u in (("Verbrauch gesamt", "verbrauch_w", "W"), ("autark", "autark", "%"), ("heute erzeugt", "produktion_heute", "kWh")) if g(k) is not None]
    return ('<section class="card flow"><h2>Energiefluss</h2>%s<div class="facts">%s</div></section>'
            % (flow, "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % (a, escape(b)) for a, b in facts)))


def _tips(tips):
    return "".join('<div class="tip%s"><b>%s</b><span class="lab">%s</span></div>' % (" bad" if t.get("art") == "warnung" else " on" if t.get("aktiv") else "", escape(t["titel"]), escape(t["text"])) for t in tips)


def urgent(tips):
    """what costs money right now stands above everything else"""
    hot = [t for t in tips or [] if t.get("art") == "warnung" and not t.get("ruhig")]
    return '<div class="hot full">%s</div>' % _tips(hot) if hot else ""


def advice_card(tips):
    tips = [t for t in tips or [] if t.get("art") != "warnung" or t.get("ruhig")]
    if not tips:
        return ""
    return ('<section class="card flow full"><h2>Was jetzt tun?</h2><div class="tips">%s</div></section>'
            % _tips(tips))


def cost_card(v, pic="", saved=""):
    """was der Strom kostet"""
    g = v.get
    main = [(a, num(g(k), 2, "€"), c) for a, k, c in (("heute erwartet", "kosten_erwartet_heute_eur", "xl"), ("heute bisher", "kosten_heute_eur", "fig"), ("morgen erwartet", "kosten_erwartet_morgen_eur", "fig")) if g(k) is not None]
    if not main:
        return ""
    facts = [(a, num(g(k), 2, "€")) for a, k in (("dieser Monat " + ("seit " + g("kosten_monat_seit") if g("kosten_monat_seit") else "bisher"), "kosten_monat_eur"), ("heute gespart", "ersparnis_heute_eur"), ("Einspeiseerlös heute", "erloes_heute"), ("Einspeiseerlös Monat", "erloes_monat_eur")) if g(k)]
    return ('<section class="card flow full"><h2>Stromkosten</h2><div class="facts" style="margin-top:0">%s</div>%s%s%s<p class="lab">Netzbezug zum Preis jeder Stunde, ohne Grundgebühr.%s</p></section>'
            % ("".join('<div><div class="lab">%s</div><div class="%s">%s</div></div>' % (a, c, x) for a, x, c in main),
               '<div class="facts">%s</div>' % "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % f for f in facts) if facts else "", pic, saved,
               "" if g("kosten_erwartet_morgen_eur") is not None or g("kosten_erwartet_heute_eur") is None else " Für morgen fehlen noch die Preise."))


def charts_card(pics, keys):
    out = ""
    for key, cls, head in (("peak", "", "Peak Shaving: Ziel je Monat"), ("preis", "pch", "Strompreis: gestern bis morgen"), ("preis_tage", "pch", "Strompreis: letzte 30 Tage"), ("energie", "ech", "PV und Verbrauch: heute und morgen"), ("prognose", "pch", "Verbrauch: Prognose und Wirklichkeit"), ("haus", "pch", "Haus ohne Heizung: die nächsten Stunden"), ("absenkung", "", "Heizung absenken oder durchheizen?"), ("heizung", "pch", "Heizung: Strombedarf nach Außentemperatur"), ("rechnung", "pch", "Stromrechnung je Monat"), ("spitzen", "pch", "Bezugsspitzen der letzten Tage")):
        if key in keys and pics.get(key):
            out += '<section class="card flow %s"><h2>%s</h2>%s</section>' % (cls, head, pics[key])
    return out


def bill_card(b):
    """Stromrechnung: Monat und Abrechnungsjahr"""
    if not b:
        return ""
    m, y = b["monat"], b.get("jahr")
    main = [("%s (Prognose)" % m["name"], m["summe"], "xl")] + ([("Jahr %s bis %s" % (y["von"], y["bis"]), y["summe"], "fig")] if y else [])
    facts = [("bisher", b["bisher"]["summe"]), ("davon Grundgebühr und Netz", m["grund"] + m["netz"] + m["leistung"]), ("Einspeisung im Monat", m["erloes"])]
    if y:
        facts.append(("Einspeisung im Jahr", y["erloes"]))
    if b.get("folgejahr"):
        facts.append(("Folgejahr", b["folgejahr"]["summe"]))
    return ('<section class="card flow"><h2>Stromrechnung</h2><div class="two">%s</div><div class="facts">%s</div><p class="lab">Mit allen Gebühren und USt. %s&nbsp;%% des Jahres gemessen, der Rest ist hochgerechnet.</p></section>'
            % ("".join('<div><div class="lab">%s</div><div class="%s" style="color:var(--import)">%s</div></div>' % (a, c, num(x, 0, "€")) for a, x, c in main),
               "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % (a, num(x, 0, "€")) for a, x in facts), num(y["gemessen"] if y else 0)))


def zones_card(days):
    """vier Preiszonen je Tag"""
    if not days or not days.get("heute"):
        return ""
    color = {1: "#5fc043", 2: "#a3cf8f", 3: "#f0cd97", 4: "#eba53c"}
    out = []
    for name in ("heute", "morgen"):
        if days[name]:
            out.append('<p class="lab">%s</p>' % name.capitalize())
        for z in days[name]:
            if z["aktionen"] != ["vorbei"]:
                out.append('<div class="tip" style="border-color:%s"><b>%s%s · %s</b><span class="lab">%s: %s</span></div>'
                           % (color[z["stufe"]], z["zeit"], " (jetzt)" if z["jetzt"] else "", num(z["ct"], 1, "ct") + (" all-in" if z.get("teile") else ""), escape(z["text"]), escape(", ".join(z["aktionen"])) + ("<br>" + escape(z["teile"]) if z.get("teile") else "")))
    return '<section class="card flow"><h2>Preiszonen</h2>%s</section>' % "".join(out)


def plan_card(p, w, pic=""):
    """günstigste Zeiten für Netzstrom und die Viertelstundenspitze, die daraus entsteht"""
    if not p or not w or not (p["zeilen"] or not w["ueberschuss"]):
        return ""
    out = []
    if not pic and not w["ueberschuss"]:
        out.append('<p class="lab">Derzeit kein PV-Überschuss. %s</p>' % ("Erwartet: %s." % escape(p["sonne"]) if p["sonne"] else "Bis %s wird keiner erwartet." % escape(p["bis"])))
    if pic:
        out.append(pic)
    for r in p["zeilen"] if not pic else []:
        facts = [r["zeit"]] + (["bis " + num(r["kw"], 1, "kW")] if r.get("kw") else []) + ([num(r["ct"], 1, "ct")] if r.get("ct") is not None else [])
        out.append('<div class="tip%s"><b>%s</b><span class="lab">%s</span></div>' % (" on" if r["jetzt"] else "", escape(r["name"]), escape(" · ".join(facts))))
    if p["spitze"]:
        out.append('<p class="lab">Höchste Viertelstunde laut Plan: %s</p>' % num(p["spitze"], 1, "kW"))
    return '<section class="card flow"><h2>Energiefahrplan</h2>%s</section>' % "".join(out)


def compare_card(c, pic, v):
    """Plan und Wirklichkeit der letzten 24 Stunden"""
    if not c or not pic:
        return ""
    rows = "".join('<div class="tip%s"><b>%s</b><span class="lab">geplant %s · gemessen %s · %s%s</span></div>'
                   % (" bad" if r["mehr"] >= 0.2 else "", escape(r["name"]), num(r["soll"], 1, "kWh"), num(r["ist"], 1, "kWh"), num(r["treffer"], 0, "%") + " im Plan", " · " + num(r["mehr"], 2, "€") + " Mehrkosten" if r["mehr"] >= 0.05 else "") for r in c["zeilen"])
    return '<section class="card flow"><h2>Plan und Wirklichkeit</h2>%s%s</section>' % (pic, rows)


def weigh_card(w, v):
    """Bezug oder Lieferung: was 1 kWh Überschuss jetzt wert ist"""
    if not w or not w["ueberschuss"]:
        return ""
    more = w["vorteil"] >= 0
    rows = "".join('<div class="tip%s"><b>%s</b><span class="lab">%s · %s</span></div>' % (" on" if r["beste"] else "", num(r["ct"], 1, "ct"), escape(r["name"]), escape(r["text"])) for r in w["zeilen"])
    return ('<section class="card flow"><h2>Wohin mit PV-Überschuss?</h2><div class="two"><div><div class="lab">Bezug kostet</div><div class="xl" style="color:var(--import)">%s</div></div>'
            '<div><div class="lab">Lieferung bringt%s</div><div class="fig" style="color:var(--export)">%s</div></div><div><div class="lab">%s</div><div class="fig">%s</div></div></div>'
            '<p class="lab">1 kWh Überschuss bringt jetzt:</p>%s<p class="lab">Einspeisetarif: %s</p></section>'
            % (num(w["bezug"], 1, "ct"), " (geschätzt)" if v.get("lieferung_geschaetzt") else "", num(w["lieferung"], 1, "ct"), "Vorteil Eigenverbrauch" if more else "Vorteil Einspeisen",
               num(abs(w["vorteil"]), 1, "ct"), rows, escape(v.get("lieferung_tarif") or "–")))


def storage_card(v, names=None):
    """Lastmanager und Warmwasserspeicher"""
    g, out = v.get, ""

    def card(title, facts, share, note):
        return ('<section class="card flow"><h2>%s</h2><div class="facts" style="margin-top:0">%s</div>%s<p class="lab">%s</p></section>'
                % (title, "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % (a, b) for a, b in facts),
                   "" if share is None else '<div class="bar"><i style="width:%.0f%%"></i></div>' % max(0, min(100, share)), escape(note)))
    if g("leistung_15min_kw") is not None:
        limit, exp = g("leistung_grenze_kw"), g("leistung_15min_prognose_kw") or 0
        facts = [("Viertelstunde", num(g("leistung_15min_kw"), 1, "kW")), ("erwartet", num(exp, 1, "kW"))]
        if limit:
            facts += [("Grenze", num(limit, 1, "kW")), ("noch frei", num(max(0.0, limit - exp), 1, "kW"))]
        if g("spitze_monat_kw") is not None:
            facts.append(("Spitze im Monat", num(g("spitze_monat_kw"), 1, "kW")))
        note = {0: "Genug Leistung frei.", 1: "Bezugsgrenze fast erreicht.", 2: "Bezugsgrenze wird überschritten."}.get(g("last_stufe"), "Keine Bezugsgrenze eingestellt.")
        out += card("Lastmanager", facts, exp / limit * 100 if limit else None, note)
    if g("ps_grenze_kw") is not None:
        facts = [("spart im Monat", num(g("ps_ersparnis_monat_eur"), 2, "€"))] if g("ps_ersparnis_monat_eur") else []
        facts += [("Bezugsgrenze", num(g("ps_grenze_kw"), 1, "kW")), ("Reserve", num(g("ps_reserve_kwh"), 1, "kWh"))]
        if g("ps_modus") in (2, 3):
            facts.append(("Speicher liefert", num(g("ps_entladen_kw"), 1, "kW")))
        out += card("Peak Shaving: " + peak.MODES.get(g("ps_modus"), ""), facts, None, g("ps_text") or "")
    if g("ww_temp") is not None:
        facts = [("Temperatur", num(g("ww_temp"), 1, "°C")), ("nutzbar", num(g("ww_waerme_kwh"), 1, "kWh")), ("reicht noch", num(g("ww_reicht_h"), 0, "h"))]
        if g("ww_cop_7t") is not None:
            facts.append(("Arbeitszahl 7 Tage", num(g("ww_cop_7t"), 1, "").strip()))
        out += card(escape((names or {}).get("ww_name") or "Warmwasserspeicher"), facts, g("ww_fuellung_proz"), "Beste Heizzeit: %s" % g("ww_zeit") if g("ww_zeit") else "")
    if g("heiz_noetig"):
        facts = [("außen, tiefster Wert 24 h", num(g("aussen_min_24h"), 0, "°C")), ("Strombedarf 24 h", num(g("heiz_bedarf_24h_kwh"), 1, "kWh"))]
        facts += [(a, num(g(k), d, u)) for a, k, d, u in (("Strom gestern", "heiz_gestern_kwh", 1, "kWh"), ("je Grad kälter", "heiz_je_grad_kwh", 1, "kWh"), ("Vorlauf", "heiz_vorlauf_temp", 1, "°C"), ("Rücklauf", "heiz_ruecklauf_temp", 1, "°C"), ("Estrich", "estrich_temp", 1, "°C"), ("Estrich Füllstand", "estrich_proz", 0, "%"), ("im Estrich gespeichert", "estrich_kwh", 1, "kWh")) if g(k) is not None]
        out += card("Heizung", facts, None, {0: "Absenken möglich.", 2: "Jetzt vorheizen."}.get(g("heiz_modus"), "Vorheizen: %s" % g("heiz_zeit") if g("heiz_zeit") else "Normalbetrieb."))
    return out


def stats_card(v):
    g = v.get
    facts = [(a, num(g(k), d, u)) for a, k, d, u in (("Produktion heute", "produktion_heute", 1, "kWh"), ("Netzbezug heute", "bezug_heute_kwh", 1, "kWh"), ("Einspeisung heute", "lieferung_heute_kwh", 1, "kWh"),
             ("Autarkie heute", "autarkie_heute_proz", 0, "%"), ("Kosten heute", "kosten_heute_eur", 2, "€"), ("Erlös heute", "erloes_heute", 2, "€"), ("Produktion Monat", "produktion_monat", 0, "kWh"),
             ("Kosten Monat", "kosten_monat_eur", 2, "€"), ("Produktion Jahr", "produktion_jahr", 0, "kWh")) if g(k) is not None]
    if not facts:
        return ""
    return '<section class="card flow"><h2>Gesamtstatistik</h2><div class="facts" style="margin-top:0">%s</div></section>' % "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % f for f in facts)


def price_card(v):
    g = v.get
    if g("boerse_ct") is None:
        return ""
    main = []
    if g("gesamt_ct") is not None:
        main.append('<div><div class="lab">Gesamtpreis jetzt</div><div class="xl" style="color:var(--import)">%s</div></div>' % num(g("gesamt_ct"), 1, "ct"))
        if g("bezug_ct") is not None:
            main.append('<div><div class="lab">davon Energie</div><div class="fig">%s</div></div>' % num(g("bezug_ct"), 1, "ct"))
    elif g("bezug_ct") is not None:
        main.append('<div><div class="lab">Bezug jetzt</div><div class="xl" style="color:var(--import)">%s</div></div>' % num(g("bezug_ct"), 1, "ct"))
    if g("lieferung_ct") is not None:
        main.append('<div><div class="lab">Lieferung jetzt</div><div class="fig" style="color:var(--export)">%s</div></div>' % num(g("lieferung_ct"), 1, "ct"))
    main.append('<div><div class="lab">Börse jetzt</div><div class="fig">%s</div></div>' % num(g("boerse_ct"), 2, "ct"))
    facts = []
    if g("boerse_min_ct") is not None:
        facts.append(("Tagestief", num(g("boerse_min_ct"), 2, "ct") + (" · " + g("boerse_min_zeit") if g("boerse_min_zeit") else "")))
        facts.append(("Tageshoch", num(g("boerse_max_ct"), 2, "ct") + (" · " + g("boerse_max_zeit") if g("boerse_max_zeit") else "")))
        facts.append(("Tagesmittel", num(g("boerse_avg_ct"), 2, "ct")))
    if g("boerse_naechste_ct") is not None:
        facts.append(("Nächste Stunde", num(g("boerse_naechste_ct"), 2, "ct")))
    if g("tarif_fenster") and g("tarif_fenster") != "Standard":
        facts.append(("Tarif-Fenster", str(g("tarif_fenster"))))
    if g("netzkosten_ct") is not None:
        facts.append(("Netzkosten", num(g("netzkosten_ct"), 2, "ct")))
    if g("abgaben_ct") is not None:
        facts.append(("Abgaben", num(g("abgaben_ct"), 2, "ct")))
    if g("fixkosten_monat_eur") is not None:
        facts.append(("Fixkosten/Monat", num(g("fixkosten_monat_eur"), 2, "€")))
    tag = ""
    if g("boerse_guenstig") is not None:
        tag = ('<span class="chip"><i class="cdot con"></i>Strom jetzt günstig</span>' if g("boerse_guenstig")
               else '<span class="chip"><i class="cdot coff"></i>Strom jetzt teuer</span>')
    factsHtml = "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % (a, escape(b)) for a, b in facts)
    return ('<section class="card flow"><h2>Strompreis (Börse Österreich)</h2>'
            '<div class="two">%s</div>%s<div class="facts">%s</div>'
            '<p class="lab">Netto-Börsenpreis (EPEX Spot). Bezug und Lieferung mit deinen Auf-/Abschlägen.</p></section>'
            % ("".join(main), ('<div class="dev">%s</div>' % tag) if tag else "", factsHtml))


def consumption_card(v, labels=None):
    g = v.get
    if g("verbrauch_jetzt_kw") is None and g("verbrauch_prognose_heute_kwh") is None:
        return ""
    main = []
    if g("verbrauch_prognose_heute_kwh") is not None:
        main.append('<div><div class="lab">Verbrauch heute (Prognose)</div><div class="xl">%s</div></div>' % num(g("verbrauch_prognose_heute_kwh"), 1, "kWh"))
        if g("verbrauch_prognose_rest_kwh") is not None:
            main.append('<div><div class="lab">davon noch</div><div class="fig">%s</div></div>' % num(g("verbrauch_prognose_rest_kwh"), 1, "kWh"))
    if g("verbrauch_jetzt_kw") is not None:
        main.append('<div><div class="lab">Hauslast jetzt</div><div class="fig">%s</div></div>' % num(g("verbrauch_jetzt_kw"), 2, "kW"))
    facts = []
    if g("verbrauch_heute_kwh") is not None:
        facts.append(("heute bisher", num(g("verbrauch_heute_kwh"), 1, "kWh")))
    if g("verbrauch_prognose_morgen_kwh") is not None:
        facts.append(("morgen (Prognose)", num(g("verbrauch_prognose_morgen_kwh"), 1, "kWh")))
    if g("verbrauch_prognose_treffer") is not None:
        facts.append(("Prognose-Treffer", num(g("verbrauch_prognose_treffer"), 0, "%")))
    if g("verbrauch_gestern_kwh") is not None:
        gp = (" (Prognose %s)" % num(g("verbrauch_gestern_prognose_kwh"), 1, "kWh")) if g("verbrauch_gestern_prognose_kwh") is not None else ""
        facts.append(("gestern" + gp, num(g("verbrauch_gestern_kwh"), 1, "kWh")))
    if g("soc_auto1_proz") is not None:
        facts.append(((labels or {}).get("soc_auto1_proz") or "Auto 1 Ladestand", num(g("soc_auto1_proz"), 0, "%")))
    if g("soc_auto2_proz") is not None:
        facts.append(((labels or {}).get("soc_auto2_proz") or "Auto 2 Ladestand", num(g("soc_auto2_proz"), 0, "%")))
    if g("verbrauch_tage") is not None:
        facts.append(("gelernte Tage", num(g("verbrauch_tage"), 0)))
    tag = ""
    if g("anwesend") is not None:
        tag = ('<span class="chip"><i class="cdot con"></i>jemand zuhause</span>' if g("anwesend")
               else '<span class="chip"><i class="cdot coff"></i>niemand zuhause</span>')
    note = '<p class="lab">Lernphase – die Prognose wird mit jedem Tag genauer.</p>' if g("verbrauch_lernphase") else ""
    factsHtml = "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % (escape(a), escape(b)) for a, b in facts)
    return ('<section class="card flow"><h2>Verbrauch &amp; Prognose</h2><div class="two">%s</div>%s<div class="facts">%s</div>%s</section>'
            % ("".join(main), ('<div class="dev">%s</div>' % tag) if tag else "", factsHtml, note))


def departures(v, names):
    """[{"i", "name", "voll", "text"}] of the cars with a known battery level"""
    out = []
    for i in (1, 2):
        g = lambda k: v.get("auto%d_%s" % (i, k))  # noqa: E731, B023
        if g("abfahrt") is None:
            continue
        when, level, goal = "%s %s" % (g("abfahrt_tag") or "", g("abfahrt")), g("abfahrt_proz"), g("ziel_proz") or 100
        if g("voll"):
            text = "Wird bis %s voll geladen." % when if goal >= 100 else "Wird bis %s auf %d %% geladen. Mehr lässt das Ladelimit im Auto nicht zu." % (when, goal)
            if level is not None and level < goal - 1:
                text += " Laut Plan reicht es für %d %%." % level
        else:
            text = "Abfahrt %s, %s" % (when, "dann rund %d %%" % level if level is not None else "Ladestand jetzt %d %%" % round(v.get("soc_auto%d_proz" % i) or 0))
        out.append({"i": i, "name": (names or {}).get("car%d_name" % i) or "Auto %d" % i, "voll": int(bool(g("voll"))), "wann": when, "text": text})
    return out


def recommend_card(v, names=None):
    g = v.get
    if g("laden_empfehlung") is None:
        return ""
    lvl = g("laden_empfehlung")
    quelle = g("laden_quelle")
    if lvl and lvl >= 2:
        big, cls = "Jetzt laden – PV", "con"
    elif lvl and lvl >= 1:
        big, cls = "Jetzt laden – günstig", "con"
    else:
        big, cls = "Warten", "coff"
    main = ['<div><div class="lab">Ladeempfehlung</div><div class="xl" style="color:var(--%s)">%s</div></div>'
            % ("export" if cls == "con" else "import", big)]
    if quelle:
        main.append('<div><div class="lab">Quelle</div><div class="fig">%s</div></div>' % escape(str(quelle)))
    grund = ('<p class="lab">%s</p>' % escape(str(g("laden_grund")))) if g("laden_grund") else ""
    rows = "".join('<div class="vl"><span><b>%s</b><small>%s</small></span><button type="button" data-voll="%d" aria-pressed="%s">Morgen voll</button></div>'
                   % (escape(c["name"]), escape(c["text"]), c["i"], "true" if c["voll"] else "false") for c in departures(v, names))
    return ('<section class="card flow"><h2>Ladeempfehlung Auto</h2><div class="two">%s</div>%s%s'
            '</section>'
            % ("".join(main), grund, rows))


def _svg(d):
    return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="%s"/></svg>' % d


def tiles(v, names=None):
    """state of the devices like in the Loxone app: green = good or running, orange = consumption or expensive. A tap opens the matching part."""
    g, n, out, ic = v.get, names or {}, [], charts.ICONS

    def tile(go, icon, title, text, state=""):
        out.append('<button type="button" class="tile %s" data-go="%s"><i>%s</i><span><b>%s</b><small>%s</small></span></button>' % (state, go, _svg(icon), re.sub(r"(?<=\w)(speicher|geräte|pumpe|manager)", "\u00ad\\1", escape(title)), escape(text)))
    if g("gesamt_ct") is not None or g("bezug_ct") is not None:
        cheap = g("boerse_guenstig")
        tile("preise", ICON_PREIS, "Strompreis", num(g("gesamt_ct") if g("gesamt_ct") is not None else g("bezug_ct"), 1, "ct"), "" if cheap is None else "on" if cheap else "use")
    if g("batterie_soc") is not None:
        w = g("batterie_w") or 0
        tile("fahrplan", ic["akku"], n.get("speicher_name") or "Speicher", num(g("batterie_soc"), 0, "%") + (" · lädt" if w > 50 else " · liefert" if w < -50 else ""), "on" if abs(w) > 50 else "")
    if g("laden_empfehlung") is not None:
        kw = g("autos_kw") or 0
        tile("geraete", ic["auto"], "Autos laden", "lädt, " + num(kw, 1, "kW") if kw > 0.1 else {0: "Warten", 1: "Jetzt, günstig", 2: "Jetzt, PV"}.get(g("laden_empfehlung"), "Warten"), "use" if kw > 0.1 else "on" if g("laden_empfehlung") else "")
    if g("ww_temp") is not None:
        kw = g("ww_leistung_kw") or 0
        tile("geraete", ic["ww"], n.get("ww_name") or "Warmwasser", num(g("ww_temp"), 0, "°C") + (" · heizt" if kw > 0.1 else ""), "use" if kw > 0.1 else "")
    kw = (g("wp1_kw") or 0) + (g("wp2_kw") or 0)
    if g("wp1_kw") is not None or g("heiz_modus") is not None:
        tile("geraete", ic["wp"], n.get("wp1_name") or "Heizung", num(kw, 1, "kW") if kw > 0.1 else {0: "Absenken", 2: "Vorheizen"}.get(g("heiz_modus"), "Normalbetrieb"), "use" if kw > 0.1 else "on" if g("heiz_modus") == 2 else "")
    if g("waschen_kw") is not None:
        on = g("waschen_kw") > 0.1
        tile("fahrplan", ICON_WASCHEN, "Haushaltsgeräte", num(g("waschen_kw"), 1, "kW") if on else "aus", "use" if on else "")
    if g("leistung_15min_prognose_kw") is not None:
        limit = g("leistung_grenze_kw")
        tile("geraete", ic["netz"], "Lastmanager", num(g("leistung_15min_prognose_kw"), 1) + (" von " + num(limit, 0, "kW") if limit else "\u00a0kW"), "use" if g("last_stufe") else "")
    if g("pv_prognose_heute_kwh") is not None:
        tile("energie", ic["pv"], "Sonne heute", num(g("pv_prognose_heute_kwh"), 1, "kWh"), "on" if (g("pv_w") or 0) > 50 else "")
    return '<div class="tiles">%s</div>' % "".join(out) if out else ""


def live_part(v, flow, names=None):
    return energy_card(v, flow) + tiles(v, names)


def render(v, fetched, now, error="", labels=None, pics=None, tips=None, names=None, bill=None, weigh=None, zones=None, planned=None, compared=None, stores=""):
    g = v.get
    out = ['<!DOCTYPE html>\n<html lang="de" data-theme="dark">\n<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           '<meta name="robots" content="noindex"><noscript><meta http-equiv="refresh" content="300"></noscript><title>Strommanager</title><style>%s</style></head>\n<body><main>' % CSS,
           '<div class="head"><h1>%s</h1><span class="lv" role="status"></span></div>' % escape(headline(v)),
           '<nav class="nav" aria-label="Bereiche">%s</nav>' % "".join('<button type="button" data-go="%s">%s<span>%s</span></button>' % (k, _svg(d), t) for k, t, d in PANES)]
    if not g("daten_ok"):
        out.append('<p class="warn">Die Daten sind nicht aktuell%s</p>' % (": " + escape(error) if error else "."))
    pics = pics or {}

    def pane(key, *parts):
        out.append('<div class="pane" data-pane="%s">%s</div>' % (key, "".join(parts)))
    pane("haus", urgent(tips), '<div class="live full" id="live">%s</div>' % live_part(v, pics.get("fluss"), names), cost_card(v, pics.get("kosten") or "", pics.get("ersparnis") or ""), '<section class="card full"><h2>Speicher</h2><div id="speicher">%s</div></section>' % stores if stores else "", advice_card(tips))
    pane("fahrplan", plan_card(planned, weigh, pics.get("fahrplan") or ""), zones_card(zones), weigh_card(weigh, v), compare_card(compared, pics.get("vergleich"), v))
    pane("preise", price_card(v), bill_card(bill), charts_card(pics, ("preis", "preis_tage", "rechnung")))
    pane("geraete", recommend_card(v, names), storage_card(v, names), charts_card(pics, ("peak", "haus", "absenkung", "heizung", "spitzen")))
    out.append('<div class="pane" data-pane="energie">' + consumption_card(v, labels) + stats_card(v) + charts_card(pics, ("energie", "prognose")))
    if g("wetter_text") is not None:
        facts = [("Wind", num(g("wind"), 1, "m/s")), ("Niederschlag", num(g("niederschlag"), 1, "mm")), ("Einstrahlung", num(g("einstrahlung"), 0, "W/m²")),
                 ("Sonnenaufgang", g("sonnenaufgang") or "–"), ("Sonnenuntergang", g("sonnenuntergang") or "–")]
        out.append('<div class="wrap full"><section class="card now"><h2>Jetzt</h2><div class="big">%s<div><div class="xl">%s</div><div class="lab">%s</div></div></div><div class="facts">%s</div></section>'
                   % (icon(g("wetter_code", 0), g("wetter_text")), num(g("temperatur"), 0, "°C"), escape(g("wetter_text")),
                      "".join('<div><div class="lab">%s</div><div class="fig">%s</div></div>' % (a, escape(b)) for a, b in facts)))
        if g("pv_prognose_heute_kwh") is not None:
            out.append('<section class="card pv"><h2>Sonnenstrom</h2><div class="two"><div><div class="lab">Erwartet heute</div><div class="xl">%s</div></div>'
                   '<div><div class="lab">Erwartet morgen</div><div class="fig">%s</div></div></div>' % (num(g("pv_prognose_heute_kwh"), 1, "kWh"), num(g("pv_prognose_morgen_kwh"), 1, "kWh")))
        whole, rest_kwh = g("pv_prognose_heute_kwh"), g("pv_prognose_rest_kwh")
        if whole and g("produktion_heute") is not None:
            done = g("produktion_heute") / whole * 100
            rest = "Prognose erreicht" if not rest_kwh else "noch etwa %s erwartet" % num(rest_kwh, 1, "kWh")
            out.append('<div class="bar"><i style="width:%.0f%%"></i></div><div class="lab">%s erzeugt, %s</div>' % (min(100, done), num(g("produktion_heute"), 1, "kWh"), rest))
        if g("pv_prognose_heute_kwh") is not None:
            out.append("</section>")
    rows = [(n, g("tag%d_temp_min" % n), g("tag%d_temp_max" % n)) for n in range(9) if g("tag%d_code" % n) is not None]
    temps = [t for r in rows for t in r[1:] if t is not None]
    if temps:
        lo, span = min(temps), max(max(temps) - min(temps), 1)
        today = datetime.date.fromtimestamp(now)
        out.append('<section class="card week"><h2>Nächste Tage</h2><ul>')
        for n, a, b in rows:
            d = today + datetime.timedelta(days=n)
            name = ("Heute", "Morgen")[n] if n < 2 else "%s %d." % (WD[d.weekday()], d.day)
            text = g("tag%d_text" % n)
            bar = ""
            if a is not None and b is not None:
                bar = '<i style="left:%.1f%%;width:%.1f%%"></i>' % ((a - lo) / span * 96, max((b - a) / span * 96, 4))
            out.append('<li><b>%s</b>%s<span class="lab t">%s</span><span class="n lab">%s</span><span class="rng">%s</span><span class="n">%s</span></li>'
                       % (name, icon(g("tag%d_code" % n), text), escape(text), num(a, 0, "°"), bar, num(b, 0, "°")))
        out.append("</ul></section>")
    if g("wetter_text") is not None:
        out.append("</div>")
    stand = datetime.datetime.fromtimestamp(fetched).strftime("%d.%m. %H:%M") if fetched else "–"
    out.append('</div><footer>Messwerte vom %s</footer></main><script>var TS=%d;%s</script></body></html>\n' % (stand, now, SCRIPT))
    return "".join(out)
