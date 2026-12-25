# LoxBerry-Plugin Strommanager

Holt aus **Fronius Solar.web** die Wettervorhersage, die **PV-Ertragsprognose** (erwarteter Ertrag heute/morgen) und den **aktuellen Energiefluss** (PV, Verbrauch, Netz, Batterie, einzelne Verbraucher) und stellt alles Loxone bereit – als **Virtuelle Eingänge** (HTTP oder MQTT-Gateway) und als fertige **Wetterseite für die Loxone-App**. Dazu optional die **österreichischen Börsenpreise** (EPEX Spot Day-Ahead) für Bezug und Lieferung.

> Inoffizielles Community-Plugin. Nicht mit Fronius oder Loxone verbunden.

## Warum nicht der eingebaute Wetterdienst?

Bei **Miniserver Generation 2 ab Loxone Config 16** prüft der Miniserver beim Abruf von `weather.loxone.com` das TLS-Zertifikat. Ein eigener Wetterdienst lässt sich damit nicht mehr vortäuschen – das ist bewusst nicht umgangen. Dieses Plugin liefert die Werte deshalb als Virtuelle Eingänge und eine eigene Webseiten-Kachel in der App.

(Nur Miniserver **Gen 1** oder **Gen 2 bis einschließlich Config 15** könnten den klassischen Wetterdienst-Ersatz über DNS-Umleitung nutzen – das ist nicht Aufgabe dieses Plugins.)

## Werte

**Prognose & Produktion**
- Erwarteter Ertrag **heute** und **morgen** (kWh)
- Produktion heute / Monat / Jahr, Erlös heute

**Wetter**
- Jetzt: Temperatur, Lage (Code 0–9), Wind, Niederschlag, Einstrahlung, Sonnenauf-/untergang
- 9-Tage-Vorschau (Höchst-/Tiefstwert, Wetter je Tag)

**Energiefluss (live)**
- PV-Leistung, Hausverbrauch, Netz (Einspeisung/Bezug), Batterie (Leistung, Ladestand), Autarkie
- Jeder gemessene Verbraucher einzeln (z. B. Warmwasser, Heizung)
- Vorzeichen: Netz **> 0 = Bezug**, **< 0 = Einspeisung**; Batterie **> 0 = Entladen**, **< 0 = Laden**

