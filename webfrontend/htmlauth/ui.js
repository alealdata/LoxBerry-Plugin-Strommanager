/* Strommanager – web frontend (vanilla JS, no framework) */
"use strict";
(function () {
  var root = document.getElementById("sw-root");
  var toastEl = document.getElementById("sw-toast");
  var STATE = null, dirty = null, STRUCT = null;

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
  function load() { return api("state").then(function (d) { STATE = d; dirty = null; render(); }).catch(function (e) { root.textContent = "Fehler: " + e.message; }); }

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
    if (!cs.gesehen) {
      cls = "warn"; msg = "<b>Noch keine Messwerte.</b> Im Reiter <b>Einstellungen</b> unter „Geräte und Quellen“ festlegen, woher Netz, PV und Speicher kommen.";
    } else if (!val("daten_ok")) {
      cls = "warn"; msg = "<b>Messwerte sind nicht vollständig.</b> Netzleistung und Hausverbrauch müssen mindestens alle 20 Minuten kommen. Zuletzt gesehen " + ago(cs.gesehen, now) + ".";
    } else {
      cls = ""; msg = "<b>" + (has("wetter_text") ? esc(val("wetter_text")) + ", " + fnum(val("temperatur")) + " °C" : "Messwerte aktuell") + "</b><br>Letzter Messwert " + ago(cs.gesehen, now)
        + (has("pv_prognose_heute_kwh") ? " · PV-Prognose heute " + fnum(val("pv_prognose_heute_kwh"), 1) + " kWh, morgen " + fnum(val("pv_prognose_morgen_kwh"), 1) + " kWh" : "") + ".";
    }
    box = el('<div class="sw-state ' + cls + '">' + msg + "</div>");
    wrap.appendChild(box);

    if (STATE.mqtt_error) wrap.appendChild(el('<div class="sw-state warn">MQTT: ' + esc(STATE.mqtt_error) + "</div>"));
    Object.keys(cs.quellenfehler || {}).forEach(function (k) {
      var q = (STATE.quellen || []).filter(function (x) { return x.key === k; })[0] || { geraet: "Quelle", label: k };
      wrap.appendChild(el('<div class="sw-state warn">' + esc(q.geraet + ", " + q.label + ": " + cs.quellenfehler[k]) + "</div>"));
    });
    if (STATE.temp_error) wrap.appendChild(el('<div class="sw-state warn">' + esc(STATE.temp_error) + "</div>"));
    if (STATE.prices_error) wrap.appendChild(el('<div class="sw-state warn">Börsenpreise: ' + esc(STATE.prices_error) + "</div>"));

    var adv = STATE.advice || [], ch = STATE.charts || {}, T = STATE.tarife || {};
    if (adv.length) {
      wrap.appendChild(el('<div class="sw-card"><h3>Was jetzt tun?</h3><div class="sw-tips">' + adv.map(function (t) {
        return '<div class="sw-tip' + (t.aktiv ? " on" : "") + '"><b>' + esc(t.titel) + "</b>" + esc(t.text) + "</div>";
      }).join("") + '</div><p class="sw-muted">Berechnet aus Strompreis, PV- und Verbrauchsprognose sowie den Speicherständen von Batterie, Warmwasser und Autos. Das Plugin schaltet nichts selbst; Loxone kann die Werte an Energiemanager und Lastmanager übernehmen.</p></div>'));
    } else if (cfg.advisor_enabled && has("boerse_ct")) {
      wrap.appendChild(el('<div class="sw-state warn"><b>Noch keine Empfehlungen.</b> Dafür braucht das Plugin mindestens 3 Tage Verbrauchshistorie; sie entsteht aus dem gemeldeten Hausverbrauch.</div>'));
    }

    function fig(label, key, digits, unit, cls) { return has(key) ? '<div class="sw-fig ' + (cls || "") + '"><span class="sw-muted">' + esc(label) + "</span><b>" + fnum(val(key), digits) + " " + esc(unit) + "</b></div>" : ""; }
    function card(title, inner) { return el('<div class="sw-card"><h3>' + title + "</h3>" + inner + "</div>"); }
    function figs() { return '<div class="sw-figs">' + Array.prototype.join.call(arguments, "") + "</div>"; }

    if (has("pv_w") || has("verbrauch_w") || has("batterie_soc")) {
      wrap.appendChild(card("Jetzt im Haus", figs(fig("PV", "pv_w", 0, "W", "sw-pv"), fig("Verbrauch", "verbrauch_w", 0, "W"),
        val("einspeisung_w") ? fig("Einspeisung", "einspeisung_w", 0, "W", "sw-exp") : fig("Bezug", "bezug_w", 0, "W", "sw-imp"),
        fig("Speicher", "batterie_soc", 0, "%", "sw-bat"), fig(cfg.wp1_name, "wp1_kw", 1, "kW"), fig(cfg.wp2_name, "wp2_kw", 1, "kW"),
        fig("Warmwasser", "ww_temp", 1, "°C"), fig("Autoladen", "autos_kw", 1, "kW"))));
    }

    if (has("leistung_grenze_kw") || has("leistung_15min_kw")) {
      var stufe = val("last_stufe"), g15 = val("leistung_15min_prognose_kw") || 0, gr = val("leistung_grenze_kw");
      var ln = [];
      if (stufe != null) ln.push(["Genug Leistung frei.", "Bezugsgrenze fast erreicht.", "Bezugsgrenze wird überschritten – Leistung reduzieren."][stufe]);
      if (has("spitze_monat_kw")) ln.push("Höchste Viertelstunde im Monat: " + fnum(val("spitze_monat_kw"), 1) + " kW am " + val("spitze_monat_zeit") + ".");
      if (has("leistungskosten_monat_eur")) ln.push("Leistungspreis " + fnum(val("leistungspreis_eur_kw"), 2) + " €/kW netto ergibt diesen Monat " + fnum(val("leistungskosten_monat_eur"), 2) + " € (inkl. USt).");
      else ln.push("Dein Netztarif hat keinen Leistungspreis; die Grenze schützt nur den Anschluss.");
      wrap.appendChild(card("Lastmanager", figs(fig("Viertelstunde bis jetzt", "leistung_15min_kw", 1, "kW", stufe === 2 ? "sw-imp" : ""), fig("Erwartet am Ende", "leistung_15min_prognose_kw", 1, "kW"),
          fig("Grenze", "leistung_grenze_kw", 1, "kW"), fig("Noch frei", "leistung_frei_kw", 1, "kW", "sw-exp"), fig("Erwartete Spitze heute", "spitze_prognose_heute_kw", 1, "kW"), fig("Erwartete Spitze morgen", "spitze_prognose_morgen_kw", 1, "kW"))
        + (gr ? '<div class="sw-bar"><i style="width:' + Math.max(0, Math.min(100, g15 / gr * 100)) + '%"></i></div>' : "")
        + (ch.spitzen ? '<h4>Bezugsspitzen der letzten Tage</h4><div class="sw-pch">' + ch.spitzen + '</div><p class="sw-muted">Tage ohne eigene Viertelstundenmessung zeigen die höchste Stunde.</p>' : "")
        + '<p class="sw-muted">' + ln.map(esc).join("<br>") + "</p>"));
    }

    if (has("ww_temp")) {
      var wn = ["Nutzbar zwischen " + fnum(cfg.ww_min) + " und " + fnum(cfg.ww_max) + " °C. Beste Heizzeit: " + (val("ww_zeit") || "–") + "."];
      wn.push(has("ww_verbrauch_kwh") ? "Üblicher Wärmebedarf " + fnum(val("ww_verbrauch_kwh"), 1) + " kWh am Tag, aus dem Temperaturverlauf gelernt." : "Der tägliche Wärmebedarf wird in den ersten drei Tagen gelernt.");
      wrap.appendChild(card("Warmwasserspeicher", figs(fig("Temperatur", "ww_temp", 1, "°C"), fig("Nutzbare Wärme", "ww_waerme_kwh", 1, "kWh"), fig("Reicht noch", "ww_reicht_h", 0, "h"), fig("Nimmt noch auf (Strom)", "ww_aufnahme_kwh", 1, "kWh", "sw-exp"))
        + '<div class="sw-bar"><i style="width:' + Math.max(0, Math.min(100, val("ww_fuellung_proz") || 0)) + '%"></i></div><p class="sw-muted">' + wn.map(esc).join("<br>") + "</p>"));
    }

    if (val("heiz_noetig")) {
      var hn = [["Absenken möglich: Das Haus ist vorgeheizt.", "Normalbetrieb.", "Jetzt vorheizen."][val("heiz_modus")] + (val("heiz_zeit") ? " Günstigste Zeit zum Vorheizen: " + val("heiz_zeit") + "." : "")];
      hn.push(has("heiz_je_grad_kwh") ? "Strombedarf aus den Messwerten deiner Wärmepumpe gelernt." : "Strombedarf vorerst aus dem Verbrauchstrend geschätzt; nach fünf Heiztagen mit Messwerten der Wärmepumpe wird er genauer.");
      wrap.appendChild(card("Heizung", figs(fig("Außen jetzt", "temperatur", 1, "°C"), fig("Tiefster Wert 24 h", "aussen_min_24h", 1, "°C"), fig("Mittel 24 h", "aussen_mittel_24h", 1, "°C"), fig("Strombedarf 24 h", "heiz_bedarf_24h_kwh", 1, "kWh"), fig("Strombedarf morgen", "heiz_bedarf_morgen_kwh", 1, "kWh"))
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
      wrap.appendChild(pc);
    }

    if (has("pv_prognose_heute_kwh") || has("verbrauch_prognose_heute_kwh")) {
      var notes = [];
      if (has("pv_korrektur_proz")) notes.push("PV-Prognose mit " + fnum(val("pv_korrektur_proz")) + " % gewichtet – so viel der Vorhersage kam in den letzten zwei Tagen wirklich (z. B. weniger bei Schnee auf den Modulen).");
      if (has("solcast_heute_kwh")) notes.push("Solcast unkorrigiert: heute " + fnum(val("solcast_heute_kwh"), 1) + " kWh, morgen " + fnum(val("solcast_morgen_kwh"), 1) + " kWh.");
      if (has("verbrauch_grund_kwh")) notes.push("Verbrauch pro Tag: " + fnum(val("verbrauch_grund_kwh"), 1) + " kWh Haus + " + fnum(val("verbrauch_laden_kwh"), 1) + " kWh Autoladen" + (has("verbrauch_trend_proz") ? ", Trend Haus " + (val("verbrauch_trend_proz") > 0 ? "+" : "") + fnum(val("verbrauch_trend_proz")) + " %" : "") + ".");
      var ef = cs.effekte || {}, nm = cs.namen || ["Auto 1", "Auto 2"], lab = { anwesend: "Jemand", auto1: nm[0], auto2: nm[1] };
      Object.keys(ef).forEach(function (k) { notes.push(lab[k] + " zuhause: Verbrauch " + (ef[k]["1"] >= 0 ? "+" : "") + ef[k]["1"] + " %, unterwegs " + (ef[k]["0"] >= 0 ? "+" : "") + ef[k]["0"] + " %."); });
      if (has("verbrauch_prognose_treffer")) notes.push("Treffsicherheit der Verbrauchsprognose: " + fnum(val("verbrauch_prognose_treffer")) + " % über die letzten zwei Wochen.");
      if (has("verbrauch_je_grad_kwh")) notes.push("Je Grad kälter braucht das Haus rund " + fnum(val("verbrauch_je_grad_kwh"), 1) + " kWh mehr am Tag" + (has("temperatur_morgen_mittel") ? "; erwartetes Tagesmittel heute " + fnum(val("temperatur_heute_mittel"), 1) + " °C, morgen " + fnum(val("temperatur_morgen_mittel"), 1) + " °C" : "") + ".");
      if (val("verbrauch_verschoben_kwh")) notes.push("Wegen der Bezugsgrenze werden " + fnum(val("verbrauch_verschoben_kwh"), 1) + " kWh Autoladen auf spätere Stunden verteilt.");
      wrap.appendChild(card("PV und Verbrauch", figs(fig("PV heute", "pv_prognose_heute_kwh", 1, "kWh", "sw-pv"), fig("PV morgen", "pv_prognose_morgen_kwh", 1, "kWh", "sw-pv"),
          fig("Verbrauch heute", "verbrauch_prognose_heute_kwh", 1, "kWh"), fig("Verbrauch morgen", "verbrauch_prognose_morgen_kwh", 1, "kWh"), fig("Bilanz morgen", "bilanz_morgen_kwh", 1, "kWh"))
        + (ch.energie ? '<h4>Heute und morgen</h4><div class="sw-ech">' + ch.energie + "</div>" : "") + '<p class="sw-muted">' + notes.map(esc).join("<br>") + "</p>"));
    }

    var names = cs.namen || [cfg.car1_name, cfg.car2_name], cars = "";
    [1, 2].forEach(function (i) {
      if (!has("soc_auto" + i + "_proz")) return;
      var soc = val("soc_auto" + i + "_proz"), home = val("auto" + i + "_zuhause"), info = [];
      if (home != null) info.push(home ? "zuhause" : "unterwegs");
      if (val("auto" + i + "_laedt")) info.push("lädt gerade");
      if (has("auto" + i + "_reichweite_km")) info.push(fnum(val("auto" + i + "_reichweite_km")) + " km Reichweite");
      info.push("Bedarf bis " + fnum(cfg.recommend_soc_target) + " %: " + fnum(val("auto" + i + "_bedarf_kwh"), 1) + " kWh");
      cars += '<div class="sw-car"><div><b>' + esc(names[i - 1] || "Auto " + i) + "</b> " + fnum(soc) + ' %</div><div class="sw-bar"><i style="width:' + Math.max(0, Math.min(100, soc)) + '%"></i></div><div class="sw-muted">' + esc(info.join(" · ")) + "</div></div>";
    });
    if (cars) wrap.appendChild(card("Autos", '<div class="sw-cars">' + cars + "</div>"));

    if (has("produktion_heute") || has("produktion_monat") || has("produktion_jahr") || has("bezug_heute_kwh")) {
      wrap.appendChild(card("Gesamtstatistik", "<h4>Heute</h4>" + figs(fig("Produktion", "produktion_heute", 1, "kWh", "sw-pv"), fig("Verbrauch", "verbrauch_heute_kwh", 1, "kWh"), fig("Netzbezug", "bezug_heute_kwh", 1, "kWh", "sw-imp"),
          fig("Einspeisung", "lieferung_heute_kwh", 1, "kWh", "sw-exp"), fig("Autarkie", "autarkie_heute_proz", 0, "%", "sw-exp"), fig("Stromkosten", "kosten_heute_eur", 2, "€"), fig("Erlös", "erloes_heute", 2, "€"),
          fig(cfg.wp1_name, "wp1_heute_kwh", 1, "kWh"), fig(cfg.wp2_name, "wp2_heute_kwh", 1, "kWh"), fig("Warmwasser", "ww_strom_heute_kwh", 1, "kWh"), fig("Autoladen", "autos_heute_kwh", 1, "kWh"))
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
    wrap.appendChild(all);
    return wrap;
  }

  function updateTarife(ev) {
    ev.target.disabled = true;
    api("update_tarife").then(function (r) { toast(r.neu ? "Neue Netzpreise geladen (Tarif " + r.stand + ")" : "Netzpreise sind aktuell (Tarif " + r.stand + ")"); return load(); })
      .catch(function (e) { toast(e.message, true); ev.target.disabled = false; });
  }

  // -------------------------------------------------------------- Einstellungen
  function field(label, inner, hint) {
    return '<div class="sw-field"><label>' + esc(label) + "</label>" + inner + (hint ? '<div class="sw-muted">' + hint + "</div>" : "") + "</div>";
  }
  function settings() {
    var c = STATE.config;
    dirty = {};
    var cs = STATE.consumption || {}, src = STATE.quellen || [], live = cs.eingaenge || {}, bad = cs.quellenfehler || {};
    function nf(key, label, step, hint, ph) { return field(label, '<input class="sw-input" data-cfg="' + key + '" type="number" step="' + step + '" value="' + esc(ph !== undefined && !c[key] ? "" : c[key]) + '"' + (ph !== undefined ? ' placeholder="' + esc(ph) + '"' : "") + ">", hint); }
    function tf(key, label, hint) { return field(label, '<input class="sw-input" data-cfg="' + key + '" value="' + esc(c[key]) + '">', hint); }
    function cb(key, label) { return field("", '<label class="sw-check"><input type="checkbox" data-cfg="' + key + '"' + (c[key] ? " checked" : "") + "> " + label + "</label>"); }
    var HINT = { grid: "Energieflussmonitor „Gpwr“", load: "Energieflussmonitor „Cpwr“", pv: "Energieflussmonitor „Ppwr“", limit: "derselbe Wert, der am Lastmanager „MaxP“ anliegt; geht nur, wenn unten keine eigene Grenze eingetragen ist",
      ww: "Fühler im Warmwasserspeicher", wwpower: "Zähler der Warmwasser-Wärmepumpe bzw. E-Patrone", wp1: "Zähler der Wärmepumpe", autos: "Wallbox Manager „Cp“; trennt Autoladen genau vom Hausverbrauch", presence: "Baustein „Präsenz Zentral“" };
    function srcRow(q) {
      var e = (c.quellen || {})[q.key] || {}, L = live[q.key], opts = [["baustein", "Loxone: Baustein auswählen"], ["loxone", "Loxone: Virtueller Ausgang"], ["mqtt", "MQTT-Topic"], ["http", "HTTP-Adresse (z. B. Shelly)"]];
      if (q.plugin) opts.unshift(["stellantis", "Plugin Stellantis"]);
      opts.push(["aus", "nicht verwenden"]);
      var u = API_BASE + "?key=" + encodeURIComponent(c.key || "") + "&ingest=" + q.key + "&value=" + (q.unit === "kW" ? "<v.2>" : q.unit ? "<v.1>" : "<v>");
      var state = bad[q.key] ? '<span class="sw-err">' + esc(bad[q.key]) + "</span>" : L ? "zuletzt " + fnum(L.v, q.unit === "kW" ? 2 : q.unit ? 1 : 0) + " " + esc(q.unit) + ", " + ago(L.ts, STATE.now) : q.typ === "stellantis" ? "kommt aus dem Plugin, falls installiert" : q.typ === "aus" ? "" : "noch kein Wert";
      return '<div class="sw-src" data-src="' + q.key + '"><div class="sw-srchead"><b>' + esc(q.label) + '</b><select class="sw-input" aria-label="Quelle für ' + esc(q.geraet + ", " + q.label) + '" data-q="typ">'
        + opts.map(function (o) { return '<option value="' + o[0] + '"' + (q.typ === o[0] ? " selected" : "") + ">" + esc(o[1]) + "</option>"; }).join("") + '</select><span class="sw-muted">' + state + "</span></div>"
        + '<div data-for="loxone" class="sw-link"><code>' + esc(u) + '</code><button type="button" class="sw-btn" data-copy="' + esc(u) + '">Kopieren</button></div>' + (HINT[q.key] ? '<div data-for="loxone" class="sw-muted">' + HINT[q.key] + "</div>" : "")
        + '<div data-for="baustein" class="sw-parts"></div>' + (q.summe ? '<button type="button" class="sw-btn" data-for="baustein" data-add>+ Baustein dazuzählen</button>' : "")
        + '<div data-for="mqtt http" class="sw-srcadr">' + field("Topic oder Adresse", '<input class="sw-input" data-q="adresse" value="' + esc(e.adresse || "") + '">') + field("Feld bei JSON", '<input class="sw-input" data-q="feld" value="' + esc(e.feld || "") + '" placeholder="z. B. emeters.0.power">')
        + "</div>" + '<div data-for="baustein mqtt http" class="sw-factor">' + field("Faktor", '<input class="sw-input" data-q="faktor" value="' + esc(e.faktor == null ? "" : e.faktor) + '" placeholder="1">') + "</div></div>";
    }
    // Bausteine aus der Struktur des Miniservers
    var PREF = { grid: ["Gpwr", "Pf"], pv: ["Ppwr", "Pf"], load: ["Cpwr", "Pf"], soc: ["Slvl"], wwpower: ["Pf"], wp1: ["Pf"], wp2: ["Pf"], autos: ["Cp", "Pf"], presence: ["P"] };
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
        s.value = want; info.textContent = "";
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
      p.querySelector("button").addEventListener("click", function () { p.remove(); if (!box.children.length) addPart(row); mark(); });
      box.appendChild(p);
      return p;
    }
    function useBlock(row, part) {
      row.querySelector('[data-q="typ"]').value = "baustein";
      row.querySelector(".sw-parts").innerHTML = "";
      loadOutputs(addPart(row, part), row.getAttribute("data-src"), part.aus);
      sync(row);
    }
    function sync(row) {
      var t = row.querySelector('[data-q="typ"]').value;
      row.querySelectorAll("[data-for]").forEach(function (x) { x.hidden = x.getAttribute("data-for").split(" ").indexOf(t) < 0; });
    }
    var EXTRA = {
      Netz: '<div class="sw-form">' + nf("limit_kw", "Max. Bezugsleistung (kW)", 0.5, "Leer = Wert aus der Quelle „Max. Bezugsleistung“" + (cs.grenze_loxone ? " (derzeit " + fnum(cs.grenze_loxone, 1) + " kW)" : "") + ".", "aus Quelle") + nf("limit_expensive_kw", "Grenze in teuren Stunden (kW)", 0.5, "Optional: senkt den Vorschlag für den Lastmanager, wenn der Strom über dem Tagesschnitt liegt.", "aus") + "</div>",
      PV: cb("solcast_enabled", "Prognose des Plugins PV Solcast NG verwenden (falls installiert)"),
      Speicher: '<div class="sw-form">' + nf("battery_kwh", "Kapazität (kWh)", 0.1, "", cs.batterie_kwh ? cs.batterie_kwh + " (ermittelt)" : "bitte eintragen") + nf("battery_min_soc", "Reserve (%)", 1) + nf("battery_kw", "Lade-/Entladeleistung (kW)", 0.5) + nf("battery_wear_ct", "Abnutzung (ct je entladener kWh)", 0.5, "Verhindert Empfehlungen für winzige Preisunterschiede.") + "</div>" + cb("battery_grid_charge", "Darf aus dem Netz geladen werden"),
      Warmwasser: cb("ww_enabled", "Warmwasserspeicher als Energiespeicher einplanen") + '<div class="sw-form">' + nf("ww_liter", "Inhalt (Liter)", 10) + nf("ww_min", "Mindesttemperatur (°C)", 1, "Wird nie unterschritten eingeplant.") + nf("ww_max", "Höchsttemperatur (°C)", 1, "So warm darf der Speicher mit günstigem Strom werden.") + nf("ww_kw", "Stromaufnahme der Wärmepumpe (kW)", 0.1) + nf("ww_cop", "Arbeitszahl (COP)", 0.1, "Wärme je kWh Strom; reiner Elektroboiler = 1.") + nf("ww_patrone_kw", "E-Patrone (kW)", 0.5, "Für PV-Überschuss; leer = keine.", "keine") + "</div>",
      "Wärmepumpen": cb("heiz_enabled", "Heizung nach aktueller und vorhergesagter Außentemperatur planen (braucht Weather4Lox)") + cb("heiz_luft", "Luft-Wärmepumpe (braucht bei Kälte mehr Strom je kWh Wärme)") + '<div class="sw-form">' + tf("wp1_name", "Name Wärmepumpe 1") + tf("wp2_name", "Name Wärmepumpe 2") + nf("heiz_grenze", "Heizgrenze (°C)", 0.5, "Ab dieser Außentemperatur wird nicht mehr geheizt.") + nf("heiz_puffer_h", "Haus hält die Wärme (h)", 1, "So lange im Voraus darf geheizt werden. Fußbodenheizung eher 6–8, Heizkörper 2–3.") + nf("heiz_hub_k", "Sollwert verschieben um (K)", 0.5) + nf("heiz_kw", "Stromaufnahme maximal (kW)", 0.1, "Leer = doppelter mittlerer Bedarf.", "automatisch") + "</div>",
      "E-Autos": '<div class="sw-form">' + tf("car1_name", "Name Auto 1") + nf("car1_kwh", "Akku Auto 1 (kWh)", 0.1) + tf("car2_name", "Name Auto 2", "Mit Stellantis-Plugin automatisch.") + nf("car2_kwh", "Akku Auto 2 (kWh)", 0.1) + nf("recommend_soc_target", "Ladeziel (%)", 5) + nf("car_kw", "Ladeleistung der Wallbox (kW)", 0.1) + tf("car_ready", "Fertig bis (HH:MM)") + "</div>",
      Anwesenheit: ""
    };
    var form = el('<div class="sw-card"><h3>Geräte und Quellen</h3><p class="sw-muted">Für jeden Wert wählen, woher er kommt. <b>Baustein auswählen</b> liest das Plugin jede Minute direkt vom Miniserver, in Loxone Config ist dafür nichts zu ändern. Ein <b>Virtueller Ausgang</b> schickt den Wert sofort bei Änderung. MQTT und HTTP liest das Plugin alle 5 Minuten. Leistungen in kW: bei Geräten, die Watt liefern, den Faktor 0,001 eintragen, ein Minus dreht das Vorzeichen.</p>'
      + '<div class="sw-btns"><button type="button" class="sw-btn sw-big" id="sw-suggest" disabled>Vorschläge aus Loxone übernehmen</button><button type="button" class="sw-btn" id="sw-struct">Struktur neu einlesen</button></div><p class="sw-muted" id="sw-structinfo">Lese die Struktur vom Miniserver …</p><datalist id="sw-blocks"></datalist></div>');
    ["Netz", "PV", "Speicher", "Warmwasser", "Wärmepumpen", "E-Autos", "Anwesenheit"].forEach(function (d, i) {
      form.appendChild(el('<details class="sw-dev"' + (i < 2 ? " open" : "") + "><summary>" + esc(d) + "</summary>" + src.filter(function (q) { return q.geraet === d; }).map(srcRow).join("") + EXTRA[d] + "</details>"));
    });
    form.querySelectorAll(".sw-src").forEach(function (r) {
      var parts = ((c.quellen || {})[r.getAttribute("data-src")] || {}).teile || [];
      if (parts.length) parts.forEach(function (p) { addPart(r, p); }); else addPart(r);
      sync(r);
      r.querySelector('[data-q="typ"]').addEventListener("change", function () { sync(r); });
      var add = r.querySelector("[data-add]");
      if (add) add.addEventListener("click", function () { addPart(r); mark(); });
    });
    form.querySelector("#sw-struct").addEventListener("click", function (e) { e.target.disabled = true; fetchStructure(true).then(function () { toast("Struktur gelesen"); }, function (x) { toast(x.message, true); }).then(function () { e.target.disabled = false; }); });
    form.querySelector("#sw-suggest").addEventListener("click", function () {
      var v = STRUCT.vorschlag, keys = Object.keys(v).filter(function (k) {      // eine eigene Auswahl bleibt
        var r = form.querySelector('[data-src="' + k + '"]');
        return !(r.querySelector('[data-q="typ"]').value === "baustein" && r.querySelector(".sw-part").getAttribute("data-uuid"));
      });
      if (!keys.length) { toast("Alle Vorschläge sind schon übernommen."); return; }
      keys.forEach(function (k) { useBlock(form.querySelector('[data-src="' + k + '"]'), { ms: v[k].ms, uuid: v[k].u, aus: v[k].aus }); });
      form.querySelectorAll("details").forEach(function (d) { d.open = true; });
      mark(); toast(keys.length + " Bausteine vorgeschlagen. Bitte prüfen und speichern.");
    });
    if (STRUCT) setStructure(STRUCT); else fetchStructure(false).catch(function () {});

    var mq = el('<div class="sw-card"><h3>MQTT</h3><div class="sw-form">'
      + field("", '<label class="sw-check"><input type="checkbox" id="f-mqtt"' + (c.mqtt_enabled ? " checked" : "") + "> Werte an das LoxBerry-MQTT-Gateway senden</label>")
      + field("MQTT-Topic", '<input class="sw-input" id="f-topic" value="' + esc(c.topic) + '">', "Themen heißen dann z. B. <code>" + esc(c.topic) + "/pv_prognose_heute_kwh</code>.")
      + "</div></div>");

    function nn(x, d) { return (x === undefined || x === null) ? d : x; }
    var pr = el('<div class="sw-card"><h3>Börsenpreise Österreich (EPEX Spot)</h3><div class="sw-form">'
      + field("", '<label class="sw-check"><input type="checkbox" id="f-pe"' + (c.price_enabled ? " checked" : "") + "> Börsenpreise abrufen (aWATTar AT, kein Schlüssel nötig)</label>")
      + field("Bezug: Aufschlag (ct/kWh, netto)", '<input class="sw-input" id="f-ba" type="number" step="0.01" value="' + esc(nn(c.bezug_aufschlag_ct, 0)) + '">', "Netzkosten, Abgaben und Lieferantenaufschlag, die du zum Börsenpreis addierst.")
      + field("Bezug: MwSt. (%)", '<input class="sw-input" id="f-bm" type="number" step="0.1" value="' + esc(nn(c.bezug_mwst_pct, 20)) + '">')
      + field("Lieferung: Faktor", '<input class="sw-input" id="f-lf" type="number" step="0.01" value="' + esc(nn(c.lieferung_faktor, 1)) + '">', "z. B. 1,0 = reiner Börsenpreis.")
      + field("Lieferung: Auf-/Abschlag (ct/kWh)", '<input class="sw-input" id="f-la" type="number" step="0.01" value="' + esc(nn(c.lieferung_aufschlag_ct, 0)) + '">', "Darf negativ sein (Vermarktungsentgelt).")
      + '</div><p class="sw-muted">Bezug = (Börse + Aufschlag) × (1 + MwSt). Lieferung = Börse × Faktor + Aufschlag. Netto-Börsenpreis = EPEX-Spot.</p></div>');

    var base = { ba: nn(c.bezug_aufschlag_ct, 0), bm: nn(c.bezug_mwst_pct, 20), lf: nn(c.lieferung_faktor, 1), la: nn(c.lieferung_aufschlag_ct, 0) };
    var pwCard = el('<div class="sw-card"><h3>Tarif-Zeitfenster (optional)</h3>'
      + '<p class="sw-muted">In einem Zeitfenster gelten eigene Auf-/Abschläge (z. B. Hoch-/Niedertarif). Leere Felder übernehmen die Grundwerte oben. Von/Bis als <code>HH:MM</code>; ein Fenster darf über Mitternacht reichen (z. B. 22:00–06:00). Das erste passende Fenster gewinnt.</p>'
      + '<div id="pw-list"></div>'
      + '<button type="button" class="sw-btn" id="pw-add">+ Zeitfenster hinzufügen</button></div>');
    var pwList = pwCard.querySelector("#pw-list");
    function numv(x) { return (x === undefined || x === null || x === "") ? "" : x; }
    function pwRow(w) {
      w = w || {};
      var row = el('<div class="sw-pwrow" style="border:0.5px solid var(--border,#d0d0d0);border-radius:8px;padding:10px;margin-bottom:10px;">'
        + '<div style="display:grid;grid-template-columns:1fr 92px 92px 36px;gap:8px;align-items:end;">'
        + '<div class="sw-field"><label>Name</label><input class="sw-input pw-name" value="' + esc(w.name || "") + '" placeholder="z. B. Nacht"></div>'
        + '<div class="sw-field"><label>Von</label><input class="sw-input pw-from" value="' + esc(w.from || "") + '" placeholder="22:00"></div>'
        + '<div class="sw-field"><label>Bis</label><input class="sw-input pw-to" value="' + esc(w.to || "") + '" placeholder="06:00"></div>'
        + '<button type="button" class="sw-btn pw-del" title="Entfernen" style="height:36px;">×</button>'
        + '</div>'
        + '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:8px;margin-top:8px;">'
        + '<div class="sw-field"><label>Bezug +ct</label><input class="sw-input pw-ba" type="number" step="0.01" value="' + esc(numv(w.bezug_aufschlag_ct)) + '" placeholder="' + esc(base.ba) + '"></div>'
        + '<div class="sw-field"><label>MwSt %</label><input class="sw-input pw-bm" type="number" step="0.1" value="' + esc(numv(w.bezug_mwst_pct)) + '" placeholder="' + esc(base.bm) + '"></div>'
        + '<div class="sw-field"><label>Lief. Faktor</label><input class="sw-input pw-lf" type="number" step="0.01" value="' + esc(numv(w.lieferung_faktor)) + '" placeholder="' + esc(base.lf) + '"></div>'
        + '<div class="sw-field"><label>Lief. +ct</label><input class="sw-input pw-la" type="number" step="0.01" value="' + esc(numv(w.lieferung_aufschlag_ct)) + '" placeholder="' + esc(base.la) + '"></div>'
        + '</div></div>');
      row.querySelector(".pw-del").addEventListener("click", function () { row.remove(); mark(); });
      pwList.appendChild(row);
    }
    (c.price_windows || []).forEach(pwRow);
    pwCard.querySelector("#pw-add").addEventListener("click", function () { pwRow({}); mark(); });

    var T = STATE.tarife || { gebiete: [] }, tab = T.abgaben || {}, tfx = T.fixkosten || {}, go = c.grid_override || {};
    function gof(k) { return (go[k] === undefined || go[k] === null) ? "" : go[k]; }
    var opts = '<option value="">– Netzgebiet wählen –</option>';
    (T.gebiete || []).forEach(function (x) {
      opts += '<option value="' + esc(x.id) + '"' + (c.grid_area === x.id ? " selected" : "") + ">" + esc(x.name) + " (" + esc(x.netznutzung_ct) + " ct)</option>";
    });
    var gridCard = el('<div class="sw-card"><h3>Netzkosten & Gesamtpreis</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="g-en"' + (c.grid_enabled ? " checked" : "") + "> Netzentgelte und Abgaben einrechnen (Gesamtpreis berechnen)</label>")
      + field("Netzgebiet / Netzbetreiber", '<select class="sw-input" id="g-area">' + opts + "</select>", "Werte aus E-Control SNE-V, Stand " + esc(T.stand || "?") + '. Neue Tabellen holt das Plugin wöchentlich von selbst, „Netzpreise aktualisieren" sofort.')
      + '<div class="sw-form" style="margin-top:4px;">'
      + field("Netznutzung (ct/kWh, netto)", '<input class="sw-input" id="g-nn" type="number" step="0.01" value="' + esc(gof("netznutzung_ct")) + '" placeholder="Gebiet">')
      + field("Netzverlust (ct/kWh)", '<input class="sw-input" id="g-nv" type="number" step="0.01" value="' + esc(gof("netzverlust_ct")) + '" placeholder="' + esc(nn(T.netzverlust_default_ct, 0.5)) + '">')
      + field("Elektrizitätsabgabe (ct/kWh)", '<input class="sw-input" id="g-ea" type="number" step="0.01" value="' + esc(gof("elektrizitaetsabgabe_ct")) + '" placeholder="' + esc(nn(tab.elektrizitaetsabgabe_ct, 0)) + '">')
      + field("Ökostrom-Förderbeitrag (ct/kWh)", '<input class="sw-input" id="g-of" type="number" step="0.001" value="' + esc(gof("oekostrom_foerderbeitrag_ct")) + '" placeholder="' + esc(nn(tab.oekostrom_foerderbeitrag_ct, 0)) + '">')
      + field("Gebrauchsabgabe (ct/kWh)", '<input class="sw-input" id="g-ga" type="number" step="0.01" value="' + esc(gof("gebrauchsabgabe_ct")) + '" placeholder="' + esc(nn(tab.gebrauchsabgabe_ct, 0)) + '">')
      + field("Messentgelt (€/Monat)", '<input class="sw-input" id="g-me" type="number" step="0.01" value="' + esc(gof("messentgelt_monat_eur")) + '" placeholder="' + esc(nn(tfx.messentgelt_monat_eur, 0)) + '">')
      + field("Grundpauschale (€/Jahr)", '<input class="sw-input" id="g-gp" type="number" step="0.01" value="' + esc(gof("grundpauschale_jahr_eur")) + '" placeholder="' + esc(nn(tfx.grundpauschale_jahr_eur, 0)) + '">')
      + field("Ökostrompauschale (€/Jahr)", '<input class="sw-input" id="g-op" type="number" step="0.01" value="' + esc(gof("oekostrompauschale_jahr_eur")) + '" placeholder="' + esc(nn(tfx.oekostrompauschale_jahr_eur, 0)) + '">')
      + "</div>"
      + field("", '<label class="sw-check"><input type="checkbox" id="g-snap"' + (c.grid_snap ? " checked" : "") + "> Zeitabhängigen Netz-Niedertarif berücksichtigen (Sommer 10–16 Uhr, ab Oktober 2027 Winter 23–5 Uhr)</label>")
      + cb("power_tariff", "Mein Zähler wird nach gemessener Leistung abgerechnet (Leistungspreis statt Netzpauschale)")
      + '<div class="sw-form">' + nf("power_price_eur", "Leistungspreis (€ je kW und Monat, netto)", 0.01, "Leer = Wert des Netzgebiets.", "Gebiet") + "</div>"
      + '<div class="sw-btns"><button type="button" class="sw-btn" id="g-upd">Netzpreise aktualisieren</button></div>'
      + '<p class="sw-muted">Leere Felder übernehmen die Werte des Netzgebiets bzw. die Vorgaben. Gesamtpreis = (Börse + Energie-Aufschlag + Netznutzung + Netzverlust + Abgaben) × (1 + MwSt). Fixkosten (Messentgelt, Pauschalen) kommen als Monatsbetrag dazu. Bitte mit deiner Netzabrechnung abgleichen.</p></div>');
    var areaSel = gridCard.querySelector("#g-area"), nnIn = gridCard.querySelector("#g-nn");
    function setNnPh() { var o = areaSel.options[areaSel.selectedIndex]; var m = o && o.text.match(/\(([\d.,]+) ct\)/); nnIn.placeholder = m ? m[1] : "Gebiet"; }
    setNnPh();
    areaSel.addEventListener("change", setNnPh);
    gridCard.querySelector("#g-upd").addEventListener("click", updateTarife);

    var consCard = el('<div class="sw-card"><h3>Trend und Empfehlungen</h3>'
      + cb("consumption_enabled", "Hausverbrauch aus Historie, Außentemperatur, Anwesenheit und Autos vorhersagen" + (cs.days ? " (" + cs.days + " Tage vorhanden)" : ""))
      + cb("advisor_enabled", "Handlungsempfehlungen und Werte für Energiemanager und Lastmanager berechnen")
      + '<p class="sw-muted">Die Außentemperatur der letzten Wochen kommt von GeoSphere Austria (Station der Landeshauptstadt zu deinem Netzgebiet), die Vorhersage aus dem Plugin Weather4Lox.</p></div>');
    form.querySelectorAll("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () { var t = b.getAttribute("data-copy"); (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { toast("Kopiert"); }, function () { window.prompt("Adresse kopieren:", t); }); });
    });

    var rc = el('<div class="sw-card"><h3>Ladesignal für Loxone</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="r-en"' + (c.recommend_enabled ? " checked" : "") + "> Einfaches Ladesignal für die Wallbox berechnen (PV-Überschuss / günstiger Strom)</label>")
      + '<div class="sw-form" style="margin-top:4px;">'
      + field("Günstig-Schwelle (ct/kWh, Gesamtpreis)", '<input class="sw-input" id="r-pc" type="number" step="0.5" value="' + esc(nn(c.recommend_price_ct, 20)) + '">')
      + field("PV-Überschuss ab (W Einspeisung)", '<input class="sw-input" id="r-pv" type="number" step="100" value="' + esc(nn(c.recommend_pv_surplus_w, 1400)) + '">')
      + "</div>"
      + '<p class="sw-muted">Empfehlung = 2 (PV-Überschuss), wenn die Einspeisung ≥ Schwelle ist; sonst 1 (günstig), wenn der Ladeplan eines Autos jetzt läuft (ohne Ladeplan: Gesamtpreis ≤ Schwelle); sonst 0. Nur solange ein Auto-SOC unter dem Ziel liegt (oder kein SOC bekannt). Kommt als Loxone-Wert <code>laden_jetzt</code> / <code>laden_empfehlung</code> für Wallbox bzw. EnergyManager.</p></div>');

    var frag = document.createDocumentFragment();
    frag.appendChild(form); frag.appendChild(mq); frag.appendChild(pr); frag.appendChild(pwCard); frag.appendChild(gridCard); frag.appendChild(consCard); frag.appendChild(rc);
    var bar = el('<div class="sw-savebar" hidden><span>Änderungen noch nicht gespeichert.</span><button class="sw-btn sw-big" id="f-save">Speichern</button></div>');
    frag.appendChild(bar);

    function mark() { bar.hidden = false; }
    form.addEventListener("input", mark); mq.addEventListener("input", mark); pr.addEventListener("input", mark); pwCard.addEventListener("input", mark); gridCard.addEventListener("input", mark); consCard.addEventListener("input", mark); rc.addEventListener("input", mark);
    function pf(id, d) { var x = parseFloat(String(pr.querySelector(id).value).replace(",", ".")); return isNaN(x) ? d : x; }
    bar.querySelector("#f-save").addEventListener("click", function (e) {
      var cfg = {
        mqtt_enabled: mq.querySelector("#f-mqtt").checked,
        topic: mq.querySelector("#f-topic").value.trim(),
        price_enabled: pr.querySelector("#f-pe").checked,
        bezug_aufschlag_ct: pf("#f-ba", 0),
        bezug_mwst_pct: pf("#f-bm", 20),
        lieferung_faktor: pf("#f-lf", 1),
        lieferung_aufschlag_ct: pf("#f-la", 0)
      };
      var windows = [];
      pwList.querySelectorAll(".sw-pwrow").forEach(function (row) {
        function g(sel) { return row.querySelector(sel).value.trim(); }
        function gn(sel) { var x = g(sel).replace(",", "."); if (x === "") return undefined; var n = parseFloat(x); return isNaN(n) ? undefined : n; }
        var w = { from: g(".pw-from"), to: g(".pw-to") };
        var nm = g(".pw-name"); if (nm) w.name = nm;
        var ba = gn(".pw-ba"); if (ba !== undefined) w.bezug_aufschlag_ct = ba;
        var bm = gn(".pw-bm"); if (bm !== undefined) w.bezug_mwst_pct = bm;
        var lf = gn(".pw-lf"); if (lf !== undefined) w.lieferung_faktor = lf;
        var la = gn(".pw-la"); if (la !== undefined) w.lieferung_aufschlag_ct = la;
        if (w.from || w.to) windows.push(w);
      });
      cfg.price_windows = windows;
      cfg.grid_enabled = gridCard.querySelector("#g-en").checked;
      cfg.grid_snap = gridCard.querySelector("#g-snap").checked;
      cfg.grid_area = gridCard.querySelector("#g-area").value;
      var ov = {};
      function gov(id, k) { var x = String(gridCard.querySelector(id).value).replace(",", ".").trim(); if (x !== "") { var n = parseFloat(x); if (!isNaN(n)) ov[k] = n; } }
      gov("#g-nn", "netznutzung_ct"); gov("#g-nv", "netzverlust_ct"); gov("#g-ea", "elektrizitaetsabgabe_ct");
      gov("#g-of", "oekostrom_foerderbeitrag_ct"); gov("#g-ga", "gebrauchsabgabe_ct"); gov("#g-me", "messentgelt_monat_eur");
      gov("#g-gp", "grundpauschale_jahr_eur"); gov("#g-op", "oekostrompauschale_jahr_eur");
      cfg.grid_override = ov;
      [form, consCard, gridCard].forEach(function (box) {
        box.querySelectorAll("[data-cfg]").forEach(function (x) { cfg[x.getAttribute("data-cfg")] = x.type === "checkbox" ? x.checked : (x.type === "number" ? (x.value.trim() || 0) : x.value.trim()); });
      });
      cfg.quellen = {};
      form.querySelectorAll(".sw-src").forEach(function (r) {
        var q = {}; r.querySelectorAll("[data-q]").forEach(function (x) { q[x.getAttribute("data-q")] = x.value.trim(); });
        q.teile = [];
        r.querySelectorAll(".sw-part").forEach(function (p) {
          if (p.getAttribute("data-uuid")) q.teile.push({ ms: p.getAttribute("data-ms"), uuid: p.getAttribute("data-uuid"), aus: p.querySelector("[data-p=aus]").value, name: p.querySelector("[data-p=name]").value });
        });
        cfg.quellen[r.getAttribute("data-src")] = q;
      });
      function rf(sel, d) { var x = parseFloat(String(rc.querySelector(sel).value).replace(",", ".")); return isNaN(x) ? d : x; }
      cfg.recommend_enabled = rc.querySelector("#r-en").checked;
      cfg.recommend_price_ct = rf("#r-pc", 20);
      cfg.recommend_pv_surplus_w = rf("#r-pv", 1400);
      e.target.disabled = true;
      api("save", { config: cfg }).then(function () { toast("Gespeichert"); return load(); })
        .catch(function (err) { toast(err.message, true); e.target.disabled = false; });
    });
    return frag;
  }

  // -------------------------------------------------------------- Loxone & App
  function loxone() {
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
      + '<a class="sw-btn" href="ajax.php?action=template&kind=mqtt">Virtueller UDP-Eingang (MQTT-Gateway)</a></div>'
      + '<div class="sw-link"><code>' + esc(valUrl) + '</code><button class="sw-btn" data-copy="' + esc(valUrl) + '">Kopieren</button></div>'
      + '<p class="sw-muted">Der HTTP-Eingang fragt diese Adresse alle 5 Minuten ab. Der UDP-Weg braucht das MQTT-Gateway und eingeschaltetes MQTT.</p></div>'));

    frag.appendChild(el('<div class="sw-card"><h3>Überschuss an den Energiemanager, Bezug an den Lastmanager</h3>'
      + "<p>Diese Werte der Vorlage passen direkt an die Parameter der Loxone-Bausteine. Ohne aktuelle Daten stehen sie auf Normalbetrieb.</p>"
      + '<div class="sw-tablewrap"><table><tbody>' + [["em_offset_kw", "Energiemanager „O“", "erlaubter Netzbezug, wenn Strom für Autos oder Warmwasser günstig ist, sonst 0"],
          ["em_min_soc_proz", "Energiemanager „MinSoc“", "hält oder füllt den Speicher, wenn es sich lohnt"], ["em_max_speicher_kw", "Energiemanager „MaxSpwr“", "Ladeleistung des Speichers"],
          ["lm_max_kw", "Lastmanager „MaxP“", "Bezugsgrenze, bei Leistungspreis oder in teuren Stunden niedriger"], ["ww_heizen_jetzt", "Warmwasserbereitung", "1 = jetzt aufheizen (z. B. auf ww_solltemp)"],
          ["heiz_anhebung_k", "Raumregelung oder Vorlauf-Sollwert", "+ vorheizen, 0 normal, − absenken"], ["ww_patrone_freigabe", "E-Patrone", "1 = Überschuss ist als Wärme mehr wert als eingespeist"]].map(function (x) {
          return "<tr><td><code>" + x[0] + "</code></td><td>" + esc(x[1]) + '</td><td class="sw-muted">' + esc(x[2]) + '</td><td class="n">' + (has(x[0]) ? fnum(val(x[0]), /_kw?$/.test(x[0]) ? 1 : 0) : "–") + "</td></tr>";
        }).join("") + '</tbody></table></div><p class="sw-muted">Verbinde sie über einen Schalter „Automatik“, damit du jederzeit auf feste Werte zurückkannst. Das schnelle Abschalten bei Überlast macht weiterhin der Lastmanager in Loxone.</p></div>'));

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
    root.innerHTML = "";
    var map = { overview: overview, settings: settings, loxone: loxone, log: logtab };
    root.appendChild((map[TAB] || overview)());
  }

  load();
})();
