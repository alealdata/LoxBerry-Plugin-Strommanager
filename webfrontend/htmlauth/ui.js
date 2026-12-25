/* Strommanager – web frontend (vanilla JS, no framework) */
"use strict";
(function () {
  var root = document.getElementById("sw-root");
  var toastEl = document.getElementById("sw-toast");
  var STATE = null, dirty = null;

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
    var s = STATE.status, now = STATE.now, cfg = STATE.config;
    var box, cls, msg;
    if (!cfg.pv_id || !cfg.user || !cfg.has_password) {
      cls = "warn"; msg = "<b>Noch nicht eingerichtet.</b> Bitte im Reiter <b>Einstellungen</b> Anlage, E-Mail und Passwort eintragen.";
    } else if (s.blocked) {
      cls = "bad"; msg = "<b>Abruf angehalten:</b> " + esc(s.blocked) + "<br>Nach dem Korrigieren der Zugangsdaten auf „Jetzt abrufen“ drücken.";
    } else if (!has("daten_ok") || !val("daten_ok")) {
      cls = "warn"; msg = "<b>Daten sind nicht aktuell.</b> " + (s.error ? esc(s.error) : "") + " Letzter Abruf " + ago(s.fetched, now) + ".";
    } else {
      cls = ""; var head = has("wetter_text") ? esc(val("wetter_text")) + ", " + fnum(val("temperatur")) + " °C" : "Daten aktuell";
      msg = "<b>" + head + "</b><br>Letzter Abruf " + ago(s.fetched, now) + " · PV-Prognose heute " + fnum(has("pv_prognose_heute_kwh") ? val("pv_prognose_heute_kwh") : val("ertrag_heute"), 1) + " kWh, morgen " + fnum(has("pv_prognose_morgen_kwh") ? val("pv_prognose_morgen_kwh") : val("ertrag_morgen"), 1) + " kWh.";
    }
    box = el('<div class="sw-state ' + cls + '">' + msg + "</div>");
    wrap.appendChild(box);

    if (STATE.mqtt_error) wrap.appendChild(el('<div class="sw-state warn">MQTT: ' + esc(STATE.mqtt_error) + "</div>"));
    if (STATE.prices_error) wrap.appendChild(el('<div class="sw-state warn">Börsenpreise: ' + esc(STATE.prices_error) + "</div>"));

    var adv = STATE.advice || [], ch = STATE.charts || {}, T = STATE.tarife || {}, cs = STATE.consumption || {};
    if (adv.length) {
      wrap.appendChild(el('<div class="sw-card"><h3>Was jetzt tun?</h3><div class="sw-tips">' + adv.map(function (t) {
        return '<div class="sw-tip' + (t.aktiv ? " on" : "") + '"><b>' + esc(t.titel) + "</b>" + esc(t.text) + "</div>";
      }).join("") + '</div><p class="sw-muted">Berechnet aus Strompreis, PV- und Verbrauchsprognose sowie Ladestand. Das Plugin schaltet nichts selbst.</p></div>'));
    } else if (cfg.advisor_enabled && has("boerse_ct")) {
      wrap.appendChild(el('<div class="sw-state warn"><b>Noch keine Empfehlungen.</b> Dafür braucht das Plugin mindestens 3 Tage Verbrauchshistorie aus Solar.web; sie wird beim Abruf automatisch geladen.</div>'));
    }

    function fig(label, key, digits, unit, cls) { return has(key) ? '<div class="sw-fig ' + (cls || "") + '"><span class="sw-muted">' + esc(label) + "</span><b>" + fnum(val(key), digits) + " " + esc(unit) + "</b></div>" : ""; }
    function card(title, inner) { return el('<div class="sw-card"><h3>' + title + "</h3>" + inner + "</div>"); }
    function figs() { return '<div class="sw-figs">' + Array.prototype.join.call(arguments, "") + "</div>"; }

    if (has("pv_w") || has("verbrauch_w") || has("batterie_soc")) {
      wrap.appendChild(card("Jetzt im Haus", figs(fig("PV", "pv_w", 0, "W", "sw-pv"), fig("Verbrauch", "verbrauch_w", 0, "W"),
        val("einspeisung_w") ? fig("Einspeisung", "einspeisung_w", 0, "W", "sw-exp") : fig("Bezug", "bezug_w", 0, "W", "sw-imp"),
        fig("Speicher", "batterie_soc", 0, "%", "sw-bat"))));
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

    if (has("produktion_heute") || has("produktion_monat") || has("produktion_jahr") || has("autark") || has("erloes_heute")) {
      var st = [];
      if (has("produktion_heute")) st.push('<div class="sw-fig sw-pv"><span class="sw-muted">Produktion heute</span><b>' + fnum(val("produktion_heute"), 1) + " kWh</b></div>");
      if (has("verbrauch_heute_kwh")) st.push('<div class="sw-fig"><span class="sw-muted">Verbrauch heute</span><b>' + fnum(val("verbrauch_heute_kwh"), 1) + " kWh</b></div>");
      if (has("autark")) st.push('<div class="sw-fig sw-exp"><span class="sw-muted">Autarkie</span><b>' + fnum(val("autark")) + " %</b></div>");
      if (has("erloes_heute")) st.push('<div class="sw-fig sw-exp"><span class="sw-muted">Erlös heute</span><b>' + fnum(val("erloes_heute"), 2) + " €</b></div>");
      if (has("produktion_monat")) st.push('<div class="sw-fig"><span class="sw-muted">Produktion Monat</span><b>' + fnum(val("produktion_monat")) + " kWh</b></div>");
      if (has("produktion_jahr")) st.push('<div class="sw-fig"><span class="sw-muted">Produktion Jahr</span><b>' + fnum(val("produktion_jahr")) + " kWh</b></div>");
      wrap.appendChild(el('<div class="sw-card"><h3>Gesamtstatistik</h3><div class="sw-figs">' + st.join("") + "</div></div>"));
    }

    var rows = STATE.meta.filter(function (m) { return has(m.key); })
      .map(function (m) { return "<tr><td>" + esc(m.label) + '</td><td class="n">' + (m.num ? fnum(val(m.key), /kWh|m\/s|mm/.test(m.unit) ? 1 : (/W|%|°|min/.test(m.unit) ? 0 : 2)) : esc(val(m.key))) + " " + esc(m.unit) + "</td></tr>"; });
    var all = el('<div class="sw-card"><h3>Alle Werte</h3><div class="sw-btns"><button class="sw-btn sw-big" id="sw-refresh">Jetzt abrufen</button></div><details><summary>Tabelle mit allen Werten anzeigen</summary><div class="sw-tablewrap"><table><tbody>' + (rows.join("") || '<tr><td class="sw-muted">Noch keine Werte</td></tr>') + "</tbody></table></div></details></div>");
    all.querySelector("#sw-refresh").addEventListener("click", function (e) {
      e.target.disabled = true; e.target.textContent = "Rufe ab …";
      api("refresh").then(function (d) { toast(d.error ? d.error : "Daten abgerufen", !!d.error); return load(); })
        .catch(function (err) { toast(err.message, true); e.target.disabled = false; e.target.textContent = "Jetzt abrufen"; });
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
    var form = el('<div class="sw-card"><h3>Zugang zu Solar.web</h3><div class="sw-form">'
      + field("Anlage (Adresse der Solarweb-Übersicht)", '<input class="sw-input" id="f-pv" value="' + esc(c.pv_id) + '" placeholder="…/PvSystem?pvSystemId=…">', "Im Browser bei Solar.web die Anlage öffnen und die ganze Adresse einfügen.")
      + field("Fronius E-Mail", '<input class="sw-input" id="f-user" value="' + esc(c.user) + '" autocomplete="username">')
      + field("Passwort", '<input class="sw-input" id="f-pass" type="password" placeholder="' + (c.has_password ? "•••••• (gespeichert)" : "Passwort") + '" autocomplete="current-password">', "Wird nur verschlüsselt an Fronius gesendet und lokal gespeichert.")
      + field("Abrufintervall (Minuten)", '<input class="sw-input" id="f-int" type="number" min="15" max="240" value="' + esc(c.interval) + '">', "Solar.web aktualisiert die Prognose etwa stündlich.")
      + "</div></div>");

    var mq = el('<div class="sw-card"><h3>MQTT</h3><div class="sw-form">'
      + field("", '<label class="sw-check"><input type="checkbox" id="f-mqtt"' + (c.mqtt_enabled ? " checked" : "") + "> Werte an das LoxBerry-MQTT-Gateway senden</label>")
      + field("MQTT-Topic", '<input class="sw-input" id="f-topic" value="' + esc(c.topic) + '">', "Themen heißen dann z. B. <code>" + esc(c.topic) + "/ertrag_heute</code>.")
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
      + '<div class="sw-btns"><button type="button" class="sw-btn" id="g-upd">Netzpreise aktualisieren</button></div>'
      + '<p class="sw-muted">Leere Felder übernehmen die Werte des Netzgebiets bzw. die Vorgaben. Gesamtpreis = (Börse + Energie-Aufschlag + Netznutzung + Netzverlust + Abgaben) × (1 + MwSt). Fixkosten (Messentgelt, Pauschalen) kommen als Monatsbetrag dazu. Bitte mit deiner Netzabrechnung abgleichen.</p></div>');
    var areaSel = gridCard.querySelector("#g-area"), nnIn = gridCard.querySelector("#g-nn");
    function setNnPh() { var o = areaSel.options[areaSel.selectedIndex]; var m = o && o.text.match(/\(([\d.,]+) ct\)/); nnIn.placeholder = m ? m[1] : "Gebiet"; }
    setNnPh();
    areaSel.addEventListener("change", setNnPh);
    gridCard.querySelector("#g-upd").addEventListener("click", updateTarife);

    var cs = STATE.consumption || {};
    var ing = [["presence", "Jemand zuhause (0/1)", "vom CentralPresence „Präsenz Zentral“"], ["persons", "Anzahl Personen zuhause", "optional"],
      ["load", "Gesamte Hauslast in kW", "Energieflussmonitor „Cpwr“; im Befehl <v.2> verwenden, sonst rundet Loxone auf ganze kW"],
      ["soc1", "Ladestand Auto 1 in %", ""], ["home1", "Auto 1 zuhause (0/1)", ""],
      ["soc2", "Ladestand Auto 2 in %", "nur ohne Stellantis-Plugin nötig"], ["home2", "Auto 2 zuhause (0/1)", "nur ohne Stellantis-Plugin nötig"]];
    var consCard = el('<div class="sw-card"><h3>Verbrauchstrend und Loxone-Eingaben</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="c-en"' + (c.consumption_enabled ? " checked" : "") + "> Hausverbrauch aus Historie, Anwesenheit und Autos vorhersagen</label>")
      + '<p class="sw-muted">Der Verbrauch der letzten 60 Tage kommt automatisch aus Solar.web' + (cs.days ? " (" + cs.days + " Tage geladen)" : "") + ". Loxone liefert Anwesenheit und Ladestand über <b>Virtuelle Ausgänge</b>:</p>"
      + ing.map(function (x) {
          var u = API_BASE + "?key=" + encodeURIComponent(c.key || "") + "&ingest=" + x[0] + "&value=" + (x[0] === "load" ? "<v.2>" : "<v>");
          return "<div><b>" + esc(x[1]) + "</b>" + (x[2] ? ' <span class="sw-muted">' + esc(x[2]) + "</span>" : "") + '<div class="sw-link"><code>' + esc(u) + '</code><button type="button" class="sw-btn" data-copy="' + esc(u) + '">Kopieren</button></div></div>';
        }).join("") + "</div>");
    var advCard = el('<div class="sw-card"><h3>Empfehlungen für Speicher und Autos</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="a-en"' + (c.advisor_enabled ? " checked" : "") + "> Handlungsempfehlungen berechnen</label>")
      + field("", '<label class="sw-check"><input type="checkbox" id="a-gc"' + (c.battery_grid_charge ? " checked" : "") + "> Speicher darf aus dem Netz geladen werden</label>")
      + '<div class="sw-form" style="margin-top:4px;">'
      + field("Speicherkapazität (kWh)", '<input class="sw-input" id="a-bk" type="number" step="0.1" value="' + esc(c.battery_kwh || "") + '" placeholder="' + esc(cs.batterie_kwh ? cs.batterie_kwh + " (ermittelt)" : "automatisch") + '">', "Leer = aus der Historie ermittelt.")
      + field("Reserve im Speicher (%)", '<input class="sw-input" id="a-bs" type="number" step="1" value="' + esc(c.battery_min_soc) + '">')
      + field("Lade-/Entladeleistung (kW)", '<input class="sw-input" id="a-bp" type="number" step="0.5" value="' + esc(c.battery_kw) + '">')
      + field("Abnutzung (ct je entladener kWh)", '<input class="sw-input" id="a-bw" type="number" step="0.5" value="' + esc(c.battery_wear_ct) + '">', "Verhindert Empfehlungen für winzige Preisunterschiede.")
      + field("Name Auto 1", '<input class="sw-input" id="a-n1" value="' + esc(c.car1_name) + '">') + field("Akku Auto 1 (kWh)", '<input class="sw-input" id="a-k1" type="number" step="0.1" value="' + esc(c.car1_kwh) + '">')
      + field("Name Auto 2", '<input class="sw-input" id="a-n2" value="' + esc(c.car2_name) + '">', "Bei installiertem Stellantis-Plugin automatisch.") + field("Akku Auto 2 (kWh)", '<input class="sw-input" id="a-k2" type="number" step="0.1" value="' + esc(c.car2_kwh) + '">', "Das Stellantis-Plugin liefert den Wert selbst.")
      + field("Ladeleistung der Wallbox (kW)", '<input class="sw-input" id="a-cp" type="number" step="0.1" value="' + esc(c.car_kw) + '">') + field("Autos fertig bis (HH:MM)", '<input class="sw-input" id="a-cr" value="' + esc(c.car_ready) + '">')
      + "</div>" + field("", '<label class="sw-check"><input type="checkbox" id="a-so"' + (c.solcast_enabled ? " checked" : "") + "> Prognose des Plugins PV Solcast NG verwenden (falls installiert)</label>") + "</div>");
    consCard.querySelectorAll("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () { var t = b.getAttribute("data-copy"); (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { toast("Kopiert"); }, function () { window.prompt("Adresse kopieren:", t); }); });
    });

    var rc = el('<div class="sw-card"><h3>Ladesignal für Loxone</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="r-en"' + (c.recommend_enabled ? " checked" : "") + "> Einfaches Ladesignal für die Wallbox berechnen (PV-Überschuss / günstiger Strom)</label>")
      + '<div class="sw-form" style="margin-top:4px;">'
      + field("Günstig-Schwelle (ct/kWh, Gesamtpreis)", '<input class="sw-input" id="r-pc" type="number" step="0.5" value="' + esc(nn(c.recommend_price_ct, 20)) + '">')
      + field("PV-Überschuss ab (W Einspeisung)", '<input class="sw-input" id="r-pv" type="number" step="100" value="' + esc(nn(c.recommend_pv_surplus_w, 1400)) + '">')
      + field("SOC-Ziel (%)", '<input class="sw-input" id="r-st" type="number" step="5" value="' + esc(nn(c.recommend_soc_target, 80)) + '">')
      + "</div>"
      + '<p class="sw-muted">Empfehlung = 2 (PV-Überschuss), wenn die Einspeisung ≥ Schwelle ist; sonst 1 (günstig), wenn der Ladeplan eines Autos jetzt läuft (ohne Ladeplan: Gesamtpreis ≤ Schwelle); sonst 0. Nur solange ein Auto-SOC unter dem Ziel liegt (oder kein SOC bekannt). Kommt als Loxone-Wert <code>laden_jetzt</code> / <code>laden_empfehlung</code> für Wallbox bzw. EnergyManager.</p></div>');

    var frag = document.createDocumentFragment();
    frag.appendChild(form); frag.appendChild(mq); frag.appendChild(pr); frag.appendChild(pwCard); frag.appendChild(gridCard); frag.appendChild(advCard); frag.appendChild(rc); frag.appendChild(consCard);
    var bar = el('<div class="sw-savebar" hidden><span>Änderungen noch nicht gespeichert.</span><button class="sw-btn sw-big" id="f-save">Speichern</button></div>');
    frag.appendChild(bar);

    function mark() { bar.hidden = false; }
    form.addEventListener("input", mark); mq.addEventListener("input", mark); pr.addEventListener("input", mark); pwCard.addEventListener("input", mark); gridCard.addEventListener("input", mark); consCard.addEventListener("input", mark); rc.addEventListener("input", mark); advCard.addEventListener("input", mark);
    function pf(id, d) { var x = parseFloat(String(pr.querySelector(id).value).replace(",", ".")); return isNaN(x) ? d : x; }
    bar.querySelector("#f-save").addEventListener("click", function (e) {
      var cfg = {
        pv_id: form.querySelector("#f-pv").value.trim(),
        user: form.querySelector("#f-user").value.trim(),
        interval: parseInt(form.querySelector("#f-int").value, 10) || 30,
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
      cfg.consumption_enabled = consCard.querySelector("#c-en").checked;
      function av(id) { return String(advCard.querySelector(id).value).trim(); }
      cfg.advisor_enabled = advCard.querySelector("#a-en").checked;
      cfg.battery_grid_charge = advCard.querySelector("#a-gc").checked;
      cfg.solcast_enabled = advCard.querySelector("#a-so").checked;
      cfg.battery_kwh = av("#a-bk") || 0; cfg.battery_min_soc = av("#a-bs"); cfg.battery_kw = av("#a-bp"); cfg.battery_wear_ct = av("#a-bw");
      cfg.car1_name = av("#a-n1"); cfg.car1_kwh = av("#a-k1"); cfg.car2_name = av("#a-n2"); cfg.car2_kwh = av("#a-k2"); cfg.car_kw = av("#a-cp"); cfg.car_ready = av("#a-cr");
      function rf(sel, d) { var x = parseFloat(String(rc.querySelector(sel).value).replace(",", ".")); return isNaN(x) ? d : x; }
      cfg.recommend_enabled = rc.querySelector("#r-en").checked;
      cfg.recommend_price_ct = rf("#r-pc", 20);
      cfg.recommend_pv_surplus_w = rf("#r-pv", 1400);
      cfg.recommend_soc_target = rf("#r-st", 80);
      var pw = form.querySelector("#f-pass").value;
      if (pw) cfg.password = pw;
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

    frag.appendChild(el('<div class="sw-card"><h3>Wetter in der Loxone-App</h3>'
      + "<p>Der eingebaute Wetterdienst lässt sich bei Miniserver Generation 2 ab Config 16 nicht mehr nachbilden (TLS-Zertifikatsprüfung). "
      + "Diese Seite bindest du stattdessen als <b>Weblink/Webseite</b> in der App ein:</p>"
      + '<div class="sw-link"><code>' + esc(pageUrl) + '</code><button class="sw-btn" data-copy="' + esc(pageUrl) + '">Kopieren</button>'
      + '<a class="sw-btn" href="' + esc(pageUrl) + '" target="_blank" rel="noopener">Öffnen</a></div>'
      + '<p class="sw-muted">Der Schlüssel in der Adresse schützt die Seite. Teile ihn nicht öffentlich.</p></div>'));

    frag.appendChild(el('<div class="sw-card"><h3>Werte als Virtuelle Eingänge</h3>'
      + "<p>Lädt die Vorlage für Loxone Config herunter. Alle Zahlenwerte (Prognose, Wetter, Energiefluss) kommen als Eingänge an.</p>"
      + '<div class="sw-btns"><a class="sw-btn sw-big" href="ajax.php?action=template&kind=http">Virtueller HTTP-Eingang</a>'
      + '<a class="sw-btn" href="ajax.php?action=template&kind=mqtt">Virtueller UDP-Eingang (MQTT-Gateway)</a></div>'
      + '<div class="sw-link"><code>' + esc(valUrl) + '</code><button class="sw-btn" data-copy="' + esc(valUrl) + '">Kopieren</button></div>'
      + '<p class="sw-muted">Der HTTP-Eingang fragt diese Adresse alle 5 Minuten ab. Der UDP-Weg braucht das MQTT-Gateway und eingeschaltetes MQTT.</p></div>'));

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