**Börsenpreise Österreich** (optional, EPEX Spot über [aWATTar AT](https://www.awattar.at/), ohne Schlüssel)
- Börsenpreis jetzt / nächste Stunde, Tagestief / -hoch / -mittel, „günstig jetzt" (1/0)
- **Bezugspreis** = (Börse + Aufschlag) × (1 + MwSt / 100)
- **Lieferpreis** = Börse × Faktor + Auf-/Abschlag
- Die Auf-/Abschläge stellst du selbst ein, weil Netzkosten, Abgaben und Einspeiseverträge je Anbieter verschieden sind. Netto-Börsenpreis = reiner EPEX-Spot.
- **Zeitfenster** (optional): Für Hoch-/Niedertarif oder tageszeitabhängige Netzentgelte legst du Fenster an (z. B. 22:00–06:00), in denen eigene Auf-/Abschläge für Bezug und Lieferung gelten. Leere Felder übernehmen die Grundwerte, ein Fenster darf über Mitternacht reichen, das erste passende gewinnt. Das aktuell gültige Fenster steht als Wert `tarif_fenster` auch in Loxone bereit.

**Netzkosten & Gesamtpreis** (optional)
- Wählst du dein **Netzgebiet/Netzbetreiber**, rechnet das Plugin Netzentgelt, Netzverlust und Abgaben (Elektrizitätsabgabe, Ökostrom-Förderbeitrag, Gebrauchsabgabe) auf den Energiepreis und gibt den **Gesamtpreis** `gesamt_ct` (inkl. 20 % USt) aus, dazu `netzkosten_ct`, `abgaben_ct` und die monatlichen `fixkosten_monat_eur` (Messentgelt, Grund- und Ökostrompauschale).
- Formel: `gesamt = (Börse + Energie-Aufschlag + Netznutzung + Netzverlust + Abgaben) × (1 + MwSt)`.
- Die Netzpreise kommen aus einer mitgelieferten Tabelle (E-Control, Netzebene 7) und lassen sich pro Feld überschreiben. Enthalten sind **2026** und **2027** (SNE-T-V 2027); die Umstellung passiert automatisch am 1.1.2027. Der zeitabhängige **Niedertarif** (Sommer 10–16 Uhr, ab Oktober 2027 Winter 23–5 Uhr) wird berücksichtigt.
- **Aktualisierung:** Das Plugin prüft wöchentlich, ob in diesem Repository eine neuere Tabelle liegt; „Netzpreise aktualisieren" prüft sofort. Direkt bei der E-Control gibt es keine maschinenlesbare Quelle, neue Verordnungen werden deshalb hier eingepflegt.
- Annahme 2027: Erneuerbaren-Förderbeitrag und -Förderpauschale sind ausgesetzt (Nationalratsbeschluss Dezember 2026). Bitte mit der Netzabrechnung abgleichen.

**Preisverlauf:** Diagramme für gestern bis morgen (je Stunde) und die letzten 30 Tage (Tagesmittel), Bezug gesamt und Lieferung.

## Einrichtung

1. Plugin installieren, im Reiter **Einstellungen** die Adresse der Solar.web-Übersicht (mit `pvSystemId`), Fronius-E-Mail und Passwort eintragen. Optional die Börsenpreise aktivieren und deine Auf-/Abschläge setzen.
2. **Jetzt abrufen** drücken – die Werte und die Wetterseite werden erzeugt.
3. Im Reiter **Loxone & App**:
   - Vorlage für Virtuelle Eingänge herunterladen und in Loxone Config importieren (HTTP- oder UDP/MQTT-Variante), oder
   - die **Wetterseite** als Weblink in der App einbinden (Link aus dem Reiter kopieren und in Loxone Config als Weblink-Baustein / „Web Page" auf eine Visualisierungsseite legen).

## PV-Prognose

Ist das Plugin **PV Solcast NG** installiert, wird dessen Prognose (Stundenwerte, P10/P90) mit der von Fronius zusammengeführt. Beide werden mit dem Verhältnis Ist/Prognose der letzten zwei Tage korrigiert (`pv_korrektur_proz`), damit z. B. Schnee auf den Modulen nicht zu falschen Erwartungen führt.

## Verbrauchstrend

- Der Stundenverbrauch der letzten 60 Tage kommt aus **Solar.web** (schrittweise beim Abruf geladen, `history.json`). Eine Lernphase entfällt.
- Autoladen wird vom Grundverbrauch getrennt. Der Grundverbrauch folgt den letzten Tagen (Kälte, Ferien), das Autoladen dem üblichen Umfang, höchstens aber dem Bedarf der Autos zuhause.
- **Anwesenheit** von Personen und Autos: Das Plugin lernt, um wieviel der Verbrauch dabei abweicht. Loxone sendet sie per Virtuellem Ausgang (Adressen im Reiter Einstellungen): `presence`, `persons`, `load`, `soc1`, `home1`, `soc2`, `home2`.
- Die Treffsicherheit steht in der Übersicht. Einzelne Ladevorgänge lassen sich nur grob vorhersagen.

## Autos

Auto 1 kommt aus Loxone (`soc1`, `home1`). Auto 2 liest das Plugin direkt aus dem **Stellantis**-Plugin (Ladestand, Reichweite, Akku, zuhause, lädt), ersatzweise aus Loxone.

## Handlungsempfehlungen

- **Speicher** (`speicher_modus`): `0` Normalbetrieb, `1` halten, `2` aus dem Netz laden. Dafür wird für alle Stunden mit bekanntem Preis der günstigste Fahrplan berechnet und mit dem Normalbetrieb verglichen; unter 10 ct Vorteil bleibt es beim Normalbetrieb. Kapazität wird aus der Historie ermittelt, Reserve, Leistung und Abnutzung sind einstellbar.
- **Autos** (`auto1_laden_jetzt`, `auto2_laden_jetzt`, `…_laden_zeit`): günstigste Stunden bis zur eingestellten Uhrzeit, eigener PV-Überschuss zählt mit dem Lieferpreis.
- **Geräte** (`geraete_jetzt`, `geraete_zeit`): günstigstes 2-Stunden-Fenster.
- Hinweis bei negativem Lieferpreis. Das Plugin schaltet nichts selbst.

## Ladesignal

Aus Gesamtpreis/Börse, PV-Überschuss (aktuelle Einspeisung) und den Auto-SOC leitet das Plugin ein einfaches Signal fürs Lastmanagement ab:

- `laden_empfehlung` – `0` warten, `1` günstiger Netzstrom, `2` PV-Überschuss
- `laden_jetzt` – `1`/`0` für Wallbox bzw. EnergyManager
- `laden_quelle` / `laden_grund` – Quelle (PV/Netz) und Klartext-Begründung

Einstellbar sind die Günstig-Schwelle (ct/kWh Gesamtpreis), die PV-Überschuss-Schwelle (W Einspeisung) und das SOC-Ziel (%). Empfohlen wird nur, solange ein Auto unter dem SOC-Ziel liegt (oder kein SOC bekannt ist). PV-Überschuss hat Vorrang vor günstigem Netzstrom.

## Ausgabe an Loxone

- **HTTP (Virtual Input):** Der Miniserver ruft `webfrontend/html/api.php` ab (schlüsselgeschützt). Der Reiter liefert eine fertige Vorlage mit allen aktiven Werten.
- **MQTT:** Über das LoxBerry-MQTT-Gateway werden nur geänderte Werte unter `<topic>/<wert>` veröffentlicht; alle paar Stunden einmal vollständig.
- Der Abruf läuft per Cron (Intervall einstellbar, Standard 30 min). Börsenpreise werden separat etwa stündlich geholt, da sich die Day-Ahead-Liste nur einmal täglich ändert.

## Voraussetzungen

- LoxBerry **3.0** oder neuer
- Fronius-System in **Solar.web** mit Login (die gleiche Anmeldung wie auf solarweb.com)
- Für MQTT: LoxBerry-MQTT-Gateway aktiv; das Paket `python3-paho-mqtt` wird vom Plugin installiert
- Für den Live-Energiefluss ist ein in Solar.web sichtbares System nötig (Wechselrichter/Smart Meter online)

## Entwicklung / Tests

Die Logik steckt in `bin/` (reines Python 3, Standardbibliothek; MQTT über `paho`):
`client.py` (Login & Abruf), `weather.py` (Werteberechnung), `prices.py` (Börsen- und Netzpreise), `pv.py`, `consumption.py`, `vehicles.py`, `advisor.py` (Empfehlungen), `charts.py` (Diagramme), `page.py` (App-Seite), `solarweb.py` (CLI/Cron).

```
python tests/test_solarweb.py
```

Die Tests laufen gegen gespeicherte Solar.web-Antworten unter `tests/fixtures/` und brauchen keine Zugangsdaten. Die PHP-Weboberfläche wird dabei nicht ausgeführt.

Build (Windows, erzeugt `dist/*.zip` und `release.cfg`):

```
pwsh ./build.ps1
```

## Datenschutz & rechtliches

- Das Passwort geht nur verschlüsselt an `login.fronius.com`, wird lokal gespeichert (nur für den LoxBerry-Benutzer lesbar) und nie angezeigt; es steht nie in der Prozessliste.
- Es gibt **keine Captcha-Umgehung**: verlangt Fronius eins, hält das Plugin an und bittet um eine einmalige Browser-Anmeldung.
- Die verwendete Solar.web-Schnittstelle ist **nicht offiziell dokumentiert** und kann sich ändern. Die Nutzung muss zu deinem Fronius-Vertrag passen.
- Börsenpreise kommen von aWATTar (EPEX Spot). Ob die berechneten Bezugs-/Lieferpreise zu deinem Stromvertrag passen, prüfst du selbst.
- „Fronius", „Solar.web" und „Loxone" sind Marken der jeweiligen Inhaber. Dieses Plugin steht in keiner Verbindung zu ihnen.

Lizenz: MIT (siehe LICENSE).
