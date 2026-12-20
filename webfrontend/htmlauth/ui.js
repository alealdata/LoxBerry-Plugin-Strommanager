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
      msg = "<b>" + head + "</b><br>Letzter Abruf " + ago(s.fetched, now) + " · Prognose heute " + fnum(val("ertrag_heute"), 1) + " kWh, morgen " + fnum(val("ertrag_morgen"), 1) + " kWh.";
    }
    box = el('<div class="sw-state ' + cls + '">' + msg + "</div>");
    wrap.appendChild(box);

    if (STATE.mqtt_error) wrap.appendChild(el('<div class="sw-state warn">MQTT: ' + esc(STATE.mqtt_error) + "</div>"));
    if (STATE.prices_error) wrap.appendChild(el('<div class="sw-state warn">Börsenpreise: ' + esc(STATE.prices_error) + "</div>"));

    if (has("pv_w") || has("verbrauch_w") || has("batterie_soc")) {
      var figs = [];
      if (has("pv_w")) figs.push('<div class="sw-fig sw-pv"><span class="sw-muted">PV</span><b>' + fnum(val("pv_w")) + " W</b></div>");
      if (has("verbrauch_w")) figs.push('<div class="sw-fig"><span class="sw-muted">Verbrauch</span><b>' + fnum(val("verbrauch_w")) + " W</b></div>");
      if (val("einspeisung_w")) figs.push('<div class="sw-fig sw-exp"><span class="sw-muted">Einspeisung</span><b>' + fnum(val("einspeisung_w")) + " W</b></div>");
      else if (has("bezug_w")) figs.push('<div class="sw-fig sw-imp"><span class="sw-muted">Bezug</span><b>' + fnum(val("bezug_w")) + " W</b></div>");
      if (has("batterie_soc")) figs.push('<div class="sw-fig sw-bat"><span class="sw-muted">Batterie</span><b>' + fnum(val("batterie_soc")) + " %</b></div>");
      wrap.appendChild(el('<div class="sw-card"><h3>Jetzt im Haus</h3><div class="sw-figs">' + figs.join("") + "</div></div>"));
    }

    if (has("boerse_ct")) {
      var pf = [];
      if (has("gesamt_ct")) pf.push('<div class="sw-fig sw-imp"><span class="sw-muted">Gesamt (inkl. Netz &amp; Abgaben)</span><b>' + fnum(val("gesamt_ct"), 1) + " ct</b></div>");
      if (has("bezug_ct")) pf.push('<div class="sw-fig"><span class="sw-muted">Energie (Bezug)</span><b>' + fnum(val("bezug_ct"), 1) + " ct</b></div>");
      if (has("lieferung_ct")) pf.push('<div class="sw-fig sw-exp"><span class="sw-muted">Lieferung</span><b>' + fnum(val("lieferung_ct"), 1) + " ct</b></div>");
      pf.push('<div class="sw-fig"><span class="sw-muted">Börse</span><b>' + fnum(val("boerse_ct"), 2) + " ct</b></div>");
      if (has("boerse_guenstig")) pf.push('<div class="sw-fig"><span class="sw-muted">Lage</span><b>' + (val("boerse_guenstig") ? "günstig" : "teuer") + "</b></div>");
      if (has("netzkosten_ct")) pf.push('<div class="sw-fig"><span class="sw-muted">Netzkosten</span><b>' + fnum(val("netzkosten_ct"), 2) + " ct</b></div>");
      if (has("abgaben_ct")) pf.push('<div class="sw-fig"><span class="sw-muted">Abgaben</span><b>' + fnum(val("abgaben_ct"), 2) + " ct</b></div>");
      if (has("fixkosten_monat_eur")) pf.push('<div class="sw-fig"><span class="sw-muted">Fixkosten</span><b>' + fnum(val("fixkosten_monat_eur"), 2) + " €/Mon</b></div>");
      wrap.appendChild(el('<div class="sw-card"><h3>Strompreis (Börse Österreich)</h3><div class="sw-figs">' + pf.join("") + '</div><p class="sw-muted">Netto-Börsenpreis (EPEX Spot); Gesamtpreis inkl. Netzentgelt, Abgaben und USt.</p></div>'));
    }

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
    var card = el('<div class="sw-card"><h3>Alle Werte</h3><div class="sw-btns"><button class="sw-btn sw-big" id="sw-refresh">Jetzt abrufen</button></div><div class="sw-tablewrap"><table><tbody>' + (rows.join("") || '<tr><td class="sw-muted">Noch keine Werte</td></tr>') + "</tbody></table></div></div>");
    card.querySelector("#sw-refresh").addEventListener("click", function (e) {
      e.target.disabled = true; e.target.textContent = "Rufe ab …";
      api("refresh").then(function (d) { toast(d.error ? d.error : "Daten abgerufen", !!d.error); return load(); })
        .catch(function (err) { toast(err.message, true); e.target.disabled = false; e.target.textContent = "Jetzt abrufen"; });
    });
    wrap.appendChild(card);
    return wrap;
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
      + field("Netzgebiet / Netzbetreiber", '<select class="sw-input" id="g-area">' + opts + "</select>", "Werte aus E-Control SNE-V, Stand " + esc(T.stand || "?") + '. Mit „Tarife aktualisieren" neu laden.')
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
      + '<div class="sw-btns"><button type="button" class="sw-btn" id="g-upd">Tarife aktualisieren</button></div>'
      + '<p class="sw-muted">Leere Felder übernehmen die Werte des Netzgebiets bzw. die Vorgaben. Gesamtpreis = (Börse + Energie-Aufschlag + Netznutzung + Netzverlust + Abgaben) × (1 + MwSt). Fixkosten (Messentgelt, Pauschalen) kommen als Monatsbetrag dazu. Bitte mit deiner Netzabrechnung abgleichen.</p></div>');
    var areaSel = gridCard.querySelector("#g-area"), nnIn = gridCard.querySelector("#g-nn");
    function setNnPh() { var o = areaSel.options[areaSel.selectedIndex]; var m = o && o.text.match(/\(([\d.,]+) ct\)/); nnIn.placeholder = m ? m[1] : "Gebiet"; }
    setNnPh();
    areaSel.addEventListener("change", setNnPh);
    gridCard.querySelector("#g-upd").addEventListener("click", function (ev) {
      ev.target.disabled = true;
      api("update_tarife").then(function (r) { toast("Tarife aktualisiert (Stand " + (r.stand || "?") + ", " + (r.gebiete || 0) + " Gebiete)"); return load(); })
        .catch(function (e) { toast(e.message, true); ev.target.disabled = false; });
    });

    var cs = STATE.consumption || null;
    var consStatus = !c.consumption_enabled ? ""
      : (!cs ? "Aktiviert – beim nächsten 5-Minuten-Lauf beginnt die Aufzeichnung."
             : (cs.have_live ? "" : "Noch keine Live-Werte von Loxone empfangen. ")
               + (cs.lernphase ? ("Lernphase: " + (cs.days || 0) + " von 7 Tagen gelernt (" + (cs.samples || 0) + " Messpunkte).")
                               : ((cs.days || 0) + " Tage gelernt, " + (cs.samples || 0) + " Messpunkte – Prognose aktiv.")));
    var ingP = API_BASE + "?key=" + encodeURIComponent(c.key || "") + "&ingest=presence&value=<v>";
    var ingL = API_BASE + "?key=" + encodeURIComponent(c.key || "") + "&ingest=load&value=<v>";
    var consCard = el('<div class="sw-card"><h3>Verbrauchsprognose (Anwesenheit)</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="c-en"' + (c.consumption_enabled ? " checked" : "") + "> Hausverbrauch aus Anwesenheit lernen und vorhersagen</label>")
      + (consStatus ? '<p class="sw-muted">' + esc(consStatus) + "</p>" : "")
      + "<p>Loxone sendet zwei Werte an das Plugin – lege dafür zwei <b>Virtuelle Ausgänge</b> an (Senden bei Änderung):</p>"
      + '<div class="sw-link"><code>' + esc(ingP) + '</code><button type="button" class="sw-btn" data-copy="' + esc(ingP) + '">Kopieren</button></div>'
      + '<p class="sw-muted">Anwesenheit 0/1 – vom CentralPresence „Präsenz Zentral".</p>'
      + '<div class="sw-link"><code>' + esc(ingL) + '</code><button type="button" class="sw-btn" data-copy="' + esc(ingL) + '">Kopieren</button></div>'
      + '<p class="sw-muted">Gesamte Hauslast in kW – vom Energieflussmonitor, Ausgang „Cpwr". &lt;v&gt; sendet den Zahlenwert. Die Prognose braucht ein paar Tage Daten (bis dahin „Lernphase").</p></div>');
    consCard.querySelectorAll("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () { var t = b.getAttribute("data-copy"); (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { toast("Kopiert"); }, function () { window.prompt("Adresse kopieren:", t); }); });
    });

    var rc = el('<div class="sw-card"><h3>Ladeempfehlung</h3>'
      + field("", '<label class="sw-check"><input type="checkbox" id="r-en"' + (c.recommend_enabled ? " checked" : "") + "> Ladeempfehlung berechnen (PV-Überschuss / günstiger Strom)</label>")
      + '<div class="sw-form" style="margin-top:4px;">'
      + field("Günstig-Schwelle (ct/kWh, Gesamtpreis)", '<input class="sw-input" id="r-pc" type="number" step="0.5" value="' + esc(nn(c.recommend_price_ct, 20)) + '">')
      + field("PV-Überschuss ab (W Einspeisung)", '<input class="sw-input" id="r-pv" type="number" step="100" value="' + esc(nn(c.recommend_pv_surplus_w, 1400)) + '">')
      + field("SOC-Ziel (%)", '<input class="sw-input" id="r-st" type="number" step="5" value="' + esc(nn(c.recommend_soc_target, 80)) + '">')
      + "</div>"
      + '<p class="sw-muted">Empfehlung = 2 (PV-Überschuss), wenn die Einspeisung ≥ Schwelle ist; sonst 1 (günstig), wenn der Gesamtpreis ≤ Schwelle ist; sonst 0. Nur solange ein Auto-SOC unter dem Ziel liegt (oder kein SOC bekannt). Kommt als Loxone-Wert <code>laden_jetzt</code> / <code>laden_empfehlung</code> für Wallbox bzw. EnergyManager.</p></div>');

    var frag = document.createDocumentFragment();
    frag.appendChild(form); frag.appendChild(mq); frag.appendChild(pr); frag.appendChild(pwCard); frag.appendChild(gridCard); frag.appendChild(consCard); frag.appendChild(rc);
    var bar = el('<div class="sw-savebar" hidden><span>Änderungen noch nicht gespeichert.</span><button class="sw-btn sw-big" id="f-save">Speichern</button></div>');
    frag.appendChild(bar);

    function mark() { bar.hidden = false; }
    form.addEventListener("input", mark); mq.addEventListener("input", mark); pr.addEventListener("input", mark); pwCard.addEventListener("input", mark); gridCard.addEventListener("input", mark); consCard.addEventListener("input", mark); rc.addEventListener("input", mark);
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
      cfg.grid_area = gridCard.querySelector("#g-area").value;
      var ov = {};
      function gov(id, k) { var x = String(gridCard.querySelector(id).value).replace(",", ".").trim(); if (x !== "") { var n = parseFloat(x); if (!isNaN(n)) ov[k] = n; } }
      gov("#g-nn", "netznutzung_ct"); gov("#g-nv", "netzverlust_ct"); gov("#g-ea", "elektrizitaetsabgabe_ct");
      gov("#g-of", "oekostrom_foerderbeitrag_ct"); gov("#g-ga", "gebrauchsabgabe_ct"); gov("#g-me", "messentgelt_monat_eur");
      gov("#g-gp", "grundpauschale_jahr_eur"); gov("#g-op", "oekostrompauschale_jahr_eur");
      cfg.grid_override = ov;
      cfg.consumption_enabled = consCard.querySelector("#c-en").checked;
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
