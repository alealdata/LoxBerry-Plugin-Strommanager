/* Strommanager – web frontend (vanilla JS, no framework) */
"use strict";
(function () {
  var root = document.getElementById("sw-root");
  var toastEl = document.getElementById("sw-toast");
  var STATE = null, dirty = null, STRUCT = null, SECT = "", DEVS = null, LIVE = null, liveTimer = 0;
  var PANE = "haus";       // gewählter Bereich der Übersicht

  function toast(msg, bad) {
    toastEl.textContent = msg;
    toastEl.className = "show" + (bad ? " bad" : "");
    setTimeout(function () { toastEl.className = ""; }, bad ? 5000 : 2500);
  }
  function el(html) { var t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function fnum(v, d) { if (v == null || v === "") return "–"; var n = Number(v); if (isNaN(n)) return esc(v); return n.toLocaleString("de-AT", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }); }

  function api(action, body) {
    return fetch("ajax.php", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.assign({ action: action }, body || {})) })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (!d || !d.ok) throw new Error(d && d.error ? d.error : "Fehler"); return d; });
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-voll]");
    if (!b) return;
    var on = b.getAttribute("aria-pressed") !== "true";
    b.disabled = true; b.textContent = "Rechnet …";
    api("voll", { car: +b.getAttribute("data-voll"), ein: on ? 1 : 0 }).then(function () { toast(on ? "Wird bis zur nächsten Abfahrt voll geladen" : "Es gilt wieder die normale Einstellung"); return load(); })
      .catch(function (x) { toast(x.message, true); b.disabled = false; b.textContent = "Morgen voll"; });
  });
  function load() { return api("state").then(function (d) { STATE = d; dirty = null; render(); watch(); }).catch(function (e) { root.textContent = "Fehler: " + e.message; }); }

  // While the overview is visible: energy flow every 10 s, everything else as soon as it was computed again
  function watch() {
    clearTimeout(liveTimer);
    if (!LIVE || document.hidden) return;
    liveTimer = setTimeout(tick, 10000);
  }
  function tick() {
    clearTimeout(liveTimer);
    if (!LIVE || document.hidden) return;
    api("live").then(function (d) {
      if (d.ts > STATE.ts && !window.getSelection().toString()) return api("state").then(function (s) {
        var open = [].map.call(root.querySelectorAll("details"), function (x) { return x.open; }), y = window.scrollY;
        STATE = s; render();
        var now = root.querySelectorAll("details");
        if (now.length === open.length) open.forEach(function (o, i) { now[i].open = o; });
        window.scrollTo(0, y);
        LIVE(d);
      });
      LIVE(d);
    }).catch(function () { LIVE(null); }).then(watch);
  }
  document.addEventListener("visibilitychange", tick);
  document.addEventListener("click", function (e) {            // tap an hour or a day in a chart: its values below the chart, the same in bin/page.py
    var h = e.target.closest(".hit"), g = h && h.closest(".tl-g,.ch"), i = g && g.nextElementSibling, on = h && h.classList.contains("on");
    if (!g) return;
    if (i && i.className === "tl-i") i.remove();
    g.querySelectorAll(".hit.on").forEach(function (x) { x.classList.remove("on"); });
    if (on) return;
    var t = h.querySelector("title");
    h.classList.add("on");
    i = document.createElement("div"); i.className = "tl-i"; i.setAttribute("role", "status");
    (t ? t.textContent : h.title).split("\n").forEach(function (z, n) { i.appendChild(document.createElement(n ? "span" : "b")).textContent = z; });
    g.after(i);
  });

  function ago(ts, now) {
    if (!ts) return "noch nie";
    var s = Math.max(0, now - ts);
    if (s < 90) return "gerade eben";
    if (s < 5400) return "vor " + Math.round(s / 60) + " min";
    if (s < 172800) return "vor " + Math.round(s / 3600) + " h";
    return "vor " + Math.round(s / 86400) + " Tagen";
  }

  function val(k) { return STATE.values[k]; }
  function has(k) { return STATE.values[k] != null; }

  // -------------------------------------------------------------- Übersicht
  function overview() {
    var wrap = document.createDocumentFragment();
    var now = STATE.now, cfg = STATE.config, cs = STATE.consumption || {};
    var box, cls, msg;
    function status() {
      if (!cs.gesehen) {
        cls = "warn"; msg = "<b>Noch keine Messwerte.</b> Im Reiter <b>Einstellungen</b> unter „Geräte und Quellen“ festlegen, woher Netz, PV und Speicher kommen.";
      } else if (!val("daten_ok")) {
        cls = "warn"; msg = "<b>Messwerte sind nicht vollständig.</b> Netzleistung und Hausverbrauch müssen mindestens alle 20 Minuten kommen. Zuletzt gesehen " + ago(cs.gesehen, now) + ".";
      } else {
        var sky = has("wetter_text") ? esc(val("wetter_text")) + ", " + fnum(val("temperatur")) + " °C" : "", eur = has("kosten_erwartet_heute_eur");
        cls = val("kosten_warnung") ? "warn" : "";
        msg = "<b>" + (eur ? "Strom heute rund " + fnum(val("kosten_erwartet_heute_eur"), 2) + " €" + (has("kosten_erwartet_morgen_eur") ? ", morgen " + fnum(val("kosten_erwartet_morgen_eur"), 2) + " €" : "") : sky || "Messwerte aktuell") + "</b><br>" + (eur && sky ? sky + " · " : "") + "Letzter Messwert " + ago(cs.gesehen, now)
          + (has("pv_prognose_heute_kwh") ? " · PV-Prognose heute " + fnum(val("pv_prognose_heute_kwh"), 1) + " kWh, morgen " + fnum(val("pv_prognose_morgen_kwh"), 1) + " kWh" : "") + ".";
      }
    }
    status();
    box = el('<div class="sw-state ' + cls + '">' + msg + "</div>");
    wrap.appendChild(box);

    // Bereiche wie auf der App-Seite
    var panes = {}, nav = el('<div class="sw-nav" role="group" aria-label="Bereiche"></div>');
    [["haus", "Übersicht", "haus"], ["fahrplan", "Fahrplan", "uhr"], ["preise", "Preise", "preis"], ["geraete", "Geräte", "Wärmepumpen"], ["energie", "Energie", "saeulen"]].forEach(function (p) {
      nav.appendChild(el('<button type="button" data-go="' + p[0] + '">' + svg(p[2]) + "<span>" + p[1] + "</span></button>"));
      panes[p[0]] = el('<div class="sw-pane"></div>');
    });
    function add(k, node) { panes[k].appendChild(node); }
    // wide charts on a narrow screen: start at "now" or with the newest days, the same in bin/page.py
    function place() {
      root.querySelectorAll(".ch").forEach(function(c){var s=c.querySelector("svg"),n=c.querySelector("path.now"),w=c.scrollWidth-c.clientWidth,m=n&&/^M([\d.]+) [\d.]+V/.exec(n.getAttribute("d")),k,a;
        if(!s||w<=0||!c.clientWidth||c.dataset.p)return;c.dataset.p=1;k=s.viewBox.baseVal.width/c.scrollWidth;a=[].filter.call(s.querySelectorAll("text[text-anchor=end]"),function(t){return+t.getAttribute("x")<60});
        a.forEach(function(t){t.classList.add("ax");s.appendChild(t)});c.addEventListener("scroll",function(){a.forEach(function(t){t.setAttribute("transform","translate("+c.scrollLeft*k+")")})});
        c.scrollLeft=m?m[1]/k-c.clientWidth/4:c.dataset.at?c.dataset.at/k-c.clientWidth/3:c.classList.contains("end")?w:0});
    }
    function show(k) {
      PANE = k;
      setTimeout(place, 0);
      Object.keys(panes).forEach(function (x) { panes[x].hidden = x !== k; });
      nav.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-current", b.getAttribute("data-go") === k); });
    }
    function goto(e) {
      var b = e.target.closest("[data-go]"); if (!b) return;
      show(b.getAttribute("data-go"));
      if (nav.getBoundingClientRect().top < 0 || !nav.contains(b)) nav.scrollIntoView();
    }
    nav.addEventListener("click", goto); panes.haus.addEventListener("click", goto);

    if (STATE.udp.error) wrap.appendChild(el('<div class="sw-state warn">UDP: ' + esc(STATE.udp.error) + "</div>"));
    if (STATE.mqtt_error) wrap.appendChild(el('<div class="sw-state warn">MQTT: ' + esc(STATE.mqtt_error) + "</div>"));
    Object.keys(cs.quellenfehler || {}).forEach(function (k) {
      var q = (STATE.quellen || []).filter(function (x) { return x.key === k; })[0] || { geraet: "Quelle", label: k };
      wrap.appendChild(el('<div class="sw-state warn">' + esc(q.geraet + ", " + q.label + ": " + cs.quellenfehler[k]) + "</div>"));
    });
    if (STATE.temp_error) wrap.appendChild(el('<div class="sw-state warn">' + esc(STATE.temp_error) + "</div>"));
    if (STATE.prices_error) wrap.appendChild(el('<div class="sw-state warn">Börsenpreise: ' + esc(STATE.prices_error) + "</div>"));

    var NM = STATE.namen || {}, B = (STATE.consumption || {}).rechnung, autark = cfg.betriebsmodus === "autarkie";
    var adv = STATE.advice || [], ch = STATE.charts || {}, T = STATE.tarife || {};
    var hot = adv.filter(function (t) { return t.art === "warnung" && !t.ruhig; });          // costs money right now: above everything else
    adv = adv.filter(function (t) { return t.art !== "warnung" || t.ruhig; });
    function tip(t) { return '<div class="sw-tip' + (t.art === "warnung" ? " bad" : t.aktiv ? " on" : "") + '"><b>' + esc(t.titel) + "</b>" + esc(t.text) + "</div>"; }
    if (adv.length) {
      add("haus", el('<div class="sw-card"><div class="sw-rulehead sw-gap"><h3>Was jetzt tun?</h3><span class="sw-chip on">' + (autark ? "Max. Autarkie" : "Kostenoptimiert") + '</span></div><div class="sw-tips">' + adv.map(tip).join("") + '</div><p class="sw-muted">Berechnet aus Strompreis, PV- und Verbrauchsprognose sowie den Speicherständen von Batterie, Warmwasser und Autos. Das Plugin schaltet nichts selbst; Loxone kann die Werte an Energiemanager und Lastmanager übernehmen.</p></div>'));
    } else if (!hot.length && cfg.advisor_enabled && has("boerse_ct")) {
      add("haus", el('<div class="sw-state warn"><b>Noch keine Empfehlungen.</b> Dafür braucht das Plugin mindestens 3 Tage Verbrauchshistorie; sie entsteht aus dem gemeldeten Hausverbrauch.</div>'));
    }

    function fig(label, key, digits, unit, cls) { return has(key) ? '<div class="sw-fig ' + (cls || "") + '"><span class="sw-muted">' + esc(label) + "</span><b>" + fnum(val(key), digits) + " " + esc(unit) + "</b></div>" : ""; }
    function card(title, inner) { return el('<div class="sw-card"><h3>' + title + "</h3>" + inner + "</div>"); }
    function figs() { return '<div class="sw-figs">' + Array.prototype.join.call(arguments, "") + "</div>"; }

    if (has("kosten_heute_eur") || has("kosten_erwartet_heute_eur")) {
      var costs = card("Stromkosten", figs(fig("Heute erwartet", "kosten_erwartet_heute_eur", 2, "€", "sw-imp"), fig("Heute bisher", "kosten_heute_eur", 2, "€"), fig("Morgen erwartet", "kosten_erwartet_morgen_eur", 2, "€", "sw-imp"),
          fig("Dieser Monat " + (has("kosten_monat_seit") ? "seit " + val("kosten_monat_seit") : "bisher"), "kosten_monat_eur", 2, "€"), fig("Heute gespart", "ersparnis_heute_eur", 2, "€", "sw-exp"), val("erloes_heute") ? fig("Einspeiseerlös heute", "erloes_heute", 2, "€", "sw-exp") : "", val("erloes_monat_eur") ? fig("Einspeiseerlös Monat", "erloes_monat_eur", 2, "€", "sw-exp") : "")
        + (ch.kosten ? '<div class="sw-pch sw-gap" style="margin-top:14px">' + ch.kosten + "</div>" : "") + (ch.ersparnis || "")
        + '<p class="sw-muted">Netzbezug zum Preis jeder Stunde, ohne Grundgebühr.' + (has("kosten_erwartet_heute_eur") && !has("kosten_erwartet_morgen_eur") ? " Für morgen fehlen noch die Preise." : "") + "</p>");
      panes.haus.insertBefore(costs, panes.haus.firstChild);
    }

    var A = cs.abwaegung, F = STATE.einspeisung || {}, est = val("lieferung_geschaetzt");
    var Z = cs.zonen, zcard;
    if (Z && Z.heute.length) {
      var zday = function (name, zs) {
        if (!zs.length) return "<h4>" + name + '</h4><p class="sw-muted">Die Preise kommen am frühen Nachmittag.</p>';
        return "<h4>" + name + (zs[0].flach ? " – kaum Preisunterschied" : "") + '</h4><div class="sw-zbar" aria-hidden="true">' + zs.map(function (z) { return '<span class="z' + z.stufe + (z.jetzt ? " now" : "") + '" style="flex:' + z.stunden + '">' + fnum(z.ct) + "</span>"; }).join("") + '</div><div class="sw-zones">' + zs.map(function (z) {
          return '<div class="z' + z.stufe + (z.jetzt ? " now" : "") + (z.bis <= now ? " past" : "") + '"><div><b>' + esc(z.zeit) + "</b>" + (z.jetzt ? '<em class="sw-chip on">jetzt</em>' : "") + "</div><div><b>" + fnum(z.ct, 1) + " ct</b> " + (z.teile ? "all-in, " : "") + esc(z.text) + (z.teile ? '<div class="sw-muted">' + esc(z.teile) + "</div>" : "") + "</div><ul>" + z.aktionen.map(function (a) { return "<li>" + esc(a) + "</li>"; }).join("") + "</ul>"
            + (z.ueberschuss >= 0.5 ? '<div class="sw-muted">' + fnum(z.ueberschuss, 1) + " kWh PV-Überschuss, Lieferung " + fnum(z.lieferung, 1) + " ct</div>" : "") + "</div>";
        }).join("") + "</div>";
      };
      zcard = card("Preiszonen", zday("Heute", Z.heute) + zday("Morgen", Z.morgen) + '<p class="sw-muted">' + (Z.heute[0].teile ? "All-in-Preis (Energie, Netz, Abgaben, USt)" : "Preis ohne Netzgebühren und Abgaben") + " im Schnitt je Zone, " + (cfg.zonen_modus === "fix" ? "mit deinen festen Uhrzeiten" : "nach dem Preisverlauf des Tages eingeteilt") + '. Die Stufen vergleichen nur innerhalb eines Tages. <a href="index.php?tab=settings">Ändern</a></p>');
    }
    if (A) {
      var top = Math.max.apply(null, A.zeilen.map(function (r) { return r.ct; }).concat([1]));
      var P = cs.planung, ab0 = cfg.einspeisetarif === "rmw" && Number(cfg.lieferung_faktor) >= 1 && Number(cfg.lieferung_aufschlag_ct) >= 0;
      var pricefigs = figs(fig("Bezug kostet", has("gesamt_ct") ? "gesamt_ct" : "bezug_ct", 1, "ct", "sw-imp"), fig("Lieferung bringt" + (est ? " (geschätzt)" : ""), "lieferung_ct", 1, "ct", "sw-exp"),
          '<div class="sw-fig"><span class="sw-muted">' + (A.vorteil >= 0 ? "Vorteil Eigenverbrauch" : "Vorteil Einspeisen") + "</span><b>" + fnum(Math.abs(A.vorteil), 1) + " ct</b></div>");
      if (P) {
        var peak = "";
        if (P.preis) peak = "Damit bleibt die höchste Viertelstunde bei rund " + fnum(P.spitze, 1) + " kW. Gerechnet mit " + fnum(P.preis, 2) + " € je kW und Monat (netto)" + (P.ab ? "; dieser Leistungspreis gilt laut Tariftabelle erst ab " + datum(P.ab) + " und steht noch nicht auf deiner Rechnung." : ".") + (!P.ab && P.monat ? " Höchste Viertelstunde diesen Monat: " + fnum(P.monat, 1) + " kW." : "");
        else if (P.spitze) peak = "Erwartete höchste Viertelstunde: rund " + fnum(P.spitze, 1) + " kW, ohne Leistungspreis geplant.";
        add("fahrplan", card("Energiefahrplan", (P.zeilen.length ? "" : '<p class="sw-muted">Bis ' + esc(P.bis) + " ist nichts einzuplanen.</p>")
          + (ch.fahrplan ? '<div class="sw-pch">' + ch.fahrplan + "</div>" : "")
          + '<details class="sw-more"><summary>Leistung und Füllstände</summary>' + (A.ueberschuss ? "" : pricefigs) + (ch.fahrplan_detail ? '<div class="sw-pch sw-gap">' + ch.fahrplan_detail + "</div>" : "")
          + (P.zeilen.length ? '<div class="sw-tablewrap"><table><tbody>' + P.zeilen.map(function (r) {
            return "<tr" + (r.jetzt ? ' class="sw-now"' : "") + "><td><b>" + esc(r.name) + '</b><small class="sw-muted sw-block">' + esc(r.zeit) + '</small></td><td class="n">' + (r.kw ? "bis " + fnum(r.kw, 1) + " kW" : "") + (r.kwh ? '<small class="sw-muted sw-block">' + fnum(r.kwh, 1) + " kWh</small>" : "") + '</td><td class="n">' + (r.ct == null ? "" : fnum(r.ct, 1) + " ct") + "</td></tr>";
          }).join("") + "</tbody></table></div>" : "")
          + '<p class="sw-muted">' + peak + ' <a href="index.php?tab=settings">Ändern</a></p></details>'));
      }
      if (zcard) { add("fahrplan", zcard); zcard = null; }
      var VG = cs.vergleich;
      if (VG && ch.vergleich) add("fahrplan", card("Plan und Wirklichkeit", figs(fig("Plan eingehalten", "plan_treffer_proz", 0, "%"), fig("Außerhalb des Plans", "plan_ausserhalb_kwh", 1, "kWh"), fig("Mehrkosten dadurch", "plan_mehrkosten_eur", 2, "€", val("plan_mehrkosten_eur") >= 0.2 ? "sw-imp" : ""))
        + '<div class="sw-pch sw-gap">' + ch.vergleich + '</div><div class="sw-tablewrap"><table><thead><tr><th>Gerät</th><th class="n">geplant</th><th class="n">gemessen</th><th class="n">im Plan</th></tr></thead><tbody>' + VG.zeilen.map(function (r) {
          var z = r.art === "heiz" ? "" : '<small class="sw-muted sw-block">geplant: ' + esc(r.soll_zeit || "–") + '</small><small class="sw-muted sw-block">gelaufen: ' + esc(r.ist_zeit || "–") + "</small>";
          return "<tr><td><b>" + esc(r.name) + "</b>" + z + '</td><td class="n">' + fnum(r.soll, 1) + ' kWh</td><td class="n">' + fnum(r.ist, 1) + ' kWh</td><td class="n">' + fnum(r.treffer) + " %" + (r.mehr >= 0.05 ? '<small class="sw-err sw-block">+' + fnum(r.mehr, 2) + " €</small>" : "") + "</td></tr>";
        }).join("") + '</tbody></table></div><p class="sw-muted">Letzte ' + VG.seit + " Stunden. Es zählt der Plan zu Beginn jeder Stunde. Sonnenstrom außerhalb des Plans kostet nichts extra.</p>"));
      if (A.ueberschuss) add("fahrplan", card("Wohin mit PV-Überschuss?", pricefigs
        + '<h4>Das bringt 1 kWh Überschuss jetzt</h4><div class="sw-rank">' + A.zeilen.map(function (r) {
          return '<div class="' + (r.beste ? "on" : "") + '"><span><b>' + esc(r.name) + "</b>" + (r.beste ? ' <em class="sw-chip on">empfohlen</em>' : "") + "<small>" + esc(r.text) + '</small></span><b class="v">' + fnum(r.ct, 1) + ' ct</b><i><s style="width:' + Math.max(0, Math.min(100, r.ct / top * 100)) + '%"></s></i></div>';
        }).join("") + "</div>"
        + '<p class="sw-muted">Einspeisetarif: ' + esc(val("lieferung_tarif") || "–") + "." + (est ? " Der Preis dieses Monats steht erst nach Monatsende fest und ist aus den Börsenpreisen geschätzt." : "") + (ab0 ? " Achtung: ohne Abschlag deines Abnehmers gerechnet." : "") + (autark ? " Im Modus „Max. Autarkie“ geht Eigenverbrauch immer vor." : "") + ' <a href="index.php?tab=settings">Ändern</a></p>'));
    }

    if (zcard) add("fahrplan", zcard);
    if (has("pv_w") || has("verbrauch_w") || has("batterie_soc")) {
      var flow = function () { return (ch.fluss || "") + '<div class="sw-figs sw-center">' + fig("Verbrauch gesamt", "verbrauch_w", 0, "W") + fig("Autark", "autark", 0, "%", "sw-exp") + fig(NM.speicher_name || "Speicher", "batterie_soc", 0, "%") + fig("Warmwasser", "ww_temp", 1, "°C") + "</div>"; };
      var fc = card('Energiefluss<small class="sw-muted sw-livechip">live</small>', '<div class="sw-flow">' + flow() + "</div>"), chip = fc.querySelector(".sw-livechip");
      var tiles = el('<div class="tiles">' + (STATE.kacheln || "") + "</div>");
      panes.haus.insertBefore(tiles, panes.haus.firstChild); panes.haus.insertBefore(fc, tiles);
      var stores = STATE.speicher ? card("Speicher", '<div class="sw-stores">' + STATE.speicher + "</div>") : null;
      if (stores) panes.haus.insertBefore(stores, tiles.nextSibling);
      if (costs) panes.haus.insertBefore(costs, tiles.nextSibling);
      LIVE = function (d) {
        var ok = d && !d.fehler && d.values.daten_ok;
        chip.className = "sw-muted sw-livechip" + (ok ? " on" : "");
        chip.textContent = ok ? "live, " + new Date(d.gesehen * 1000).toLocaleTimeString("de-AT") : d ? d.fehler || "keine aktuellen Messwerte" : "keine Verbindung zum LoxBerry";
        if (!d) return;
        Object.assign(STATE.values, d.values);
        cs.gesehen = d.gesehen || cs.gesehen; now = d.now; ch.fluss = d.fluss || ch.fluss;
        fc.querySelector(".sw-flow").innerHTML = flow();
        if (d.speicher && stores) stores.querySelector(".sw-stores").innerHTML = d.speicher;
        if (d.kacheln && !tiles.contains(document.activeElement)) tiles.innerHTML = d.kacheln;
        status(); box.className = "sw-state " + cls; box.innerHTML = msg;
      };
    }

    if (has("laden_empfehlung")) {
      var le = val("laden_empfehlung"), fixp = cfg.recommend_price_mode === "fix";
      add("geraete", card("Autos laden", '<div class="sw-signal' + (le ? " on" : "") + '"><b>' + ["Warten", "Laden mit günstigem Netzstrom", "Laden mit Sonnenstrom"][le] + "</b><span>" + esc(val("laden_grund")) + "</span></div>"
        + (STATE.abfahrten || []).map(function (a) { return '<div class="sw-voll"><span><b>' + esc(a.name) + '</b><small>' + esc(a.text) + '</small></span><button type="button" class="sw-btn" data-voll="' + a.i + '" aria-pressed="' + !!a.voll + '">Morgen voll</button></div>'; }).join("")
        + '<p class="sw-muted">Sonnenstrom ab ' + fnum(cfg.recommend_pv_surplus_w / 1000, 1) + " kW Überschuss, Netzstrom " + (autark ? "nur bis " + fnum(cfg.autarkie_min_soc) + " % Ladestand" : fixp ? "bis " + fnum(cfg.recommend_price_ct, 1) + " ct" : "zur günstigsten Zeit") + '. <a href="index.php?tab=settings">Ändern</a></p>'));
    }

    if (has("leistung_grenze_kw") || has("leistung_15min_kw")) {
      var stufe = val("last_stufe"), g15 = val("leistung_15min_prognose_kw") || 0, gr = val("leistung_grenze_kw");
      var ln = [];
      if (stufe != null) ln.push(["Genug Leistung frei.", "Bezugsgrenze fast erreicht.", "Bezugsgrenze wird überschritten – Leistung reduzieren."][stufe]);
      if (has("spitze_monat_kw")) ln.push("Höchste Viertelstunde im Monat: " + fnum(val("spitze_monat_kw"), 1) + " kW am " + val("spitze_monat_zeit") + ".");
      if (has("leistungskosten_monat_eur")) ln.push("Leistungspreis " + fnum(val("leistungspreis_eur_kw"), 2) + " €/kW netto ergibt diesen Monat " + fnum(val("leistungskosten_monat_eur"), 2) + " € (inkl. USt).");
      else ln.push("Dein Netztarif hat derzeit keinen Leistungspreis" + (B && B.netz_neu ? "; ab " + datum(B.netz_neu.ab) + " zählt die höchste Viertelstunde im Monat." : "; die Grenze schützt nur den Anschluss."));
      add("geraete", card("Lastmanager", figs(fig("Viertelstunde bis jetzt", "leistung_15min_kw", 1, "kW", stufe === 2 ? "sw-imp" : ""), fig("Erwartet am Ende", "leistung_15min_prognose_kw", 1, "kW"),
          fig("Grenze", "leistung_grenze_kw", 1, "kW"), (gr && has("leistung_15min_prognose_kw") ? '<div class="sw-fig sw-exp"><span class="sw-muted">Noch frei</span><b>' + fnum(Math.max(0, gr - g15), 1) + " kW</b></div>" : ""), fig("Erwartete Spitze heute", "spitze_prognose_heute_kw", 1, "kW"), fig("Erwartete Spitze morgen", "spitze_prognose_morgen_kw", 1, "kW"))
        + (gr ? '<div class="sw-bar"><i style="width:' + Math.max(0, Math.min(100, g15 / gr * 100)) + '%"></i></div>' : "")
        + (ch.spitzen ? '<h4>Bezugsspitzen der letzten Tage</h4><div class="sw-pch">' + ch.spitzen + '</div><p class="sw-muted">Tage ohne eigene Viertelstundenmessung zeigen die höchste Stunde.</p>' : "")
        + '<p class="sw-muted">' + ln.map(esc).join("<br>") + "</p>"));
    }

    if (val("ps_text")) {
      add("geraete", card("Peak Shaving", '<div class="sw-signal' + (val("ps_modus") > 1 ? " on" : "") + '"><b>' + ["Kein Einsatz", "Reserve für Spitzen halten", "Leistungsspitze abdecken", "Teure Stunde abdecken"][val("ps_modus") || 0] + "</b><span>" + esc(val("ps_text")) + "</span></div>"
        + (has("ps_grenze_kw") ? figs(val("ps_ersparnis_monat_eur") ? fig("Spart im Monat", "ps_ersparnis_monat_eur", 2, "€", "sw-exp") : "", fig("Bezugsgrenze", "ps_grenze_kw", 1, "kW"), fig("Speicher soll liefern", "ps_entladen_kw", 1, "kW"), fig("Reserve", "ps_reserve_kwh", 1, "kWh"), fig("Bedarf laut Plan", "ps_bedarf_kwh", 1, "kWh")) : "")
        + (ch.peak ? "<h4>Ziel je Monat</h4>" + ch.peak : "")
        + (has("ps_gehalten_proz") ? '<p class="sw-muted">Grenze in den letzten 30 Tagen an ' + fnum(val("ps_gehalten_proz")) + " % der Tage eingehalten.</p>" : "")
        + '<p class="sw-muted"><a href="index.php?tab=settings">Grenze ändern</a></p>'));
    }

    if (has("ww_temp")) {
      var wn = ["Nutzbar zwischen " + fnum(cfg.ww_min) + " und " + fnum(cfg.ww_max) + " °C. Beste Heizzeit: " + (val("ww_zeit") || "–") + "."];
      if (has("ww_verbrauch_kwh") || !has("ww_prognose_24h_kwh")) wn.push(has("ww_verbrauch_kwh") ? "Üblicher Wärmebedarf " + fnum(val("ww_verbrauch_kwh"), 1) + " kWh am Tag, aus dem Temperaturverlauf gelernt." : "Der tägliche Wärmebedarf wird in den ersten drei Tagen gelernt.");
      if (has("ww_prognose_24h_kwh") || has("ww_kwh_je_grad")) wn.push(((has("ww_prognose_24h_kwh") ? " Erwarteter Strom nach Tageszeit, Tagesart und Anwesenheit: " + fnum(val("ww_prognose_24h_kwh"), 1) + " kWh in 24 Stunden, morgen " + fnum(val("ww_prognose_morgen_kwh"), 1) + " kWh." : "") + (has("ww_kwh_je_grad") ? " 1 °C mehr braucht " + fnum(val("ww_kwh_je_grad"), 2) + " kWh Strom." : "")).trim());
      add("geraete", card(esc(NM.ww_name || "Warmwasserspeicher"), figs(fig("Temperatur", "ww_temp", 1, "°C"), fig("Nutzbare Wärme", "ww_waerme_kwh", 1, "kWh"), fig("Arbeitszahl 7 Tage", "ww_cop_7t", 1, ""), fig("Reicht noch", "ww_reicht_h", 0, "h"), fig("Wärme 7 Tage", "ww_waerme_7t_kwh", 0, "kWh"), fig("Nimmt noch auf (Strom)", "ww_aufnahme_kwh", 1, "kWh", "sw-exp")) + (val("ww_cop_text") && val("ww_cop_quelle") === 1 ? '<p class="sw-muted">Arbeitszahl: ' + esc(val("ww_cop_text")) + "</p>" : "")
        + '<div class="sw-bar"><i style="width:' + Math.max(0, Math.min(100, val("ww_fuellung_proz") || 0)) + '%"></i></div><p class="sw-muted">' + wn.map(esc).join("<br>") + "</p>"));
    }

    if (val("heiz_noetig")) {
      var hn = [["Absenken möglich: Das Haus ist vorgeheizt.", "Normalbetrieb.", "Jetzt vorheizen."][val("heiz_modus")] + (val("heiz_zeit") ? " Günstigste Zeit zum Vorheizen: " + val("heiz_zeit") + "." : "")];
      var HK = cs.heizkurve || {}, wo = val("heiz_woche_abw_proz");
      if (has("heiz_je_grad_kwh")) {
        hn.push("Gelernt aus " + fnum(val("heiz_tage")) + " Tagen" + (HK.loxone ? " der Zähleraufzeichnung in Loxone" : "") + ": Unter " + fnum(val("heiz_grenze_gelernt"), 1) + " °C braucht die Heizung je Grad und Tag " + fnum(val("heiz_je_grad_kwh"), 1) + " kWh Strom, im Mittel auf " + fnum(val("heiz_abw_kwh"), 1) + " kWh genau.");
        if (wo != null && Math.abs(wo) >= 10) hn.push("Die letzten 7 Tage lagen " + fnum(Math.abs(wo)) + " % " + (wo > 0 ? "über" : "unter") + " der Kennlinie; die Prognose ist daran angepasst.");
      } else hn.push("Strombedarf vorerst aus dem Verbrauchstrend geschätzt; nach sieben Tagen mit Messwerten der Wärmepumpe wird er genauer." + (HK.fehler ? " (" + HK.fehler + ")" : ""));
      if (HK.estrich) hn.push(val("estrich_gemessen") ? "Estrich-Füllstand aus Vorlauf und Rücklauf gemessen: 0 % ist die normale Temperatur bei diesem Wetter, darüber ist Wärme gespeichert."
        : HK.estrich.stunden < HK.estrich.von ? "Estrich-Füllstand vorerst berechnet. Das Plugin lernt noch, wie warm der Estrich normal ist (" + fnum(HK.estrich.stunden) + " von " + fnum(HK.estrich.von) + " Heizstunden)."
          : "Estrich-Füllstand gerade berechnet: Vorlauf und Rücklauf liefern keinen brauchbaren Wert, zum Beispiel während der Warmwasserbereitung.");
      var HM = (HK.haus || {}).modell;
      if (HM) hn.push("Auskühlen gelernt aus " + fnum(HM.n) + " Abschnitten von je 12 Stunden" + (HK.haus.von ? " (Aufzeichnung „" + HK.haus.von + "“)" : "") + ": Trägheit " + fnum(HM.tau) + " Stunden, Vorhersage für 12 Stunden auf ±" + fnum(HM.fehler, 1) + " °C genau. Die Außentemperatur kommt aus der Wettervorhersage, die Sonne aus der PV-Prognose.");
      else if (HK.haus) hn.push("Wie schnell das Haus auskühlt, lernt das Plugin noch. Es braucht dafür etwa drei Wochen mit Raumtemperatur, Außentemperatur und Heizungsstrom.");
      if (val("heiz_vorheizen_kwh")) hn.push("Zum Vorheizen des Estrichs sind " + fnum(val("heiz_vorheizen_kwh"), 1) + " kWh Strom eingeplant.");
      add("geraete", card("Heizung", figs(fig("Außen jetzt", "temperatur", 1, "°C"), fig("Tiefster Wert 24 h", "aussen_min_24h", 1, "°C"), fig("Mittel 24 h", "aussen_mittel_24h", 1, "°C"), fig("Strombedarf 24 h", "heiz_bedarf_24h_kwh", 1, "kWh"), fig("Strombedarf morgen", "heiz_bedarf_morgen_kwh", 1, "kWh"),
          fig("Strom gestern", "heiz_gestern_kwh", 1, "kWh"), fig("Strom seit 1. Juli", "heiz_saison_kwh", 0, "kWh"), fig("Räume", "raum_temp", 1, "°C"), fig("In 24 h ohne Heizung", "haus_temp_24h", 1, "°C"), fig("Arbeitszahl 7 Tage", "heiz_cop_7t", 1, ""), fig("Vorlauf", "heiz_vorlauf_temp", 1, "°C"), fig("Rücklauf", "heiz_ruecklauf_temp", 1, "°C"), fig("Estrich", "estrich_temp", 1, "°C"), fig("Estrich Füllstand", "estrich_proz", 0, "%"), fig("Im Estrich gespeichert", "estrich_kwh", 1, "kWh"))
        + (ch.haus ? '<h4>Haus ohne Heizung</h4><div class="sw-pch">' + ch.haus + "</div>" : "")
        + (ch.absenkung ? "<h4>Absenken oder durchheizen?</h4>" + ch.absenkung : "")
        + (ch.heizung ? '<h4>Strombedarf je Tag nach Außentemperatur</h4><div class="sw-pch">' + ch.heizung + "</div>" : "")
        + '<p class="sw-muted">' + hn.map(esc).join("<br>") + "</p>"));
    }

    if (has("boerse_ct")) {
      var g = STATE.grid;
      var pc = card("Strompreis", figs(fig("Bezug gesamt (Netz, Abgaben, USt)", "gesamt_ct", 1, "ct", "sw-imp"), fig("davon Energie (inkl. USt)", "bezug_ct", 1, "ct"),
          fig("Lieferung", "lieferung_ct", 1, "ct", "sw-exp"), fig("Börse netto", "boerse_ct", 2, "ct"))
        + (ch.preis ? '<h4>Verlauf gestern bis morgen</h4><div class="sw-pch">' + ch.preis + "</div>" : "")
        + (ch.preis_tage ? '<h4>Letzte 30 Tage</h4><div class="sw-pch">' + ch.preis_tage + "</div>" : "")
        + (g ? "<h4>Netzpreise laut E-Control: " + esc(g.name) + '</h4><div class="sw-grid2">'
            + [["Netznutzung" + (g.niedertarif ? " (Niedertarif)" : ""), fnum(g.netznutzung_ct, 2) + " ct"], ["Netzverlust", fnum(g.netzverlust_ct, 3) + " ct"],
               ["Elektrizitätsabgabe", fnum(g.elektrizitaetsabgabe_ct, 2) + " ct"], ["Erneuerbaren-Förderbeitrag", fnum(g.oekostrom_foerderbeitrag_ct, 2) + " ct"],
               ["Fixkosten im Monat (inkl. USt)", fnum(val("fixkosten_monat_eur"), 2) + " €"]].map(function (x) { return "<div><span>" + esc(x[0]) + "</span><b>" + x[1] + "</b></div>"; }).join("")
            + '</div><p class="sw-muted">Tarif ' + esc(g.stand || T.stand) + ", netto je kWh" + (T.naechste ? "; ab " + esc(T.naechste.split("-").reverse().join(".")) + " gelten automatisch die neuen Werte" : "")
            + ". Zuletzt auf neue Netzpreise geprüft: " + ago(T.geprueft, now) + (T.fehler ? ' <span class="sw-err">(' + esc(T.fehler) + ")</span>" : "") + "." + (g.hinweis ? " " + esc(g.hinweis) : "") + "</p>"
            + '<div class="sw-btns"><button type="button" class="sw-btn" id="sw-tarife">Netzpreise aktualisieren</button></div>'
          : '<p class="sw-muted">Für den Gesamtpreis im Reiter Einstellungen dein Netzgebiet wählen.</p>'));
      if (g) pc.querySelector("#sw-tarife").addEventListener("click", updateTarife);
      add("preise", pc);
    }

    if (B) {
      var bm = B.monat, by = B.jahr, bn = B.netz_neu, eur = function (x) { return fnum(x, 0) + " €"; }, bnote = [];
      var tab = [["Energie", "energie"], ["Grundgebühr Lieferant", "grund"], ["Netz", "netz"], ["Leistung", "leistung"], ["Abgaben", "abgaben"], ["USt", "ust"], ["Stromrechnung", "summe"], ["Einspeisung", "erloes"], ["Unterm Strich", "saldo"]];
      bnote.push(by && by.gemessen >= 1 ? fnum(by.gemessen) + " % des Jahres sind gemessen, der Rest ist hochgerechnet." : "Fast alles ist noch hochgerechnet: aus deinem bisherigen Verbrauch, dem PV-Ertrag und den Börsenpreisen des letzten Jahres.");
      if (!B.angepasst) bnote.push("Genauer wird es mit den Jahreswerten deiner letzten Abrechnung (Einstellungen, Strompreis).");
      if (cfg.power_tariff && B.folgejahr && B.folgejahr.leistung) bnote.push("„Abrechnung nach gemessener Leistung“ ist eingeschaltet und macht im Folgejahr " + eur(B.folgejahr.leistung) + " netto aus. Schalte sie aus, wenn auf deiner Netzrechnung kein Leistungspreis steht.");
      if (!cfg.grundgebuehr_eur) bnote.push("Die Grundgebühr deines Lieferanten fehlt noch.");
      if (!STATE.grid) bnote.push("Ohne Netzgebiet fehlen Netz und Abgaben.");
      var bf = function (l, x, cls) { return '<div class="sw-fig ' + (cls || "") + '"><span class="sw-muted">' + esc(l) + "</span><b>" + eur(x) + "</b></div>"; };
      add("preise", card("Stromrechnung", figs(bf(bm.name + " bisher", B.bisher.summe), bf(bm.name + " voraussichtlich", bm.summe, "sw-imp"), by ? bf("Jahr voraussichtlich", by.summe, "sw-imp") : "", by ? bf("Einspeisung im Jahr", by.erloes, "sw-exp") : "", B.folgejahr ? bf("Folgejahr", B.folgejahr.summe) : "")
        + (ch.rechnung ? '<h4>Abrechnungsjahr ' + esc(by.von) + " bis " + esc(by.bis) + '</h4><div class="sw-pch">' + ch.rechnung + "</div>" : "")
        + '<details class="sw-more"><summary>Zusammensetzung</summary><div class="sw-tablewrap"><table><tbody><tr><td></td><td class="n">' + esc(bm.name) + "</td>" + (by ? '<td class="n">Jahr</td>' : "") + (B.folgejahr ? '<td class="n">Folgejahr</td>' : "") + "</tr>"
        + tab.map(function (t) { var s = t[1] === "summe" || t[1] === "saldo"; return "<tr" + (s ? ' class="sw-strong"' : "") + "><td>" + t[0] + "</td>" + [bm, by, B.folgejahr].filter(Boolean).map(function (x) { return '<td class="n">' + (t[1] === "erloes" ? fnum(-x[t[1]] || 0, 2) : fnum(x[t[1]], 2)) + " €</td>"; }).join("") + "</tr>"; }).join("")
        + '<tr><td>Netzbezug</td>' + [bm, by, B.folgejahr].filter(Boolean).map(function (x) { return '<td class="n">' + fnum(x.bezug_kwh) + " kWh</td>"; }).join("") + "</tr></tbody></table></div></details>"
        + (by && (by.einspeisung || []).length > 1 ? '<details class="sw-more"><summary>Einspeisetarife im Vergleich</summary><div class="sw-tablewrap"><table><tbody><tr><td></td><td class="n">im Schnitt</td><td class="n">Erlös im Jahr</td></tr>' + by.einspeisung.map(function (x) {
            return "<tr" + (x.aktiv ? ' class="sw-strong"' : "") + "><td>" + esc(x.name) + (x.aktiv ? " (dein Tarif)" : "") + (x.hinweis ? '<br><span class="sw-muted">' + esc(x.hinweis) + "</span>" : "") + '</td><td class="n">' + fnum(x.ct, 2) + ' ct</td><td class="n">' + eur(x.eur) + "</td></tr>";
          }).join("") + '</tbody></table></div><p class="sw-muted">Dieselbe Einspeisung mit den Preisen des Abrechnungsjahrs, Grundgebühr abgezogen. Noch nicht veröffentlichte Monate sind geschätzt.</p></details>' : "")
        + '<p class="sw-muted">' + bnote.map(esc).join(" ") + ' <a href="index.php?tab=settings">Einstellungen</a></p>'));
      if (bn) add("preise", card("Neues Netzentgelt ab " + datum(bn.ab), figs(bf("Netz heute, im Jahr", bn.alt), bf("Netz neu, im Jahr", bn.neu, bn.neu > bn.alt ? "sw-imp" : "sw-exp"), bf("Je kW weniger Spitze", bn.je_kw, "sw-exp"))
        + "<p>Dann zählt die höchste Viertelstunde jedes Monats: " + fnum(bn.eur_kw, 2) + " € je kW" + (bn.eur_kw_ueber10 ? ", über 10 kW " + fnum(bn.eur_kw_ueber10, 2) + " €" : "") + ". Mindestens " + fnum(bn.min_kw) + " kW werden verrechnet, die Netzpauschale entfällt.</p>"
        + '<p class="sw-muted">Gerechnet mit einer Spitze von ' + fnum(bn.spitze_kw, 1) + " kW, Netzpreise netto je kW, Jahresbeträge mit USt." + (bn.entwurf ? " Die Preise stammen aus dem Entwurf der E-Control und können sich noch ändern." : "") + ' Zum Vergleich: <a href="https://check.stromnetztarife.at/" target="_blank" rel="noopener">Netzentgelt-Check der E-Control</a></p>'));
    }

    if (has("pv_prognose_heute_kwh") || has("verbrauch_prognose_heute_kwh")) {
      var notes = [];
      if (has("pv_korrektur_proz")) notes.push("PV-Prognose mit " + fnum(val("pv_korrektur_proz")) + " % gewichtet – so viel der Vorhersage kam in den letzten zwei Tagen wirklich (z. B. weniger bei Schnee auf den Modulen).");
      if (has("solcast_heute_kwh")) notes.push("Solcast unkorrigiert: heute " + fnum(val("solcast_heute_kwh"), 1) + " kWh, morgen " + fnum(val("solcast_morgen_kwh"), 1) + " kWh.");
      if (has("verbrauch_grund_kwh")) notes.push("Verbrauch pro Tag: " + fnum(val("verbrauch_grund_kwh"), 1) + " kWh Haus + " + fnum(val("verbrauch_laden_kwh"), 1) + " kWh Autoladen" + (has("verbrauch_trend_proz") ? ", Trend Haus " + (val("verbrauch_trend_proz") > 0 ? "+" : "") + fnum(val("verbrauch_trend_proz")) + " %" : "") + ".");
      var ef = cs.effekte || {}, nm = cs.namen || ["Auto 1", "Auto 2"], lab = { anwesend: "Jemand", auto1: nm[0], auto2: nm[1] };
      if (cs.art) notes.push("An freien Tagen (Wochenende, Feiertag) braucht das Haus " + fnum(Math.abs(cs.art)) + " % " + (cs.art > 0 ? "mehr" : "weniger") + " Strom als an Werktagen, ohne Heizung und Autoladen gerechnet." + (has("tag_frei_morgen") ? " Morgen ist ein " + (val("tag_frei_morgen") ? "freier Tag." : "Werktag.") : ""));
      if (val("anwesend") === 0) notes.push("Gerade ist niemand zuhause. Die Prognose nimmt das noch für " + fnum(val("anwesend_gilt_h")) + " Stunden an.");
      Object.keys(ef).forEach(function (k) { if (k === "viele") notes.push("Mehr Personen als üblich zuhause: Verbrauch " + (ef[k]["1"] >= 0 ? "+" : "") + ef[k]["1"] + " %."); else notes.push(lab[k] + " zuhause: Verbrauch " + (ef[k]["1"] >= 0 ? "+" : "") + ef[k]["1"] + " %, unterwegs " + (ef[k]["0"] >= 0 ? "+" : "") + ef[k]["0"] + " %."); });
      if (has("verbrauch_prognose_treffer")) notes.push("Treffsicherheit der Verbrauchsprognose: " + fnum(val("verbrauch_prognose_treffer")) + " % über die letzten zwei Wochen.");
      if (has("verbrauch_je_grad_kwh")) notes.push("Je Grad kälter braucht das Haus rund " + fnum(val("verbrauch_je_grad_kwh"), 1) + " kWh mehr am Tag" + (has("temperatur_morgen_mittel") ? "; erwartetes Tagesmittel heute " + fnum(val("temperatur_heute_mittel"), 1) + " °C, morgen " + fnum(val("temperatur_morgen_mittel"), 1) + " °C" : "") + ".");
      if (val("verbrauch_verschoben_kwh")) notes.push("Wegen der Bezugsgrenze werden " + fnum(val("verbrauch_verschoben_kwh"), 1) + " kWh Autoladen auf spätere Stunden verteilt.");
      add("energie", card("PV und Verbrauch", figs(fig("PV heute", "pv_prognose_heute_kwh", 1, "kWh", "sw-pv"), fig("PV morgen", "pv_prognose_morgen_kwh", 1, "kWh", "sw-pv"),
          fig("Verbrauch heute", "verbrauch_prognose_heute_kwh", 1, "kWh"), fig("Verbrauch morgen", "verbrauch_prognose_morgen_kwh", 1, "kWh"), fig("Bilanz morgen", "bilanz_morgen_kwh", 1, "kWh"))
        + (ch.energie ? '<h4>Heute und morgen</h4><div class="sw-ech">' + ch.energie + "</div>" : "")
        + (ch.prognose ? '<h4>Verbrauch: Prognose und Wirklichkeit</h4><div class="sw-pch">' + ch.prognose + "</div>" : "") + '<p class="sw-muted">' + notes.map(esc).join("<br>") + "</p>"));
    }

    var names = cs.namen || [cfg.car1_name, cfg.car2_name], cars = "";
    [1, 2].forEach(function (i) {
      if (!has("soc_auto" + i + "_proz")) return;
      var soc = val("soc_auto" + i + "_proz"), home = val("auto" + i + "_zuhause"), info = [];
      if (home != null) info.push(home ? "zuhause" : "unterwegs");
      if (val("auto" + i + "_laedt")) info.push("lädt gerade");
      if (has("auto" + i + "_reichweite_km")) info.push(fnum(val("auto" + i + "_reichweite_km")) + " km Reichweite");
      info.push("Bedarf bis " + fnum(val("auto" + i + "_ziel_proz") || cfg.recommend_soc_target) + " %: " + fnum(val("auto" + i + "_bedarf_kwh"), 1) + " kWh");
      cars += '<div class="sw-car"><div><b>' + esc(names[i - 1] || "Auto " + i) + "</b> " + fnum(soc) + ' %</div><div class="sw-bar"><i style="width:' + Math.max(0, Math.min(100, soc)) + '%"></i></div><div class="sw-muted">' + esc(info.join(" · ")) + "</div></div>";
    });
    if (cars) add("geraete", card("Autos", '<div class="sw-cars">' + cars + "</div>"));

    if (has("produktion_heute") || has("produktion_monat") || has("produktion_jahr") || has("bezug_heute_kwh")) {
      add("energie", card("Gesamtstatistik", "<h4>Heute</h4>" + figs(fig("Produktion", "produktion_heute", 1, "kWh", "sw-pv"), fig("Verbrauch", "verbrauch_heute_kwh", 1, "kWh"), fig("Netzbezug", "bezug_heute_kwh", 1, "kWh", "sw-imp"),
          fig("Einspeisung", "lieferung_heute_kwh", 1, "kWh", "sw-exp"), fig("Autarkie", "autarkie_heute_proz", 0, "%", "sw-exp"), fig("Stromkosten", "kosten_heute_eur", 2, "€"), fig("Erlös", "erloes_heute", 2, "€"),
          fig(NM.wp1_name, "wp1_heute_kwh", 1, "kWh"), fig(NM.wp2_name, "wp2_heute_kwh", 1, "kWh"), fig("Warmwasser", "ww_strom_heute_kwh", 1, "kWh"), fig("Autoladen", "autos_heute_kwh", 1, "kWh"))
        + "<h4>Monat und Jahr</h4>" + figs(fig("Produktion Monat", "produktion_monat", 0, "kWh", "sw-pv"), fig("Produktion Jahr", "produktion_jahr", 0, "kWh", "sw-pv"), fig("Netzbezug Monat", "bezug_monat_kwh", 0, "kWh", "sw-imp"),
          fig("Stromkosten Monat", "kosten_monat_eur", 2, "€"), fig("Erlös Monat", "erloes_monat_eur", 2, "€"))
        + '<p class="sw-muted">Kosten und Erlös aus den Stundenpreisen, ohne Fixkosten. Netzbezug und Kosten zählen ab der Umstellung auf Loxone.</p>'));
    }

    var rows = STATE.meta.filter(function (m) { return has(m.key); })
      .map(function (m) { return "<tr><td>" + esc(m.label) + '</td><td class="n">' + (m.num ? fnum(val(m.key), /kWh|m\/s|mm/.test(m.unit) ? 1 : (/W|%|°|min/.test(m.unit) ? 0 : 2)) : esc(val(m.key))) + " " + esc(m.unit) + "</td></tr>"; });
    var all = el('<div class="sw-card"><h3>Alle Werte</h3><div class="sw-btns"><button class="sw-btn sw-big" id="sw-refresh">Jetzt aktualisieren</button></div><details><summary>Tabelle mit allen Werten anzeigen</summary><div class="sw-tablewrap"><table><tbody>' + (rows.join("") || '<tr><td class="sw-muted">Noch keine Werte</td></tr>') + "</tbody></table></div></details></div>");
    all.querySelector("#sw-refresh").addEventListener("click", function (e) {
      e.target.disabled = true; e.target.textContent = "Aktualisiere …";
      api("refresh").then(function (d) { toast(d.error ? d.error : "Aktualisiert", !!d.error); return load(); })
        .catch(function (err) { toast(err.message, true); e.target.disabled = false; e.target.textContent = "Jetzt aktualisieren"; });
    });
    add("energie", all);
    if (hot.length) panes.haus.insertBefore(el('<div class="sw-tips sw-hot">' + hot.map(tip).join("") + "</div>"), panes.haus.firstChild);
    wrap.appendChild(nav);
    Object.keys(panes).forEach(function (k) { if (panes[k].firstChild) wrap.appendChild(panes[k]); else { nav.querySelector('[data-go="' + k + '"]').remove(); if (PANE === k) PANE = "haus"; } });
    show(PANE);
    return wrap;
  }

  function datum(iso) { return iso.split("-").reverse().map(Number).join("."); }

  function updateTarife(ev) {
    ev.target.disabled = true;
    api("update_tarife").then(function (r) { toast(r.neu ? "Neue Netzpreise geladen (Tarif " + r.stand + ")" : "Netzpreise sind aktuell (Tarif " + r.stand + ")"); return load(); })
      .catch(function (e) { toast(e.message, true); ev.target.disabled = false; });
  }

  // -------------------------------------------------------------- Einstellungen
  function field(label, inner, hint) {
    return '<div class="sw-field">' + (label ? "<label>" + esc(label) + "</label>" : "") + inner + (hint ? '<div class="sw-muted">' + hint + "</div>" : "") + "</div>";
  }
  var ICON = {
    haus: '<path d="M4 11l8-7 8 7M6 9.5V20h12V9.5"/>', uhr: '<path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3.5 2"/>', saeulen: '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>',
    laden: '<path d="M13 2L5 13h6l-1 9 8-12h-6z"/>', preis: '<path d="M17 6.5A7 7 0 1 0 17 17.500M4 10.500h9M4 13.500h9"/>', prognose: '<path d="M4 4v16h16M7 15l4-5 3 3 5-7"/>',
    Netz: '<path d="M12 2v20M6 7h12M4 12h16M8 22l4-15 4 15"/>', PV: '<path d="M5 5h14l2 11H3zM12 5v11M4 10.500h16M12 16v4M8 20h8"/>', Speicher: '<path d="M3 8h15v9H3zM18 11h3v3h-3M7 10.500v4M10.500 10.500v4"/>',
    Warmwasser: '<path d="M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z"/>', "Wärmepumpen": '<path d="M7 4c-3 4 3 5 0 9-1.500 2.500-1 4 0 7M12 4c-3 4 3 5 0 9-1.500 2.500-1 4 0 7M17 4c-3 4 3 5 0 9-1.500 2.500-1 4 0 7"/>',
    "E-Autos": '<path d="M4 17v-5l2-5h12l2 5v5zM4 12h16M7 17v2M17 17v2M7 14.500h1M16 14.500h1"/>', Anwesenheit: '<path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-5 4-7 8-7s8 2 8 7"/>', Haushalt: '<path d="M5 3h14v18H5zM5 7h14M8 5h2M12 18a4 4 0 1 0 0-8 4 4 0 0 0 0 8z"/>', udp: '<path d="M3 12h13M11 7l5 5-5 5M20 5v14"/>', mqtt: '<path d="M4 20h.01M4 14a6 6 0 0 1 6 6M4 9a11 11 0 0 1 11 11M4 4a16 16 0 0 1 16 16"/>'
  };
  function svg(k) { return '<svg viewBox="0 0 24 24" aria-hidden="true">' + ICON[k] + "</svg>"; }
  function hh(ts) { return ("0" + new Date(ts * 1000).getHours()).slice(-2); }

  function settings() {
    var c = STATE.config;
    dirty = {};
    var cs = STATE.consumption || {}, src = STATE.quellen || [], live = cs.eingaenge || {}, bad = cs.quellenfehler || {};
    function nn(x, d) { return (x === undefined || x === null) ? d : x; }
    function nf(key, label, step, hint, ph) { return field(label, '<input class="sw-input" data-cfg="' + key + '" type="number" step="' + step + '" value="' + esc(ph !== undefined && !c[key] ? "" : c[key]) + '"' + (ph !== undefined ? ' placeholder="' + esc(ph) + '"' : "") + ">", hint); }
    function tf(key, label, hint) { return field(label, '<input class="sw-input" data-cfg="' + key + '" value="' + esc(c[key]) + '">', hint); }
    var NM = STATE.namen || {}, GEN = { car1_name: "Auto 1", car2_name: "Auto 2", wp1_name: "Wärmepumpe", wp2_name: "Wärmepumpe 2", speicher_name: "Speicher", ww_name: "Warmwasser" };
    function nameField(key, label, hint) {       // leer = Name des Loxone-Bausteins bzw. des gefundenen Geräts
      return field(label, '<input class="sw-input" data-cfg="' + key + '" maxlength="30" value="' + esc(c[key] === GEN[key] ? "" : c[key]) + '" placeholder="' + esc(NM[key] || GEN[key]) + '">', hint || "Leer = Name aus Loxone oder der Gerätesuche.");
    }
    function sw(attr, on, label, hint) { return '<label class="sw-check"><span>' + label + (hint ? '<small class="sw-muted">' + hint + "</small>" : "") + '</span><input type="checkbox" ' + attr + (on ? " checked" : "") + "></label>"; }
    function cb(key, label, hint) { return sw('data-cfg="' + key + '"', c[key], label, hint); }
    function grid() { return '<div class="sw-form">' + Array.prototype.join.call(arguments, "") + "</div>"; }
    function more(title, inner) { return '<details class="sw-more"><summary>' + title + "</summary>" + inner + "</details>"; }
    function card(title, inner) { return '<div class="sw-card">' + (title ? "<h3>" + title + "</h3>" : "") + inner + "</div>"; }
    var HINT = { grid: "Energieflussmonitor „Gpwr“", load: "Energieflussmonitor „Cpwr“", pv: "Energieflussmonitor „Ppwr“", limit: "derselbe Wert, der am Lastmanager „MaxP“ anliegt; geht nur, wenn unten keine eigene Grenze eingetragen ist",
      ww: "Fühler im Warmwasserspeicher", wwpower: "Zähler der Warmwasser-Wärmepumpe bzw. E-Patrone", wp1: "Zähler der Wärmepumpe", waschen: "Zähler dieser Geräte", raum: "Raumfühler, z. B. Wohnzimmer; aus mehreren Räumen wird das Mittel gebildet", ziel1: "Ladelimit des Autos", ziel2: "Ladelimit des Autos", heizvl: "Fühler im Vorlauf; bei stehender Umwälzpumpe ist der Wert ohne Aussage", heizrl: "Fühler im Rücklauf; reicht auch alleine für den Estrich-Füllstand", autos: "Wallbox Manager „Cp“; trennt Autoladen genau vom Hausverbrauch", presence: "Baustein „Präsenz Zentral“" };
    var TYPES = { baustein: "Loxone: Baustein auswählen", loxone: "Loxone: Virtueller Ausgang", mqtt: "MQTT-Topic", http: "HTTP-Adresse (z. B. Shelly)", stellantis: "Plugin Stellantis", aus: "nicht verwenden" };
    function liveText(q) { var L = live[q.key]; return L ? (q.key === "presence" || /^home/.test(q.key) ? (L.v > 0 ? "ja" : "nein") : fnum(L.v, q.unit === "kW" ? 2 : q.unit === "°C" ? 1 : 0) + " " + q.unit) : ""; }

    // Eine Zeile je Messwert: Wert und Herkunft sichtbar, die Auswahl erst auf „Ändern“
    function srcRow(q) {
      var e = (c.quellen || {})[q.key] || {}, L = live[q.key], opts = q.nur ? ["baustein"] : ["baustein", "loxone", "mqtt", "http"];
      if (q.plugin) opts.unshift("stellantis");
      opts.push("aus");
      var u = API_BASE + "?key=" + encodeURIComponent(c.key || "") + "&ingest=" + q.key + "&value=" + (q.unit === "kW" ? "<v.2>" : q.unit ? "<v.1>" : "<v>");
      var state = bad[q.key] ? '<span class="sw-err">' + esc(bad[q.key]) + "</span>" : L ? ago(L.ts, STATE.now) : q.typ === "aus" ? "" : q.typ === "stellantis" ? "kommt aus dem Plugin, falls installiert" : "noch kein Wert";
      return '<div class="sw-src" data-src="' + q.key + '"><div class="sw-srchead"><div><b>' + esc(q.label) + '</b><div class="sw-muted"><span class="sw-from"></span>' + (state ? " · " + state : "") + '</div></div><span class="sw-live">' + (q.typ === "aus" ? "–" : esc(liveText(q) || "–")) + '</span><button type="button" class="sw-btn" data-edit aria-expanded="false" aria-label="Quelle ändern: ' + esc(q.label) + '">Ändern</button></div>'
        + '<div class="sw-edit" hidden>' + field("Woher kommt der Wert?", '<select class="sw-input" aria-label="Quelle für ' + esc(q.geraet + ", " + q.label) + '" data-q="typ">' + opts.map(function (o) { return '<option value="' + o + '"' + (q.typ === o ? " selected" : "") + ">" + TYPES[o] + "</option>"; }).join("") + "</select>")
        + '<div data-for="loxone" class="sw-link"><code>' + esc(u) + '</code><button type="button" class="sw-btn" data-copy="' + esc(u) + '">Kopieren</button></div>' + (HINT[q.key] ? '<div data-for="loxone" class="sw-muted">Passt zu: ' + HINT[q.key] + "</div>" : "")
        + '<div data-for="baustein" class="sw-parts"></div>' + (q.summe ? '<button type="button" class="sw-btn" data-for="baustein" data-add>+ Baustein dazuzählen</button>' : "")
        + '<div data-for="mqtt http" class="sw-srcadr">' + field("Topic oder Adresse", '<input class="sw-input" data-q="adresse" value="' + esc(e.adresse || "") + '">') + field("Feld bei JSON", '<input class="sw-input" data-q="feld" value="' + esc(e.feld || "") + '" placeholder="z. B. emeters.0.power">')
        + "</div>" + '<div data-for="baustein mqtt http" class="sw-factor">' + field("Umrechnungsfaktor", '<input class="sw-input" data-q="faktor" data-name="' + esc(e.name || "") + '" value="' + esc(e.faktor == null ? "" : e.faktor) + '" placeholder="1">', q.unit === "kW" ? "Watt → kW: 0,001. Minus dreht das Vorzeichen." : "") + "</div></div></div>";
    }
    // Bausteine aus der Struktur des Miniservers
    var PREF = { grid: ["Gpwr", "Pf"], pv: ["Ppwr", "Pf"], load: ["Cpwr", "Pf"], soc: ["Slvl"], wwpower: ["Pf"], wp1: ["Pf"], wp2: ["Pf"], wwheat: ["Pf"], wpheat: ["Pf"], autos: ["Cp", "Pf"], waschen: ["Pf"], presence: ["P"] };
    var names = {}, byId = {};
    function setStructure(d) {
      STRUCT = d; names = {}; byId = {};
      var dl = form.querySelector("#sw-blocks"), html = "", several = Object.keys(d.ms || {}).length > 1;
      d.controls.forEach(function (x) {
        var n = x.n + " · " + (x.r || "ohne Raum") + " · " + x.t + (several ? " · " + d.ms[x.ms] : "");
        while (names[n]) n += " ′";
        names[n] = x; x.label = n; byId[x.ms + "/" + x.u] = x;
        html += '<option value="' + esc(n) + '"></option>';
      });
      dl.innerHTML = html;
      form.querySelector("#sw-structinfo").textContent = d.controls.length + " Bausteine vom Miniserver, gelesen " + ago(d.ts, Date.now() / 1000) + ".";
      form.querySelector("#sw-suggest").disabled = !Object.keys(d.vorschlag || {}).length;
      form.querySelectorAll(".sw-part").forEach(function (p) { var x = byId[p.getAttribute("data-ms") + "/" + p.getAttribute("data-uuid")]; if (x) p.querySelector("[data-p=name]").value = x.label; });
      form.querySelectorAll(".sw-src").forEach(sync);
    }
    function fetchStructure(refresh) {
      return api("structure", { refresh: refresh ? 1 : 0 }).then(setStructure).catch(function (e) { form.querySelector("#sw-structinfo").innerHTML = '<span class="sw-err">' + esc(e.message) + "</span>"; throw e; });
    }
    function loadOutputs(p, key, want) {
      var ms = p.getAttribute("data-ms"), uuid = p.getAttribute("data-uuid"), s = p.querySelector("[data-p=aus]"), info = p.querySelector(".sw-muted");
      if (!uuid) return;
      info.textContent = "lese Ausgänge …";
      api("outputs", { ms: ms, uuid: uuid }).then(function (d) {
        if (p.getAttribute("data-uuid") !== uuid) return;
        var have = d.ausgaenge.map(function (o) { return o.n; });
        if (want == null) want = (PREF[key] || []).filter(function (n) { return have.indexOf(n) >= 0; })[0] || "";
        s.innerHTML = d.ausgaenge.map(function (o) { return '<option value="' + esc(o.n) + '">' + esc(o.n || "Hauptwert") + " = " + fnum(o.v, 2) + "</option>"; }).join("");
        if (have.indexOf(want) < 0) s.insertAdjacentHTML("beforeend", '<option value="' + esc(want) + '">' + esc(want || "Hauptwert") + " (kein Wert)</option>");
        s.value = want; info.textContent = ""; sync(p.closest(".sw-src"));
      }).catch(function (e) { info.innerHTML = '<span class="sw-err">' + esc(e.message) + "</span>"; });
    }
    function addPart(row, part) {
      var key = row.getAttribute("data-src"), box = row.querySelector(".sw-parts");
      var p = el('<div class="sw-part"><input class="sw-input" list="sw-blocks" data-p="name" placeholder="Baustein suchen: Name, Raum oder Typ" aria-label="Loxone-Baustein"><select class="sw-input" data-p="aus" aria-label="Ausgang"><option value="">Ausgang</option></select><button type="button" class="sw-btn" aria-label="Baustein entfernen">×</button><span class="sw-muted"></span></div>');
      function pick(ms, uuid) { p.setAttribute("data-ms", ms); p.setAttribute("data-uuid", uuid); }
      pick(part ? part.ms : "", part ? part.uuid : "");
      if (part) {
        p.querySelector("[data-p=name]").value = (byId[part.ms + "/" + part.uuid] || {}).label || part.name || part.uuid;
        p.querySelector("[data-p=aus]").innerHTML = '<option value="' + esc(part.aus || "") + '">' + esc(part.aus || "Hauptwert") + "</option>";
      }
      p.querySelector("[data-p=name]").addEventListener("change", function (e) {
        var x = names[e.target.value];
        pick(x ? x.ms : "", x ? x.u : "");
        p.querySelector(".sw-muted").innerHTML = x || !e.target.value ? "" : '<span class="sw-err">Bitte einen Eintrag aus der Liste wählen.</span>';
        if (x) loadOutputs(p, key, null);
      });
      p.querySelector("[data-p=aus]").addEventListener("focus", function () { if (this.options.length < 2) loadOutputs(p, key, this.value); });
      p.querySelector("button").addEventListener("click", function () { p.remove(); if (!box.children.length) addPart(row); sync(row); mark(); });
      box.appendChild(p);
      return p;
    }
    function useBlock(row, part, more) {
      row.querySelector('[data-q="typ"]').value = "baustein";
      row.querySelector(".sw-parts").innerHTML = "";
      [part].concat(more || []).forEach(function (p) { loadOutputs(addPart(row, p), row.getAttribute("data-src"), p.aus); });
      sync(row);
    }
    function sync(row) {
      var t = row.querySelector('[data-q="typ"]').value, from = TYPES[t];
      row.querySelectorAll("[data-for]").forEach(function (x) { x.hidden = x.getAttribute("data-for").split(" ").indexOf(t) < 0; });
      if (t === "baustein") {
        from = [].slice.call(row.querySelectorAll(".sw-part")).filter(function (p) { return p.getAttribute("data-uuid"); }).map(function (p) {
          var a = p.querySelector("[data-p=aus]").value;
          return p.querySelector("[data-p=name]").value.split(" · ")[0] + (a ? " „" + a + "“" : "");
        }).join(" + ") || "Baustein noch auswählen";
      } else if (t === "mqtt" || t === "http") from = (t === "mqtt" ? "MQTT " : "HTTP ") + (row.querySelector('[data-q="adresse"]').value || "– Adresse fehlt");
      row.querySelector(".sw-from").textContent = from;
    }

    // Jeder Bereich: [Schlüssel, Titel, Inhalt]
    var DEV = {
      Netz: ["Netzanschluss", grid(nf("limit_kw", "Max. Bezugsleistung (kW)", 0.5, "Leer = gemessener Wert" + (cs.grenze_loxone ? " (derzeit " + fnum(cs.grenze_loxone, 1) + " kW)" : "") + ".", "aus Messwert"), nf("limit_expensive_kw", "In teuren Stunden höchstens (kW)", 0.5, "Senkt den Vorschlag für den Lastmanager, wenn der Strom über dem Tagesschnitt liegt.", "aus")), ""],
      PV: ["PV-Anlage", cb("solcast_enabled", "Prognose von PV Solcast NG verwenden", "falls das Plugin installiert ist"), ""],
      Speicher: ["Stromspeicher", grid(nameField("speicher_name", "Name"), nf("battery_kwh", "Kapazität (kWh)", 0.1, "", cs.batterie_kwh ? cs.batterie_kwh + " (ermittelt)" : "bitte eintragen"), nf("battery_min_soc", "Reserve (%)", 1, "Bleibt immer im Speicher.")) + cb("battery_grid_charge", "Darf mit günstigem Netzstrom geladen werden")
        + cb("peak_enabled", "Peak Shaving", "Der Speicher deckt Leistungsspitzen über der Grenze ab und hält dafür Energie zurück. Teure Stunden plant er nach dem Preis.")
        + grid(nf("peak_kw", "Bezugsgrenze für Peak Shaving (kW)", 0.5, "Leer = automatisch: Das Plugin lernt für jeden Monat die tiefste Grenze, die an allen Tagen hält" + (cs.spitzen && cs.spitzen.length > 1 ? " (jetzt " + fnum(cs.spitzen[0].ziel, 1) + " kW, nächster Monat " + fnum(cs.spitzen[1].ziel, 1) + " kW)" : "") + ". Eine eigene Grenze gilt auch für das Laden der Autos.", "automatisch")),
        grid(nf("battery_kw", "Lade-/Entladeleistung (kW)", 0.5), nf("battery_wear_ct", "Abnutzung (ct je entladener kWh)", 0.5, "Verhindert Empfehlungen für winzige Preisunterschiede."))],
      Warmwasser: ["Warmwasser", cb("ww_enabled", "Als Energiespeicher einplanen") + grid(nameField("ww_name", "Name"), nf("ww_min", "Mindestens (°C)", 1), nf("ww_max", "Höchstens (°C)", 1, "So warm darf es mit günstigem Strom werden."), nf("ww_liter", "Inhalt (Liter)", 10)),
        grid(nf("ww_kw", "Stromaufnahme der Wärmepumpe (kW)", 0.1), nf("ww_cop", "Arbeitszahl (COP)", 0.1, "Wärme je kWh Strom; reiner Elektroboiler = 1."), nf("ww_patrone_kw", "E-Patrone (kW)", 0.5, "Für PV-Überschuss; leer = keine.", "keine"))],
      "Wärmepumpen": ["Heizung", cb("heiz_enabled", "Nach Außentemperatur und Vorhersage planen", "braucht das Plugin Weather4Lox") + grid(nameField("wp1_name", "Name Wärmepumpe 1"), nameField("wp2_name", "Name Wärmepumpe 2"), nf("heiz_grenze", "Heizgrenze (°C)", 0.5, has("heiz_grenze_gelernt") ? "Aus dem Zähler gelernt: " + fnum(val("heiz_grenze_gelernt"), 1) + " °C. Der eigene Wert gilt nur ohne Messwerte." : "Ab dieser Außentemperatur wird nicht mehr geheizt."), nf("heiz_puffer_h", "Haus hält die Wärme (h)", 1, has("heiz_puffer_gelernt_h") ? "Gelernt: " + fnum(val("heiz_puffer_gelernt_h"), 0) + " h beim aktuellen Wetter. Der eigene Wert gilt nur, wenn „Gelernte Trägheit verwenden“ aus ist." : "Fußbodenheizung eher 6–8, Heizkörper 2–3.")),
        cb("heiz_luft", "Luft-Wärmepumpe", "braucht bei Kälte mehr Strom je kWh Wärme") + cb("heiz_gelernt", "Gelernte Trägheit verwenden", "überbrückt teure Stunden so lange, wie das Haus höchstens 0,5 °C abkühlt") + cb("absenktest_enabled", "Absenktest", "misst rund fünf Wochen lang im Wechsel mit und ohne Nachtabsenkung; Loxone muss dafür absenktest_jetzt auswerten") + grid(nf("heiz_hub_k", "Sollwert verschieben um (K)", 0.5), nf("heiz_kw", "Stromaufnahme maximal (kW)", 0.1, "Leer = aus dem Zähler gelernt.", "automatisch"), nf("heiz_cop", "Arbeitszahl (COP)", 0.1, "Wärme je kWh Strom."),
          nf("raum_min", "Mindestens im Haus (°C)", 0.5, "Damit rechnet das Plugin, wie lange das Haus ohne Heizung warm genug bleibt."), nf("raum_max", "Nicht vorheizen ab Raumtemperatur (°C)", 0.5, "Braucht die Raumtemperatur als Messwert. Im letzten Grad darunter wird weniger vorgeheizt."), nf("estrich_m2", "Beheizte Estrichfläche (m²)", 5, "Damit rechnet das Plugin, wie viel Wärme der Boden aufnimmt; leer = aus den Stunden oben. Den Füllstand misst es mit Vorlauf und Rücklauf.", "unbekannt"), nf("estrich_cm", "Estrichdicke (cm)", 0.5))],
      "E-Autos": ["Autos", grid(nameField("car1_name", "Name Auto 1"), nf("car1_kwh", "Akku " + esc(NM.car1_name || "Auto 1") + " (kWh)", 0.1), nameField("car2_name", "Name Auto 2", "Leer = Name aus dem Stellantis-Plugin, Loxone oder der Gerätesuche."), nf("car2_kwh", "Akku " + esc(NM.car2_name || "Auto 2") + " (kWh)", 0.1), nf("car_kw", "Ladeleistung der Wallbox (kW)", 0.1)) + '<p class="sw-muted">Ladeziel und Abfahrtszeit stehen unter „Wann laden?“.</p>', ""],
      Haushalt: ["Haushaltsgeräte", '<p class="sw-muted">Waschmaschine, Trockner und Geschirrspüler zusammen. Aus dem Zähler lernt das Plugin, wie viel sie am Tag brauchen, und zeichnet diese Menge im Energiefahrplan in die günstigste Zeit. Die Laufzeit steht unter „Wann laden?“.</p>', ""],
      Anwesenheit: ["Anwesenheit", "", ""]
    };
    var form = el("<div></div>"), secs = {};
    function section(key, title) { var s = el('<div data-sec="' + key + '" hidden><div class="sw-back"><button type="button" class="sw-btn" data-go="">‹ Einstellungen</button><h2>' + esc(title) + "</h2></div></div>"); secs[key] = title; form.appendChild(s); return s; }

    var home = form.appendChild(el('<div data-sec=""></div>'));
    var ladenSec = section("laden", "Wann laden?"), preisSec = section("preis", "Strompreis"), progSec = section("prognose", "Prognose und Empfehlungen");
    Object.keys(DEV).forEach(function (d) {
      var s = section(d, DEV[d][0]), rows = src.filter(function (q) { return q.geraet === d; });
      s.appendChild(el(card("Messwerte", rows.map(srcRow).join(""))));
      if (DEV[d][1]) s.appendChild(el(card("Einstellungen", DEV[d][1] + (DEV[d][2] ? more("Erweitert", DEV[d][2]) : ""))));
    });
    var mqttSec = section("mqtt", "MQTT"), udpSec = section("udp", "UDP an den Miniserver");

    // ---- Startansicht mit Kacheln
    var area = ((STATE.tarife || {}).gebiete || []).filter(function (x) { return x.id === c.grid_area; })[0];
    var fix = c.recommend_price_mode === "fix";
    function tile(key, title, text, st) { return '<button type="button" class="sw-tile ' + (st || "") + '" data-go="' + key + '"><i>' + svg(key) + "</i><span><b>" + esc(title) + '</b><span class="sw-muted">' + text + "</span></span></button>"; }
    function devTile(d) {
      var rows = src.filter(function (q) { return q.geraet === d && q.typ !== "aus"; }), err = rows.filter(function (q) { return bad[q.key]; }).length, got = rows.filter(function (q) { return liveText(q); });
      var t = err ? "Ein Wert kommt nicht an" : got.length ? got.slice(0, 2).map(liveText).join(" · ") : rows.length ? "noch keine Werte" : "nicht eingerichtet";
      return tile(d, DEV[d][0], esc(t), err ? "warn" : got.length ? "on" : "");
    }
    var auto = c.betriebsmodus === "autarkie";
    home.innerHTML = '<h2>Betriebsmodus</h2><div class="sw-card"><div class="sw-seg" role="radiogroup" aria-label="Betriebsmodus"><label><input type="radio" name="b-mode" value="kosten"' + (auto ? "" : " checked") + '><span>Kostenoptimiert</span></label><label><input type="radio" name="b-mode" value="autarkie"' + (auto ? " checked" : "") + '><span>Max. Autarkie</span></label></div><p class="sw-muted" id="b-text"></p></div>'
      + '<h2>Regeln</h2><div class="sw-tiles">'
      + tile("laden", "Wann laden?", c.recommend_enabled ? "PV ab " + fnum(c.recommend_pv_surplus_w / 1000, 1) + " kW · Netz " + (auto ? "nur unter " + fnum(c.autarkie_min_soc) + " %" : fix ? "bis " + fnum(c.recommend_price_ct, 1) + " ct" : "zur günstigsten Zeit") : "Ladesignal aus", c.recommend_enabled ? "on" : "")
      + tile("preis", "Strompreis", (has("gesamt_ct") ? "jetzt " + fnum(val("gesamt_ct"), 1) + " ct · " : "") + esc(area ? area.name : "Netzgebiet wählen"), area && c.price_enabled ? "on" : "warn")
      + tile("prognose", "Prognose und Empfehlungen", c.consumption_enabled && c.advisor_enabled ? "eingeschaltet" : "teilweise aus", c.consumption_enabled && c.advisor_enabled ? "on" : "")
      + '</div><h2>Geräte</h2><div class="sw-tiles">' + Object.keys(DEV).map(devTile).join("") + "</div>"
      + '<div class="sw-card sw-suggest"><h3>Messwerte aus Loxone</h3><p class="sw-muted" id="sw-structinfo">Lese die Struktur vom Miniserver …</p><div class="sw-btns"><button type="button" class="sw-btn sw-big" id="sw-suggest" disabled>Passende Bausteine übernehmen</button><button type="button" class="sw-btn" id="sw-struct">Struktur neu einlesen</button></div><ul class="sw-found" id="sw-found"></ul><div id="sw-hints" hidden><h4>Werte, die der Miniserver kennt</h4><ul class="sw-found"></ul><button type="button" class="sw-btn" id="sw-usehints">Werte übernehmen</button></div><datalist id="sw-blocks"></datalist></div>'
      + '<div class="sw-card"><h3>Geräte im Netz suchen</h3><p class="sw-muted">Findet Shelly, go-e, Fronius, OpenDTU, Tasmota, my-PV und HeishaMon samt Messwerten. Es wird nur gelesen; ein Durchlauf dauert nur einige Sekunden.</p><div class="sw-btns"><button type="button" class="sw-btn sw-big" id="sw-scan">Suche starten</button><input class="sw-input sw-host" id="sw-host" inputmode="decimal" placeholder="einzelne Adresse, z. B. 192.168.1.50" aria-label="Einzelne Adresse"><button type="button" class="sw-btn" id="sw-scan1">Adresse prüfen</button></div><p class="sw-muted" id="sw-scaninfo"></p><div class="sw-devs" id="sw-devs"></div></div>'
      + '<h2>Verbindung</h2><div class="sw-tiles">' + tile("mqtt", "MQTT", c.mqtt_enabled ? "sendet an „" + esc(c.topic) + "“" : "aus", c.mqtt_enabled ? "on" : "")
        + tile("udp", "UDP", STATE.udp.error ? "Senden nicht möglich" : c.udp_enabled ? "sendet an Port " + esc(c.udp_port) : "aus", STATE.udp.error ? "warn" : c.udp_enabled ? "on" : "") + "</div>";
    function go(key) {
      if (!(key in secs)) key = "";
      SECT = key;
      form.querySelectorAll("[data-sec]").forEach(function (s) { s.hidden = s.getAttribute("data-sec") !== key; });
      if (root.getBoundingClientRect().top < 0) root.scrollIntoView();
    }
    form.addEventListener("click", function (e) { var b = e.target.closest("[data-go]"); if (b) go(b.getAttribute("data-go")); });

    // ---- Wann laden?
    var ueber = has("einspeisung_w") || has("bezug_w") ? ((val("einspeisung_w") || 0) - (val("bezug_w") || 0)) / 1000 + (val("autos_kw") || 0) : null;
    var hours = STATE.preise || [], plan = {}, cts = hours.map(function (h) { return h.ct; });
    (cs.ladeplan || []).forEach(function (t) { plan[t] = 1; });
    var cMin = Math.min.apply(null, cts), cMax = Math.max.apply(null, cts), pWish = nn(c.recommend_price_ct, 20);
    var pMin = Math.floor(Math.min(cts.length ? cMin - 5 : 0, pWish)), pMax = Math.ceil(Math.max(cts.length ? cMax + 5 : 40, pWish));
    function slider(id, min, max, step, value, unit, label) {
      return '<div class="sw-slide"><input type="range" aria-label="' + label + '" data-slide="' + id + '" min="' + min + '" max="' + max + '" step="' + step + '" value="' + esc(value) + '"><span class="sw-slidenum"><input class="sw-input" id="' + id + '" aria-label="' + label + '" type="number" step="' + step + '" value="' + esc(value) + '"> ' + unit + "</span></div>";
    }
    ladenSec.appendChild(el('<div class="sw-card">' + sw('id="r-en"', c.recommend_enabled, "Ladesignal für die Wallbox berechnen", "Loxone bekommt <code>laden_jetzt</code> (0/1) und <code>laden_empfehlung</code> (2 = PV, 1 = Netz, 0 = warten)") + "</div>"));
    ladenSec.appendChild(el('<div class="sw-card sw-rule"><div class="sw-rulehead"><i>1</i><h3>Mit Sonnenstrom laden</h3><span class="sw-chip" id="r-pvchip"></span></div>'
      + '<p>Ab diesem PV-Überschuss wird geladen, egal was der Strom kostet:</p>' + slider("r-pv", 0, 11, 0.1, nn(c.recommend_pv_surplus_w, 1400) / 1000, "kW", "PV-Überschuss ab")
      + '<div class="sw-meter"><i id="r-pvbar"></i><b id="r-pvmark"></b></div><p class="sw-muted" id="r-pvtext"></p>'
      + '<div class="sw-btns"><button type="button" class="sw-btn" data-pv="1.4">1-phasig: ab 1,4 kW</button><button type="button" class="sw-btn" data-pv="4.1">3-phasig: ab 4,1 kW</button></div>'
      + '<p class="sw-muted">Überschuss = Einspeisung plus das, was die Autos gerade laden. 1,4 und 4,1 kW entsprechen 6 A, dem kleinsten Ladestrom der meisten Autos.</p></div>'));
    ladenSec.appendChild(el('<div class="sw-card sw-rule"><div class="sw-rulehead"><i>2</i><h3>Mit Netzstrom laden</h3><span class="sw-chip" id="r-pcchip"></span></div>'
      + '<div id="r-aut"><p>Im Modus „Max. Autarkie“ kommt Netzstrom nur bis zum Mindestladestand (unten) ins Auto, zu den günstigsten Stunden vor der Abfahrt. Den Rest lädt die Sonne.</p></div><div id="r-kost"><p>Reicht die Sonne nicht, wird aus dem Netz geladen:</p><div class="sw-seg" role="radiogroup" aria-label="Netzstrom"><label><input type="radio" name="r-mode" value="plan"' + (fix ? "" : " checked") + '><span>zur günstigsten Zeit</span></label><label><input type="radio" name="r-mode" value="fix"' + (fix ? " checked" : "") + "><span>bis zu einem festen Preis</span></label></div>"
      + '<div id="r-fix">' + slider("r-pc", pMin, pMax, 0.5, pWish, "ct", "Netzbezug bis") + "</div></div>"
      + '<div class="sw-hours" id="r-hours"></div><p id="r-pctext"></p><p class="sw-muted" id="r-pchint"></p></div>'));
    ladenSec.appendChild(el('<div class="sw-card sw-rule"><div class="sw-rulehead"><i>3</i><h3>Fertig, wenn</h3></div>' + grid(nf("recommend_soc_target", "Ladeziel (%)", 5, "Darüber wird nicht mehr geladen. Meldet ein Auto sein eigenes Ladeziel (Einstellungen, Autos), gilt dieses."), tf("car_ready", "Abfahrt um (HH:MM)", "Bis dahin sucht der Ladeplan die günstigsten Stunden."),
        field("Abfahrt am Wochenende (HH:MM)", '<input class="sw-input" data-cfg="car_ready_we" value="' + esc(c.car_ready_we || "") + '" placeholder="' + esc(c.car_ready) + '">', "Gilt auch an Feiertagen. Leer = wie an Werktagen."),
        nf("autarkie_min_soc", "Mindestladestand (%)", 5, "So viel ist bis zur Abfahrt auf jeden Fall geladen. Darüber darf das Auto warten: bei max. Autarkie auf die Sonne, sonst auf die nächsten Nächte, wenn es die Monatsspitze (Peak Shaving, Leistungspreis) erhöhen würde. 100 = nie warten."))
      + "<h4>Eigene Werte je Auto</h4>" + [1, 2].map(function (i) {
        var n = NM["car" + i + "_name"] || "Auto " + i, own = c["car" + i + "_ready"] || c.car_ready;
        return grid(field(n + ": Abfahrt um (HH:MM)", '<input class="sw-input" data-cfg="car' + i + '_ready" value="' + esc(c["car" + i + "_ready"] || "") + '" placeholder="' + esc(c.car_ready) + '">'),
          field(n + ": Abfahrt am Wochenende", '<input class="sw-input" data-cfg="car' + i + '_ready_we" value="' + esc(c["car" + i + "_ready_we"] || "") + '" placeholder="' + esc(c.car_ready_we || own) + '">'),
          nf("car" + i + "_min_soc", n + ": Mindestladestand (%)", 5, "", fnum(c.autarkie_min_soc)));
      }).join("") + '<p class="sw-muted">Leer = wie oben. Vor einer langen Fahrt: Taste „Morgen voll“ in der Übersicht oder auf der App-Seite. Sie lädt das Auto einmalig bis zur nächsten Abfahrt auf 100 %, danach gilt wieder diese Einstellung.</p></div>'));
    ladenSec.appendChild(el(card("Mindestlaufzeiten", '<p class="sw-muted">So viele Stunden bleibt ein Gerät mindestens eingeplant, wenn es einmal gestartet ist. Schont Wärmepumpe und Ladetechnik.</p>'
      + grid(nf("lauf_auto_h", "Autos (h)", 1), nf("lauf_ww_h", "Warmwasser (h)", 1, "Höchstens so lange, wie der Speicher Wärme aufnehmen kann."), nf("lauf_heiz_h", "Heizung vorheizen (h)", 1), nf("lauf_geraete_h", "Geräte (h)", 1, "Laufzeit von Waschmaschine, Trockner und Geschirrspüler.")))));
    function num(id) { var x = parseFloat(String(form.querySelector("#" + id).value).replace(",", ".")); return isNaN(x) ? null : x; }
    function spansOf(list) {
      var out = [], i = 0;
      while (i < list.length) { var j = i; while (j + 1 < list.length && list[j + 1].ts - list[j].ts === 3600) j++; out.push(hh(list[i].ts) + "–" + hh(list[j].ts + 3600) + " Uhr"); i = j + 1; }
      return out.length > 4 ? out.slice(0, 4).join(", ") + " …" : out.join(", ");
    }
    function chip(id, ok) { var x = form.querySelector("#" + id); x.className = "sw-chip" + (ok ? " on" : ""); x.textContent = ok == null ? "kein Messwert" : ok ? "jetzt erfüllt" : "jetzt nicht erfüllt"; }
    function drawRules() {
      var pv = num("r-pv"), pc = num("r-pc"), mode = form.querySelector('[name="r-mode"]:checked').value, isFix = mode === "fix";
      form.querySelector("#r-pvbar").style.width = Math.max(0, Math.min(100, (ueber || 0) / 11 * 100)) + "%";
      form.querySelector("#r-pvmark").style.left = Math.max(0, Math.min(100, (pv || 0) / 11 * 100)) + "%";
      form.querySelector("#r-pvtext").textContent = ueber == null ? "Noch keine Netzleistung gemessen." : ueber > 0 ? "Jetzt " + fnum(ueber, 1) + " kW Überschuss." : "Jetzt kein Überschuss, das Haus bezieht " + fnum(-ueber, 1) + " kW.";
      chip("r-pvchip", ueber == null || pv == null ? null : ueber >= pv);
      form.querySelector("#r-fix").hidden = !isFix;
      var aut = form.querySelector('[name="b-mode"]:checked').value === "autarkie";
      if (aut) isFix = false;
      form.querySelector("#r-aut").hidden = !aut; form.querySelector("#r-kost").hidden = aut;
      form.querySelector("#b-text").textContent = aut ? "So wenig Netzstrom wie möglich: Speicher, Warmwasser und Geräte folgen der Sonne. Autos laden aus dem Netz nur bis " + fnum(parseFloat(form.querySelector('[data-cfg="autarkie_min_soc"]').value) || 0) + " %."
        : "So geringe Stromkosten wie möglich: Speicher und Autos laden auch günstigen Netzstrom, wenn es sich lohnt.";
      var on = function (h) { return isFix ? pc != null && h.ct <= pc : !!plan[h.ts]; }, picked = hours.filter(on), pad = Math.max(0.5, (cMax - cMin) * 0.12), lo = cMin - pad, span = cMax + pad - lo;
      function pct(ct) { return Math.max(0, Math.min(100, (ct - lo) / span * 100)); }
      form.querySelector("#r-hours").innerHTML = hours.length ? '<div class="sw-scale"><span>Strompreis je Stunde</span><span>' + fnum(cMin, 1) + " bis " + fnum(cMax, 1) + ' ct</span></div><div class="sw-bars" role="img" aria-label="Strompreis der nächsten Stunden, Ladestunden hervorgehoben">' + hours.map(function (h) {
        return '<span class="' + (on(h) ? "on" : "") + '" title="' + hh(h.ts) + ":00 – " + fnum(h.ct, 1) + ' ct"><i style="bottom:' + pct(h.ct) + '%"></i></span>';
      }).join("") + (isFix && pc != null ? '<b style="bottom:' + pct(pc) + '%"><em>' + fnum(pc, 1) + " ct</em></b>" : "") + '</div><div class="sw-axis">' + hours.map(function (h, i) { return "<span>" + (new Date(h.ts * 1000).getHours() % 6 === 0 || i === 0 && new Date(h.ts * 1000).getHours() % 6 < 4 ? hh(h.ts) : "") + "</span>"; }).join("") + "</div>" : "";
      var t = !hours.length ? "Noch keine Strompreise vorhanden." : isFix ? (picked.length ? picked.length + " der nächsten " + hours.length + " Stunden: " + spansOf(picked) : "In den nächsten " + hours.length + " Stunden ist der Strom nie so günstig. Tiefster Preis: " + fnum(cMin, 1) + " ct.")
        : (picked.length ? "Geplant: " + spansOf(picked) : "Derzeit ist keine Ladung geplant, zum Beispiel weil kein Auto zuhause ist oder alle voll genug sind.");
      form.querySelector("#r-pctext").textContent = t;
      form.querySelector("#r-pchint").textContent = isFix ? "Gesamtpreis mit Netz, Abgaben und USt. Jetzt " + fnum(val("gesamt_ct"), 1) + " ct." : "Das Plugin rechnet aus Ladestand, Abfahrtszeit und Preisen die günstigsten Stunden aus. " + (aut ? "" : "Ohne Ladeplan gilt ersatzweise die Preisgrenze " + fnum(pc, 1) + " ct.");
      chip("r-pcchip", hours.length ? on(hours[0]) : null);
    }
    form.addEventListener("input", function (e) {
      var s = e.target.getAttribute && e.target.getAttribute("data-slide");
      if (s) form.querySelector("#" + s).value = e.target.value;
      else if (e.target.id === "r-pv" || e.target.id === "r-pc") form.querySelector('[data-slide="' + e.target.id + '"]').value = e.target.value;
      if (ladenSec.contains(e.target) || e.target.name === "b-mode") drawRules();
    });
    ladenSec.querySelectorAll("[data-pv]").forEach(function (b) { b.addEventListener("click", function () { var i = form.querySelector("#r-pv"); i.value = b.getAttribute("data-pv"); i.dispatchEvent(new Event("input", { bubbles: true })); }); });
    drawRules();

    // ---- Strompreis
    var F = STATE.einspeisung || {}, MON = ["Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
    var T = STATE.tarife || { gebiete: [] }, tab = T.abgaben || {}, tfx = T.fixkosten || {}, go_ = c.grid_override || {};
    function ovf(id, key, label, step, ph) { return field(label, '<input class="sw-input" id="' + id + '" data-ov="' + key + '" type="number" step="' + step + '" value="' + esc(nn(go_[key], "")) + '" placeholder="' + esc(ph) + '">'); }
    function pfl(id, label, step, value, hint) { return field(label, '<input class="sw-input" id="' + id + '" type="number" step="' + step + '" value="' + esc(value) + '">', hint); }
    if (has("gesamt_ct") && has("netzkosten_ct") && val("tarif_fenster") === "Standard") {
      var parts = [["Börse", val("boerse_ct")], ["Aufschlag Lieferant", nn(c.bezug_aufschlag_ct, 0)], ["Netz", val("netzkosten_ct")], ["Abgaben", val("abgaben_ct")]];
      parts.push(["USt", val("gesamt_ct") - parts.reduce(function (a, x) { return a + x[1]; }, 0)]);
      preisSec.appendChild(el(card("Dein Preis jetzt", '<div class="sw-sum">' + parts.map(function (x) { return "<div><span>" + x[0] + "</span><b>" + fnum(x[1], 2) + " ct</b></div>"; }).join("") + '<div class="t"><span>Gesamtpreis je kWh</span><b>' + fnum(val("gesamt_ct"), 2) + " ct</b></div></div>")));
    }
    preisSec.appendChild(el(card("Bezug", sw('id="f-pe"', c.price_enabled, "Börsenpreise abrufen", "EPEX Spot Österreich über aWATTar") + sw('id="g-en"', c.grid_enabled, "Netzentgelte und Abgaben einrechnen")
      + grid(field("Netzgebiet", '<select class="sw-input" id="g-area"><option value="">– Netzgebiet wählen –</option>' + (T.gebiete || []).map(function (x) { return '<option value="' + esc(x.id) + '" data-ct="' + esc(x.netznutzung_ct) + '"' + (c.grid_area === x.id ? " selected" : "") + ">" + esc(x.name) + "</option>"; }).join("") + "</select>", "Tarif laut E-Control, Stand " + esc(T.stand || "?")),
        field("Stromlieferant", '<select class="sw-input" id="f-anb"><option value="">– eigene Werte –</option>' + (T.anbieter || []).map(function (x) { return '<option value="' + esc(x.id) + '"' + (c.anbieter === x.id ? " selected" : "") + ">" + esc(x.name + " – " + x.tarif) + "</option>"; }).join("") + "</select>", '<span id="f-anbinfo"></span>'),
        nf("grundgebuehr_eur", "Grundgebühr (€ im Monat, netto)", 0.01, '<span id="f-gginfo"></span>'),
        pfl("f-ba", "Aufschlag deines Lieferanten (ct/kWh, netto)", 0.01, nn(c.bezug_aufschlag_ct, 0)))
      + '<div class="sw-btns"><button type="button" class="sw-btn" id="g-upd">Netzpreise aktualisieren</button></div>'
      + more("Leistungspreis und Niedertarif", sw('id="g-snap"', c.grid_snap, "Zeitabhängigen Netz-Niedertarif berücksichtigen", "Sommer 10–16 Uhr, ab Oktober 2027 Winter 23–5 Uhr") + cb("spitze_planen", "Viertelstundenspitze klein halten", "Verteilt Autos, Speicher, Warmwasser und Geräte so, dass sie nicht gleichzeitig laufen. Gilt noch kein Leistungspreis, rechnet die Planung mit dem nächsten bekannten.") + cb("power_tariff", "Abrechnung nach gemessener Leistung", "Nur einschalten, wenn schon heute ein Leistungspreis (€ je kW) auf deiner Netzrechnung steht. Das neue Netzentgelt ab 2027 bzw. 2028 gilt automatisch.") + grid(nf("power_price_eur", "Leistungspreis (€ je kW und Monat, netto)", 0.01, "Leer = Wert des Netzgebiets.", "Gebiet")))
      + more("Einzelne Werte von Hand", '<p class="sw-muted">Leere Felder übernehmen die Werte des Netzgebiets. Bitte mit deiner Netzabrechnung abgleichen.</p>' + grid(
        ovf("g-nn", "netznutzung_ct", "Netznutzung (ct/kWh, netto)", 0.01, area ? area.netznutzung_ct : "Gebiet"), ovf("g-nv", "netzverlust_ct", "Netzverlust (ct/kWh)", 0.01, nn(T.netzverlust_default_ct, 0.5)), ovf("g-ea", "elektrizitaetsabgabe_ct", "Elektrizitätsabgabe (ct/kWh)", 0.01, nn(tab.elektrizitaetsabgabe_ct, 0)),
        ovf("g-of", "oekostrom_foerderbeitrag_ct", "Ökostrom-Förderbeitrag (ct/kWh)", 0.001, nn(tab.oekostrom_foerderbeitrag_ct, 0)), ovf("g-ga", "gebrauchsabgabe_ct", "Gebrauchsabgabe (ct/kWh)", 0.01, nn(tab.gebrauchsabgabe_ct, 0)), ovf("g-me", "messentgelt_monat_eur", "Messentgelt (€/Monat)", 0.01, nn(tfx.messentgelt_monat_eur, 0)),
        ovf("g-gp", "grundpauschale_jahr_eur", "Grundpauschale (€/Jahr)", 0.01, nn(tfx.grundpauschale_jahr_eur, 0)), ovf("g-op", "oekostrompauschale_jahr_eur", "Ökostrompauschale (€/Jahr)", 0.01, nn(tfx.oekostrompauschale_jahr_eur, 0)), pfl("f-bm", "USt (%)", 0.1, nn(c.bezug_mwst_pct, 20)))))));
    preisSec.appendChild(el(card("Lieferung", grid(field("Einspeisetarif", '<select class="sw-input" id="f-lt">' + [["", "Börsenpreis je Stunde, eigene Werte"], ["rmw", "Referenzmarktwert der E-Control, eigene Werte"], ["fix", "Fixpreis"]].concat((F.tarife || []).map(function (x) { return [x.id, x.name]; })).map(function (x) { return '<option value="' + esc(x[0]) + '"' + ((c.einspeisetarif || "") === x[0] ? " selected" : "") + ">" + esc(x[1]) + "</option>"; }).join("") + "</select>", '<span id="f-ltinfo"></span>'),
      '<div data-lt="fix">' + pfl("f-lx", "Fixpreis (ct/kWh)", 0.01, nn(c.lieferung_fix_ct, 0) || "", "Laut deinem Einspeisevertrag.") + '</div><div data-lt="own">' + pfl("f-la", "Auf-/Abschlag (ct/kWh)", 0.01, nn(c.lieferung_aufschlag_ct, 0), "Abschlag mit Minus, z. B. Vermarktungsentgelt.") + '</div><div data-lt="own">' + pfl("f-lf", "Anteil (Faktor)", 0.01, nn(c.lieferung_faktor, 1), "1 = voller Börsenpreis bzw. Referenzmarktwert.") + "</div>",
      nf("lieferung_grund_eur", "Grundgebühr (€ im Monat)", 0.01, "Wird vom Erlös abgezogen."))
      + more("Monatspreise ÖMAG und Referenzmarktwert", '<div class="sw-tablewrap"><table><tbody><tr><td></td><td class="n">ÖMAG-Marktpreis</td><td class="n">Referenzmarktwert PV</td></tr>' + (F.monate || []).slice().reverse().map(function (m) {
          function z(x, fix) { return '<td class="n">' + (x == null ? "–" : (fix ? "" : "ca. ") + fnum(x, 2) + " ct") + "</td>"; }
          return "<tr><td>" + MON[Number(m.monat.slice(5)) - 1] + " " + m.monat.slice(0, 4) + "</td>" + z(m.oemag, m.oemag_fix) + z(m.rmw, m.rmw_fix) + "</tr>";
        }).join("") + '</tbody></table></div><p class="sw-muted">Quellen: OeMAG und E-Control. Neue Werte holt das Plugin am Monatsanfang selbst; „ca.“ ist aus den Börsenpreisen geschätzt.' + (F.fehler ? ' <span class="sw-err">Letzter Abruf: ' + esc(F.fehler) + "</span>" : "") + "</p>"))));
    preisSec.appendChild(el(card("Abrechnung", grid(field("Abrechnungsjahr beginnt im", '<select class="sw-input" id="f-rm">' + MON.map(function (m, i) { return '<option value="' + (i + 1) + '"' + (c.rechnung_monat_start === i + 1 ? " selected" : "") + ">" + m + "</option>"; }).join("") + "</select>", "Steht auf deiner Jahresabrechnung."),
      nf("rechnung_bezug_kwh", "Netzbezug im Jahr (kWh)", 1, "Laut letzter Abrechnung; macht die Hochrechnung genauer.", "geschätzt"), nf("rechnung_lieferung_kwh", "Einspeisung im Jahr (kWh)", 1, "", "geschätzt")))));
    function supplier(fill) {
      var x = (T.anbieter || []).filter(function (a) { return a.id === form.querySelector("#f-anb").value; })[0], gg = form.querySelector('[data-cfg="grundgebuehr_eur"]');
      if (x && fill) { gg.value = x.grund_eur; if (x.aufschlag_ct != null) form.querySelector("#f-ba").value = x.aufschlag_ct; }
      form.querySelector("#f-anbinfo").textContent = x ? [x.aufschlag_ct == null ? "Aufschlag bitte vom Tarifblatt eintragen." : "", x.hinweis || "", "Stand " + datum(T.anbieter_stand) + ", bitte mit deinem Vertrag vergleichen."].filter(Boolean).join(" ") : "Auswahl trägt Grundgebühr und Aufschlag ein.";
      var g = parseFloat(String(gg.value).replace(",", "."));
      form.querySelector("#f-gginfo").textContent = g ? fnum(g * (1 + nn(c.bezug_mwst_pct, 20) / 100), 2) + " € mit USt" : "Steht auf dem Tarifblatt.";
    }
    form.querySelector("#f-anb").addEventListener("change", function () { supplier(true); });
    form.querySelector('[data-cfg="grundgebuehr_eur"]').addEventListener("input", function () { supplier(false); });
    supplier(false);
    var ltOld;
    function feedin(fill) {
      var id = form.querySelector("#f-lt").value, x = (F.tarife || []).filter(function (a) { return a.id === id; })[0];
      if (fill) {
        var ge = form.querySelector('[data-cfg="lieferung_grund_eur"]');
        if (x || (ltOld && Number(ge.value) === ltOld.grund_eur)) ge.value = x ? x.grund_eur : 0;     // eigene Grundgebühr bleibt stehen
      }
      ltOld = x;
      form.querySelectorAll("[data-lt]").forEach(function (d) { d.hidden = d.getAttribute("data-lt") === "fix" ? id !== "fix" : !(id === "" || id === "rmw"); });
      form.querySelector("#f-ltinfo").textContent = x ? [x.hinweis, "Stand " + datum(F.stand) + ", bitte mit deinem Vertrag vergleichen."].filter(Boolean).join(" ") : { "": "Jede Stunde zum Börsenpreis.", rmw: "Rechenwert der E-Control. Abnehmer zahlen meist weniger: Trage den Abschlag ein. Lieferst du an die ÖMAG, wähle „OeMAG Marktpreis“.", fix: "Das ganze Jahr derselbe Preis." }[id];
    }
    form.querySelector("#f-lt").addEventListener("change", function () { feedin(true); });
    feedin(false);
    function zsel(i, key) { var o = ""; for (var h = i; h <= 20 + i; h++) o += "<option" + (Number(c[key]) === h ? " selected" : "") + ' value="' + h + '">' + (h < 10 ? "0" : "") + h + ":00</option>"; return field("Zone " + (i + 1) + " ab", '<select class="sw-input" id="f-z' + (i + 1) + '">' + o + "</select>"); }
    preisSec.appendChild(el(card("Preiszonen", '<p class="sw-muted">Teilt jeden Tag in vier Zeitfenster und zeigt je Fenster die Empfehlung.</p>' + field("Einteilung", '<select class="sw-input" id="f-zm"><option value="auto">Automatisch nach dem Preisverlauf</option><option value="fix"' + (c.zonen_modus === "fix" ? " selected" : "") + '>Feste Uhrzeiten</option></select>') + '<div id="f-zfix">' + grid(zsel(1, "zone2_ab"), zsel(2, "zone3_ab"), zsel(3, "zone4_ab")) + '<p class="sw-muted">Zone 1 beginnt um 00:00, Zone 4 endet um 24:00.</p></div>')));
    function zm() { form.querySelector("#f-zfix").hidden = form.querySelector("#f-zm").value !== "fix"; }
    preisSec.querySelector("#f-zm").addEventListener("change", zm);
    preisSec.querySelector("#f-zfix").hidden = c.zonen_modus !== "fix";
    var base = { ba: nn(c.bezug_aufschlag_ct, 0), bm: nn(c.bezug_mwst_pct, 20), lf: nn(c.lieferung_faktor, 1), la: nn(c.lieferung_aufschlag_ct, 0), lx: nn(c.lieferung_fix_ct, 0) || "–" };
    preisSec.appendChild(el(card("", more("Tarif-Zeitfenster" + ((c.price_windows || []).length ? " (" + c.price_windows.length + ")" : " (optional)"), '<p class="sw-muted">Eigene Auf- und Abschläge zu bestimmten Zeiten, z. B. 22:00 bis 06:00. Leere Felder übernehmen die Werte von oben, das erste passende Fenster gilt. Bei Einspeisetarifen aus der Liste ändern Fenster nur den Bezug.</p><div id="pw-list"></div><button type="button" class="sw-btn" id="pw-add">+ Zeitfenster hinzufügen</button>'))));
    var pwList = preisSec.querySelector("#pw-list");
    function pwRow(w) {
      function i(cls, label, value, ph, num) { return field(label, '<input class="sw-input ' + cls + '"' + (num ? ' type="number" step="0.01"' : "") + ' value="' + esc(nn(value, "")) + '" placeholder="' + esc(ph) + '">'); }
      var row = el('<div class="sw-pwrow">' + i("pw-name", "Name", w.name, "z. B. Nacht") + i("pw-from", "Von", w.from, "22:00") + i("pw-to", "Bis", w.to, "06:00")
        + i("pw-ba", "Bezug Aufschlag (ct)", w.bezug_aufschlag_ct, base.ba, 1) + i("pw-bm", "USt (%)", w.bezug_mwst_pct, base.bm, 1) + i("pw-lf", "Lieferung Faktor", w.lieferung_faktor, base.lf, 1) + i("pw-la", "Lieferung Aufschlag (ct)", w.lieferung_aufschlag_ct, base.la, 1) + i("pw-lx", "Lieferung Fixpreis (ct)", w.lieferung_fix_ct, base.lx, 1)
        + '<button type="button" class="sw-btn pw-del">Entfernen</button></div>');
      row.querySelector(".pw-del").addEventListener("click", function () { row.remove(); mark(); });
      pwList.appendChild(row);
    }
    (c.price_windows || []).forEach(pwRow);
    preisSec.querySelector("#pw-add").addEventListener("click", function () { pwRow({}); mark(); });
    preisSec.querySelector("#g-area").addEventListener("change", function (e) { var o = e.target.options[e.target.selectedIndex]; preisSec.querySelector("#g-nn").placeholder = o.getAttribute("data-ct") || "Gebiet"; });
    preisSec.querySelector("#g-upd").addEventListener("click", updateTarife);

    // ---- Prognose, MQTT
    progSec.appendChild(el(card("", cb("consumption_enabled", "Hausverbrauch vorhersagen", "aus Historie, Außentemperatur, Anwesenheit und Autos" + (cs.days ? "; " + cs.days + " Tage vorhanden" : "")) + cb("advisor_enabled", "Handlungsempfehlungen berechnen", "auch die Werte für Energiemanager und Lastmanager")
      + '<p class="sw-muted">Bisherige Außentemperatur: GeoSphere Austria, Station der Landeshauptstadt zu deinem Netzgebiet. Vorhersage: Plugin Weather4Lox.</p>')));
    mqttSec.appendChild(el(card("", sw('id="f-mqtt"', c.mqtt_enabled, "Werte an das LoxBerry-MQTT-Gateway senden") + grid(field("MQTT-Topic", '<input class="sw-input" id="f-topic" value="' + esc(c.topic) + '">', "Themen heißen dann z. B. <code>" + esc(c.topic) + "/pv_prognose_heute_kwh</code>.")))));

    // ---- UDP: Ziel, Port, Werte
    var U = STATE.udp, ownIp = !U.ms[c.udp_ms], uKeys = c.udp_keys || U.empfohlen, uAll = STATE.meta.filter(function (m) { return m.num; });
    function uBox(title, list, open) {
      return '<details class="sw-more"' + (open ? " open" : "") + "><summary>" + title + ' <span class="sw-muted" data-ucount></span></summary><div class="sw-ulist">' + list.map(function (m) {
        return '<label><input type="checkbox" data-udp="' + esc(m.key) + '"' + (uKeys.indexOf(m.key) >= 0 ? " checked" : "") + "><span>" + esc(m.label) + '<small class="sw-muted">' + esc(m.key) + "</small></span></label>";
      }).join("") + "</div></details>";
    }
    udpSec.appendChild(el(card("", sw('id="u-en"', c.udp_enabled, "Werte per UDP an den Miniserver senden", "direkt, ohne MQTT-Gateway") + grid(
      field("Miniserver", '<select class="sw-input" id="u-ms">' + Object.keys(U.ms).map(function (n) { return '<option value="' + esc(n) + '"' + (c.udp_ms === n ? " selected" : "") + ">" + esc(U.ms[n].name) + "</option>"; }).join("") + '<option value="__ip"' + (ownIp ? " selected" : "") + ">andere Adresse</option></select>"),
      '<div id="u-ipwrap"' + (ownIp ? "" : " hidden") + ">" + field("Adresse", '<input class="sw-input" id="u-ip" placeholder="192.168.1.20" value="' + esc(ownIp ? c.udp_ms : "") + '">') + "</div>",
      field("Port", '<input class="sw-input" id="u-port" type="number" min="1" max="65535" value="' + (c.udp_port || "") + '">'),
      field("Kennung", '<input class="sw-input" id="u-pre" maxlength="20" value="' + esc(c.udp_prefix) + '">', "Steht vor jedem Wert, z. B. <code>" + esc(c.udp_prefix) + " pv_w=1200</code>."))
      + '<div id="u-check" aria-live="polite"></div>' + sw('id="u-fast"', c.udp_fast, "Leistungswerte bei Änderung sofort senden", "Prüft alle 10 Sekunden. Ausgeschaltet kommen sie wie Pläne und Preise alle 5 Minuten."))));
    udpSec.appendChild(el(card("Welche Werte?", '<div class="sw-btns"><button type="button" class="sw-btn" data-uset="gut">Empfohlene</button><button type="button" class="sw-btn" data-uset="alle">Alle</button><button type="button" class="sw-btn" data-uset="">Keine</button></div>'
      + uBox("Energiefluss, sofort bei Änderung", uAll.filter(function (m) { return U.schnell.indexOf(m.key) >= 0; }), true)
      + uBox("Steuerung und Preise", uAll.filter(function (m) { return U.schnell.indexOf(m.key) < 0 && U.empfohlen.indexOf(m.key) >= 0; }), false)
      + uBox("Weitere Werte", uAll.filter(function (m) { return U.schnell.indexOf(m.key) < 0 && U.empfohlen.indexOf(m.key) < 0; }), false))));
    udpSec.appendChild(el(card("Vorlage für Loxone Config", '<p class="sw-muted">Enthält genau die gespeicherte Auswahl. Nach einer Änderung an Port, Kennung oder Werten speichern und neu importieren.</p><div class="sw-btns"><a class="sw-btn sw-big" id="u-tpl" href="ajax.php?action=template&kind=udp">Vorlage herunterladen</a><button type="button" class="sw-btn" id="u-all">Alle Werte jetzt senden</button></div>'
      + (c.udp_enabled && U.sent ? '<p class="sw-muted">Zuletzt gesendet: ' + ago(U.sent, STATE.now) + ".</p>" : ""))));
    udpSec.appendChild(el(card("Belegte Ports", '<div id="u-known" class="sw-muted">Prüfe …</div>')));
    function uMs() { var s = udpSec.querySelector("#u-ms").value; return s === "__ip" ? udpSec.querySelector("#u-ip").value.trim() : s; }
    function uSel() {        // null = Empfehlung, wächst mit neuen Versionen mit; nicht angezeigte Werte bleiben erhalten
      var on = {}, seen = {};
      udpSec.querySelectorAll("[data-udp]").forEach(function (x) { var k = x.getAttribute("data-udp"); seen[k] = 1; if (x.checked) on[k] = 1; });
      if (Object.keys(seen).every(function (k) { return !!on[k] === (U.empfohlen.indexOf(k) >= 0); })) return null;
      return Object.keys(on).concat((c.udp_keys || []).filter(function (k) { return !seen[k]; }));
    }
    function uCount() { udpSec.querySelectorAll("details").forEach(function (d) { var b = d.querySelectorAll("[data-udp]"); d.querySelector("[data-ucount]").textContent = [].filter.call(b, function (x) { return x.checked; }).length + " von " + b.length; }); }
    var uNames = {}; Object.keys(U.ms).forEach(function (n) { uNames[U.ms[n].ip] = U.ms[n].name; });
    var uSeq = 0, uTimer = 0, uFree = 0;
    function uCheck(refresh) {
      var my = ++uSeq, box = udpSec.querySelector("#u-check"), port = udpSec.querySelector("#u-port");
      api("udp_check", { port: Number(port.value) || 0, ms: uMs(), refresh: refresh === true ? 1 : 0 }).then(function (j) {
        if (my !== uSeq) return;
        uFree = j.suggest;
        var take = ' <button type="button" class="sw-btn" data-ufree>Freien Port ' + esc(j.suggest) + " übernehmen</button>";
        if (!j.port) box.innerHTML = '<p class="sw-uport">Noch kein Port gewählt.' + take + "</p>";
        else if (j.conflicts.length) box.innerHTML = '<p class="sw-uport bad"><b>Port ' + j.port + " wird schon verwendet:</b> " + j.conflicts.map(function (k) { return esc(k.source + ", " + k.what); }).join("; ") + ". Senden beide, vermischen sich die Werte." + take + "</p>";
        else box.innerHTML = '<p class="sw-uport ok"><b>Port ' + j.port + " ist frei</b>, laut LoxBerry und Loxone-Projekt." + (j.loxone_input.length ? " Der passende Eingang ist in Loxone schon angelegt." : "") + (j.ip ? "" : ' <span class="sw-err">Die Adresse ist nicht erreichbar.</span>') + "</p>";
        udpSec.querySelector("#u-known").innerHTML = "<ul>" + j.projekte.map(function (p) {
          var d = /_(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)/.exec(p.datei);
          return "<li>" + esc(p.name) + ": " + (d ? "Projekt vom " + d[3] + "." + d[2] + "." + d[1] + ", " + d[4] + ":" + d[5] + " Uhr mit " + p.ein + " UDP-Eingängen ausgelesen." : "") + (p.error ? ' <span class="sw-err">' + esc(p.error) + "</span>" : "") + "</li>";
        }).join("") + '</ul><div class="sw-btns"><button type="button" class="sw-btn" data-uread>Vom Miniserver neu auslesen</button></div><div class="sw-tablewrap"><table><thead><tr><th class="n">Port</th><th>Verwendet von</th><th>Ziel</th></tr></thead><tbody>' + j.known.map(function (k) {
          return "<tr" + (k.port === j.port ? ' class="sw-now"' : "") + '><td class="n">' + k.port + "</td><td>" + esc(k.source) + '<small class="sw-muted sw-block">' + esc(k.what) + "</small></td><td>" + (k.side === "loxberry" ? "LoxBerry" : k.side === "ref" ? "nur Verweis" : esc((k.side === "miniserver" && uNames[k.ms]) || k.ms || "Miniserver")) + "</td></tr>";
        }).join("") + "</tbody></table></div><p>Quellen: das auf dem Miniserver gespeicherte Loxone-Projekt, Loxone-Standardports, MQTT-Gateway, Shelly Manager und die Einstellungen der anderen Plugins. Geräte, die ohne Eingang in Loxone senden, sind nicht erkennbar.</p>";
      }).catch(function (e) { if (my === uSeq) box.innerHTML = '<p class="sw-err">' + esc(e.message) + "</p>"; });
    }
    udpSec.addEventListener("input", function (e) {
      if (e.target.hasAttribute("data-udp")) uCount();
      if (["u-port", "u-ip", "u-ms"].indexOf(e.target.id) < 0) return;
      udpSec.querySelector("#u-ipwrap").hidden = udpSec.querySelector("#u-ms").value !== "__ip";
      clearTimeout(uTimer); uTimer = setTimeout(uCheck, 400);
    });
    udpSec.addEventListener("click", function (e) {
      if (e.target.hasAttribute("data-ufree")) { udpSec.querySelector("#u-port").value = uFree; mark(); uCheck(); }
      if (e.target.hasAttribute("data-uread")) { e.target.disabled = true; uCheck(true); }
      if (e.target.hasAttribute("data-uset")) {
        var how = e.target.getAttribute("data-uset");
        udpSec.querySelectorAll("[data-udp]").forEach(function (x) { x.checked = how === "alle" || (how === "gut" && U.empfohlen.indexOf(x.getAttribute("data-udp")) >= 0); });
        uCount(); mark();
      }
      if (e.target.id === "u-tpl" && (!c.udp_port || !bar.hidden)) { e.preventDefault(); toast("Bitte zuerst speichern, dann die Vorlage herunterladen.", true); }
      if (e.target.id === "u-all") {
        if (!bar.hidden) { toast("Bitte zuerst speichern.", true); return; }
        e.target.disabled = true;
        api("udp_all").then(function (d) { toast(d.count + " Werte an Port " + d.port + " gesendet"); }, function (x) { toast(x.message, true); }).then(function () { e.target.disabled = false; });
      }
    });
    uCount(); uCheck();

    // ---- Messwert-Zeilen beleben
    form.querySelectorAll(".sw-src").forEach(function (r) {
      var parts = ((c.quellen || {})[r.getAttribute("data-src")] || {}).teile || [];
      if (parts.length) parts.forEach(function (p) { addPart(r, p); }); else addPart(r);
      sync(r);
      r.addEventListener("change", function () { sync(r); });
      r.querySelector("[data-edit]").addEventListener("click", function (e) { var x = r.querySelector(".sw-edit"); x.hidden = !x.hidden; e.target.textContent = x.hidden ? "Ändern" : "Fertig"; e.target.setAttribute("aria-expanded", String(!x.hidden)); });
      var add = r.querySelector("[data-add]");
      if (add) add.addEventListener("click", function () { addPart(r); mark(); });
    });
    form.querySelectorAll("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () { var t = b.getAttribute("data-copy"); (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { toast("Kopiert"); }, function () { window.prompt("Adresse kopieren:", t); }); });
    });
    form.querySelector("#sw-struct").addEventListener("click", function (e) { e.target.disabled = true; fetchStructure(true).then(function () { toast("Struktur gelesen"); }, function (x) { toast(x.message, true); }).then(function () { e.target.disabled = false; }); });
    form.querySelector("#sw-suggest").addEventListener("click", function () {
      var v = STRUCT.vorschlag, keys = Object.keys(v).filter(function (k) {      // eine eigene Auswahl bleibt
        var r = form.querySelector('[data-src="' + k + '"]');
        return !(r.querySelector('[data-q="typ"]').value === "baustein" && r.querySelector(".sw-part").getAttribute("data-uuid"));
      });
      if (!keys.length) { toast("Alle passenden Bausteine sind schon übernommen."); return; }
      keys.forEach(function (k) { useBlock(form.querySelector('[data-src="' + k + '"]'), { ms: v[k].ms, uuid: v[k].u, aus: v[k].aus }, (v[k].teile || []).slice(1).map(function (p) { return { ms: p.ms, uuid: p.u, aus: p.aus }; })); });
      form.querySelector("#sw-found").innerHTML = keys.map(function (k) {
        var q = src.filter(function (x) { return x.key === k; })[0];
        return "<li><span>" + esc((DEV[q.geraet] || [q.geraet])[0] + ": " + q.label) + "</span><b>" + esc(form.querySelector('[data-src="' + k + '"] .sw-from').textContent) + "</b></li>";
      }).join("");
      mark(); toast(keys.length + " Bausteine übernommen. Bitte prüfen und speichern.");
    });
    // Einstellungen, deren Wert der Miniserver kennt
    api("hints").then(function (d) {
      var box = form.querySelector("#sw-hints"), list = d.werte.filter(function (w) { return form.querySelector('[data-cfg="' + w.key + '"]'); });
      if (!list.length) return;
      function show(x, u) { return x ? fnum(x, x % 1 ? 1 : 0) + (u ? " " + u : "") : "leer"; }
      box.querySelector("ul").innerHTML = list.map(function (w) { return "<li><span>" + esc(w.label) + '<small class="sw-muted sw-block">' + esc(w.grund) + "</small></span><b>" + esc(show(w.alt, w.einheit) + " → " + show(w.neu, w.einheit)) + "</b></li>"; }).join("");
      box.hidden = false;
      box.querySelector("#sw-usehints").addEventListener("click", function (e) {
        list.forEach(function (w) { form.querySelector('[data-cfg="' + w.key + '"]').value = w.neu; });
        e.target.disabled = true; mark(); toast(list.length + (list.length === 1 ? " Wert" : " Werte") + " übernommen. Bitte prüfen und speichern.");
      });
    }).catch(function () { });          // ohne Miniserver keine Vorschläge
    // ---- Gerätesuche
    function showDevices(d) {
      DEVS = d;
      var used = [].slice.call(form.querySelectorAll('.sw-src')).map(function (r) { return r.querySelector('[data-q="typ"]').value === "http" ? r.querySelector('[data-q="adresse"]').value : ""; }).join(" ") + " ";
      form.querySelector("#sw-scaninfo").textContent = d.ts ? d.geraete.length + " Geräte gefunden, gesucht " + ago(d.ts, Date.now() / 1000) + "." : "";
      form.querySelector("#sw-devs").innerHTML = [true, false].map(function (useful) {
       var part = d.geraete.map(function (g, i) {
        if (useful !== (g.werte.length > 0)) return "";
        return '<details class="sw-found1"' + (d.geraete.length < 4 ? " open" : "") + "><summary><b>" + esc(g.name || g.art) + '</b><span class="sw-muted">' + esc([g.art, g.modell, g.ip].filter(Boolean).join(" · ")) + "</span>" + (used.indexOf("//" + g.ip + "/") >= 0 ? '<span class="sw-chip on">in Verwendung</span>' : "") + "</summary>"
          + (g.hinweis ? '<p class="sw-muted">' + esc(g.hinweis) + "</p>" : "") + (g.werte.length || g.hinweis ? "" : '<p class="sw-muted">Liefert keine passenden Messwerte.</p>')
          + g.werte.map(function (w, j) {
            return '<div class="sw-val"><span>' + esc(w.n) + "</span><b>" + fnum(w.v, w.e === "kW" ? 2 : w.e === "°C" ? 1 : 0) + " " + esc(w.e) + '</b><select class="sw-input" data-take="' + i + "/" + j + '" aria-label="' + esc(w.n) + ' übernehmen als"><option value="">Übernehmen als …</option>' + w.passt.map(function (k) {
              var q = src.filter(function (x) { return x.key === k; })[0]; return q ? '<option value="' + k + '">' + esc(DEV[q.geraet][0] + ": " + q.label) + "</option>" : "";
            }).join("") + "</select></div>";
          }).join("") + "</details>";
       }).join("");
       return part && !useful ? '<details class="sw-more"><summary>Geräte ohne passende Messwerte</summary>' + part + "</details>" : part;
      }).join("");
    }
    function search(host) {
      var bs = [form.querySelector("#sw-scan"), form.querySelector("#sw-scan1")], info = form.querySelector("#sw-scaninfo");
      bs.forEach(function (b) { b.disabled = true; });
      info.innerHTML = '<span class="sw-busy"></span> ' + (host ? "Prüfe " + esc(host) + " …" : "Suche im Heimnetz …");
      api("devices", { scan: 1, host: host || "" }).then(showDevices).catch(function (e) { info.innerHTML = '<span class="sw-err">' + esc(e.message) + "</span>"; })
        .then(function () { bs.forEach(function (b) { b.disabled = false; }); });
    }
    form.querySelector("#sw-scan").addEventListener("click", function () { search(""); });
    form.querySelector("#sw-scan1").addEventListener("click", function () { var h = form.querySelector("#sw-host").value.trim(); if (h) search(h); else toast("Bitte eine Adresse eingeben", true); });
    form.querySelector("#sw-devs").addEventListener("change", function (e) {
      var t = e.target.getAttribute("data-take"), key = e.target.value;
      if (!t || !key) return;
      var p = t.split("/"), w = DEVS.geraete[p[0]].werte[p[1]], r = form.querySelector('[data-src="' + key + '"]');
      function set(k, v) { r.querySelector('[data-q="' + k + '"]').value = v; }
      set("typ", "http"); set("adresse", w.adresse); set("feld", w.feld); set("faktor", w.faktor === 1 ? "" : String(w.faktor));
      r.querySelector("[data-name]").setAttribute("data-name", DEVS.geraete[p[0]].name || "");
      sync(r); mark(); toast("Übernommen. Bitte speichern.");
    });
    ["#sw-host", "#sw-devs"].forEach(function (id) { form.querySelector(id).addEventListener("input", function (e) { e.stopPropagation(); }); });      // ändert noch keine Einstellung
    if (DEVS) showDevices(DEVS); else api("devices").then(showDevices).catch(function () {});

    if (STRUCT) setStructure(STRUCT); else fetchStructure(false).catch(function () {});

    var frag = document.createDocumentFragment();
    frag.appendChild(form);
    var bar = el('<div class="sw-savebar" hidden><span>Änderungen noch nicht gespeichert.</span><button type="button" class="sw-btn sw-big" id="f-save">Speichern</button></div>');
    frag.appendChild(bar);
    function mark() { bar.hidden = false; }
    form.addEventListener("input", mark);
    go(SECT);

    bar.querySelector("#f-save").addEventListener("click", function (e) {
      function on(id) { return form.querySelector("#" + id).checked; }
      function n(id, d) { var x = num(id); return x == null ? d : x; }
      var cfg = {
        udp_enabled: on("u-en"), udp_fast: on("u-fast"), udp_ms: uMs(), udp_port: form.querySelector("#u-port").value, udp_prefix: form.querySelector("#u-pre").value.trim(), udp_keys: uSel(),
        mqtt_enabled: on("f-mqtt"), topic: form.querySelector("#f-topic").value.trim(), price_enabled: on("f-pe"),
        bezug_aufschlag_ct: n("f-ba", 0), bezug_mwst_pct: n("f-bm", 20), lieferung_faktor: n("f-lf", 1), lieferung_aufschlag_ct: n("f-la", 0), einspeisetarif: form.querySelector("#f-lt").value, zonen_modus: form.querySelector("#f-zm").value, zone2_ab: n("f-z2", 6), zone3_ab: n("f-z3", 10), zone4_ab: n("f-z4", 17), lieferung_fix_ct: n("f-lx", 0),
        grid_enabled: on("g-en"), grid_snap: on("g-snap"), grid_area: form.querySelector("#g-area").value, grid_override: {}, price_windows: [], quellen: {},
        recommend_enabled: on("r-en"), betriebsmodus: form.querySelector('[name="b-mode"]:checked').value, anbieter: form.querySelector("#f-anb").value, rechnung_monat_start: Number(form.querySelector("#f-rm").value), recommend_price_mode: form.querySelector('[name="r-mode"]:checked').value, recommend_price_ct: n("r-pc", 20), recommend_pv_surplus_w: Math.round(n("r-pv", 1.4) * 1000)
      };
      form.querySelectorAll("[data-ov]").forEach(function (x) { var v = parseFloat(x.value.replace(",", ".")); if (!isNaN(v)) cfg.grid_override[x.getAttribute("data-ov")] = v; });
      pwList.querySelectorAll(".sw-pwrow").forEach(function (row) {
        function g(sel) { return row.querySelector(sel).value.trim(); }
        var w = { from: g(".pw-from"), to: g(".pw-to") };
        if (g(".pw-name")) w.name = g(".pw-name");
        [[".pw-ba", "bezug_aufschlag_ct"], [".pw-bm", "bezug_mwst_pct"], [".pw-lf", "lieferung_faktor"], [".pw-la", "lieferung_aufschlag_ct"], [".pw-lx", "lieferung_fix_ct"]].forEach(function (x) { var v = parseFloat(g(x[0]).replace(",", ".")); if (!isNaN(v)) w[x[1]] = v; });
        if (w.from || w.to) cfg.price_windows.push(w);
      });
      form.querySelectorAll("[data-cfg]").forEach(function (x) { cfg[x.getAttribute("data-cfg")] = x.type === "checkbox" ? x.checked : (x.type === "number" ? (x.value.trim() || 0) : x.value.trim()); });
      form.querySelectorAll(".sw-src").forEach(function (r) {
        var q = { name: r.querySelector("[data-name]").getAttribute("data-name") }; r.querySelectorAll("[data-q]").forEach(function (x) { q[x.getAttribute("data-q")] = x.value.trim(); });
        q.teile = [];
        r.querySelectorAll(".sw-part").forEach(function (p) {
          if (p.getAttribute("data-uuid")) q.teile.push({ ms: p.getAttribute("data-ms"), uuid: p.getAttribute("data-uuid"), aus: p.querySelector("[data-p=aus]").value, name: p.querySelector("[data-p=name]").value });
        });
        cfg.quellen[r.getAttribute("data-src")] = q;
      });
      e.target.disabled = true;
      api("save", { config: cfg }).then(function () { toast("Gespeichert"); return load(); })
        .catch(function (err) { toast(err.message, true); e.target.disabled = false; });
    });
    return frag;
  }

  // -------------------------------------------------------------- Loxone & App
  function loxone() {
    function figs2(list) { return '<div class="sw-figs">' + list.map(function (x) { return has(x[1]) ? '<div class="sw-fig"><span class="sw-muted">' + x[0] + "</span><b>" + fnum(val(x[1]), 1) + " kW</b></div>" : ""; }).join("") + "</div>"; }
    var key = STATE.config.key || "";
    var pageUrl = API_BASE + "?key=" + encodeURIComponent(key) + "&page=1";
    var valUrl = API_BASE + "?key=" + encodeURIComponent(key);
    var frag = document.createDocumentFragment();

    frag.appendChild(el('<div class="sw-card"><h3>Übersicht in der Loxone-App</h3>'
      + "<p>Diese Seite bindest du als <b>Weblink/Webseite</b> in der App ein:</p>"
      + '<div class="sw-link"><code>' + esc(pageUrl) + '</code><button class="sw-btn" data-copy="' + esc(pageUrl) + '">Kopieren</button>'
      + '<a class="sw-btn" href="' + esc(pageUrl) + '" target="_blank" rel="noopener">Öffnen</a></div>'
      + '<p class="sw-muted">Der Schlüssel in der Adresse schützt die Seite. Teile ihn nicht öffentlich.</p></div>'));

    frag.appendChild(el('<div class="sw-card"><h3>Werte als Virtuelle Eingänge</h3>'
      + "<p>Lädt die Vorlage für Loxone Config herunter. Alle Zahlenwerte (Prognose, Wetter, Energiefluss) kommen als Eingänge an.</p>"
      + '<div class="sw-btns"><a class="sw-btn sw-big" href="ajax.php?action=template&kind=http">Virtueller HTTP-Eingang</a>'
      + '<a class="sw-btn" href="ajax.php?action=template&kind=mqtt">Virtueller UDP-Eingang (MQTT-Gateway)</a>'
      + (STATE.config.udp_enabled ? '<a class="sw-btn" href="ajax.php?action=template&kind=udp">Virtueller UDP-Eingang (direkt)</a>' : "") + '</div>'
      + '<div class="sw-link"><code>' + esc(valUrl) + '</code><button class="sw-btn" data-copy="' + esc(valUrl) + '">Kopieren</button></div>'
      + '<p class="sw-muted">Der HTTP-Eingang fragt diese Adresse alle 5 Minuten ab. Der Weg über das MQTT-Gateway braucht eingeschaltetes MQTT. Direktes UDP liefert Leistungswerte am schnellsten; Port und Werte wählst du in den Einstellungen unter „UDP“.</p></div>'));

    frag.appendChild(el('<div class="sw-card"><h3>Überschuss an den Energiemanager, Bezug an den Lastmanager</h3>'
      + "<p>Diese Werte der Vorlage passen direkt an die Parameter der Loxone-Bausteine. Ohne aktuelle Daten stehen sie auf Normalbetrieb.</p>"
      + '<div class="sw-tablewrap"><table><tbody>' + [["em_offset_kw", "Energiemanager „O“", "erlaubter Netzbezug, wenn Strom für Autos oder Warmwasser günstig ist, sonst 0"],
          ["em_min_soc_proz", "Energiemanager „MinSoc“", "hält oder füllt den Speicher, wenn es sich lohnt"], ["em_max_speicher_kw", "Energiemanager „MaxSpwr“", "Ladeleistung des Speichers"],
          ["lm_max_kw", "Lastmanager „MaxP“", "Bezugsgrenze, bei Leistungspreis oder in teuren Stunden niedriger"], ["ww_heizen_jetzt", "Warmwasserbereitung", "1 = jetzt aufheizen (z. B. auf ww_solltemp)"],
          ["heiz_anhebung_k", "Raumregelung oder Vorlauf-Sollwert", "+ vorheizen, 0 normal, − absenken"], ["ww_patrone_freigabe", "E-Patrone", "1 = Überschuss ist als Wärme mehr wert als eingespeist"]].map(function (x) {
          return "<tr><td><code>" + x[0] + "</code></td><td>" + esc(x[1]) + '</td><td class="sw-muted">' + esc(x[2]) + '</td><td class="n">' + (has(x[0]) ? fnum(val(x[0]), /_kw?$/.test(x[0]) ? 1 : 0) : "–") + "</td></tr>";
        }).join("") + '</tbody></table></div><p class="sw-muted">Verbinde sie über einen Schalter „Automatik“, damit du jederzeit auf feste Werte zurückkannst. Das schnelle Abschalten bei Überlast macht weiterhin der Lastmanager in Loxone.</p></div>'));

    if (STATE.config.advisor_enabled) {
      var stepRow = function (n, t, x) { return "<li><b>" + t + "</b><br>" + x + "</li>"; };
      if (STATE.config.peak_enabled) frag.appendChild(el('<div class="sw-card"><h3>Peak Shaving mit dem Speicher</h3>'
        + "<p>Das Plugin gibt alle 5 Minuten Grenze und Reserve vor. Loxone regelt dazwischen in Sekunden nach. Dafür muss Loxone die Entladeleistung deines Wechselrichters vorgeben können, zum Beispiel über Modbus.</p>"
        + figs2([["Bezugsgrenze", "ps_grenze_kw"], ["Vorschlag Entladeleistung", "ps_entladen_kw"]])
        + '<ol class="sw-steps">'
        + stepRow(1, "Eingänge anlegen", "Vorlage oben neu importieren. Gebraucht werden <code>ps_grenze_kw</code>, <code>ps_modus</code>, <code>ps_reserve_proz</code> und <code>lebenszeichen</code>.")
        + stepRow(2, "Entladeleistung berechnen", "Baustein <b>Formel</b> mit <code>MAX(0;MIN(I1+I2-I3;I4))</code>. I1 = Netzbezug in kW (Einspeisung negativ), I2 = Entladeleistung des Speichers in kW (Entladen positiv), I3 = <code>ps_grenze_kw</code>, I4 = höchste Entladeleistung.")
        + stepRow(3, "Bei Reserve verwenden", "Ist <code>ps_modus</code> 1 oder 2, das Ergebnis an den Wechselrichter geben. Bei 0 und 3 darf der Speicher frei entladen.")
        + stepRow(4, "Autos zuerst drosseln", "<code>lm_max_kw</code> an <b>MaxP</b> des Lastmanagers. So füllt der Speicher nicht die Autos.")
        + stepRow(5, "Ausfall abfangen", "Bleibt <code>lebenszeichen</code> 20 Minuten gleich, den Wechselrichter wieder selbst regeln lassen.")
        + '</ol><p class="sw-muted">Ohne Vorgabe der Entladeleistung hilft <code>em_min_soc_proz</code> am Energiemanager: Es hält die Reserve und gibt sie bei einer Spitze frei, reagiert aber nur alle 5 Minuten.</p></div>'));
      frag.appendChild(el('<div class="sw-card"><h3>Wallbox nach Ladeplan steuern</h3>'
        + "<p>So lädt das Auto mit Sonnenstrom und sonst nur in den geplanten günstigen Stunden. Die Schritte gelten für den Loxone-Baustein <b>Wallbox Manager</b>.</p>"
        + figs2([["Leistung laut Plan", "wb_eco_kw"], ["Obergrenze laut Plan", "wb_max_kw"]]) + (val("wb_grund") ? '<p class="sw-muted">Jetzt: ' + esc(val("wb_grund")) + ".</p>" : "")
        + "<ol class=\"sw-steps\">"
        + stepRow(1, "Eingänge anlegen", "Vorlage oben neu importieren. Gebraucht werden <code>wb_eco_kw</code>, <code>wb_max_kw</code> und <code>lebenszeichen</code>.")
        + stepRow(2, "Modus „Eco“ nach Plan laden", "Baustein <b>Formel</b> mit <code>MAX(I1;I2)</code>. I1 = bisheriger Überschusswert, I2 = <code>wb_eco_kw</code>. Ausgang an <b>Peco</b> des Wallbox Managers. Das Auto im Modus Eco laden lassen.")
        + stepRow(3, "Teures Laden auch im Modus „Priority“ verhindern", "Zweite <b>Formel</b> mit <code>MIN(I1;MAX(I2;I3))</code>. I1 = bisheriger Wert an Pmax (z. B. vom Lastmanager), I2 = Überschuss, I3 = <code>wb_max_kw</code>. Ausgang an <b>Pmax</b>.")
        + stepRow(4, "Taste „Sofort laden“ vorsehen", "Sie schaltet Pmax auf den bisherigen Wert zurück, zum Beispiel wenn das Auto früher weg muss oder ein Gast lädt.")
        + stepRow(5, "Ausfall abfangen", "<code>lebenszeichen</code> ändert sich alle 5 Minuten. Bleibt es 20 Minuten gleich, ebenfalls auf den bisherigen Wert zurückschalten.")
        + '</ol>' + "<h4>Taste „Morgen voll“ im Haus</h4><p>Als Befehl bei EIN eines digitalen virtuellen Ausgangs. Das Feld „Befehl bei AUS“ bleibt leer, sonst schaltet das Loslassen gleich wieder aus.</p>" + (STATE.abfahrten || []).map(function (a) { return "<p>" + esc(a.name) + ': <code class="sw-wrap">' + esc(API_BASE + "?key=" + encodeURIComponent(((STATE.config || {}).key) || "") + "&ingest=voll" + a.i + "&value=1") + "</code></p>"; }).join("") + '<p class="sw-muted">Ohne Wallbox Manager kommt das Ergebnis aus Schritt 3 an den Eingang <b>Lm</b> des verwendeten Lademodus am Baustein Wallbox. Fehlen Preise, Messwerte oder ein Ladestand, sperrt das Plugin nichts.</p></div>'));
    }

    frag.querySelectorAll("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () {
        var t = b.getAttribute("data-copy");
        (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { toast("Kopiert"); }, function () { window.prompt("Adresse kopieren:", t); });
      });
    });
    return frag;
  }

  // -------------------------------------------------------------- Protokoll
  function logtab() {
    var card = el('<div class="sw-card"><h3>Protokoll</h3><div class="sw-btns"><button class="sw-btn" id="sw-logre">Aktualisieren</button></div><pre class="sw-log" id="sw-logp">Lade …</pre></div>');
    function fetchLog() { api("log").then(function (d) { card.querySelector("#sw-logp").textContent = d.log || "(leer)"; }).catch(function (e) { card.querySelector("#sw-logp").textContent = e.message; }); }
    card.querySelector("#sw-logre").addEventListener("click", fetchLog);
    setTimeout(fetchLog, 0);
    return card;
  }

  function render() {
    root.innerHTML = ""; LIVE = null;
    var map = { overview: overview, settings: settings, loxone: loxone, log: logtab };
    root.appendChild((map[TAB] || overview)());
  }

  load().then(tick);
})();
