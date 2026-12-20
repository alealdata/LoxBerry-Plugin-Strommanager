/* Solarweb Wetter – web frontend (vanilla JS, no framework) */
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
      if (has("bezug_ct")) pf.push('<div class="sw-fig sw-imp"><span class="sw-muted">Bezug</span><b>' + fnum(val("bezug_ct"), 1) + " ct</b></div>");
      if (has("lieferung_ct")) pf.push('<div class="sw-fig sw-exp"><span class="sw-muted">Lieferung</span><b>' + fnum(val("lieferung_ct"), 1) + " ct</b></div>");
      pf.push('<div class="sw-fig"><span class="sw-muted">Börse</span><b>' + fnum(val("boerse_ct"), 2) + " ct</b></div>");
      if (has("boerse_guenstig")) pf.push('<div class="sw-fig"><span class="sw-muted">Lage</span><b>' + (val("boerse_guenstig") ? "günstig" : "teuer") + "</b></div>");
      wrap.appendChild(el('<div class="sw-card"><h3>Strompreis (Börse Österreich)</h3><div class="sw-figs">' + pf.join("") + '</div><p class="sw-muted">Netto-Börsenpreis (EPEX Spot); Bezug/Lieferung mit deinen Auf-/Abschlägen.</p></div>'));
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

    var frag = document.createDocumentFragment();
    frag.appendChild(form); frag.appendChild(mq); frag.appendChild(pr); frag.appendChild(pwCard);
    var bar = el('<div class="sw-savebar" hidden><span>Änderungen noch nicht gespeichert.</span><button class="sw-btn sw-big" id="f-save">Speichern</button></div>');
    frag.appendChild(bar);

    function mark() { bar.hidden = false; }
    form.addEventListener("input", mark); mq.addEventListener("input", mark); pr.addEventListener("input", mark); pwCard.addEventListener("input", mark);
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
