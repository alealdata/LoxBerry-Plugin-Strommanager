# LoxBerry-Plugin Strommanager

Berechnet aus **Strompreis, PV-Prognose, Verbrauchstrend und Speicherständen** konkrete Empfehlungen für Hausspeicher, Warmwasser, E-Autos und Geräte. Die Ergebnisse gehen an Loxone – so aufbereitet, dass sie sich an **Energiemanager** und **Lastmanager** anbinden lassen – und auf eine fertige Seite für die Loxone-App.

**[▶ Demo ansehen](https://alealdata.github.io/LoxBerry-Plugin-Strommanager/)** – die komplette Oberfläche zum Ausprobieren im Browser, mit einem erfundenen Haus, ohne Installation.

> Inoffizielles Community-Plugin, nicht mit Loxone, Fronius oder E-Control verbunden. Das Plugin schaltet nichts selbst.

## Umstieg von 0.8 auf 0.9

- **Fronius Solar.web entfällt.** Zugangsdaten und Sitzung werden beim Update gelöscht, die Verbrauchshistorie und die Gesamtproduktion bleiben erhalten.
- Die Messwerte kommen jetzt von deinen Geräten. **Zuerst die Quellen einrichten** (siehe unten), sonst fehlen aktuelle Werte und die Historie bekommt eine Lücke.
- Die Einzelverbraucher aus Solar.web (`last_…`) gibt es nicht mehr. Dafür: Wärmepumpen, Warmwasser und Autoladen.

## Einrichtung

1. Plugin installieren und unter **Einstellungen** auf „Passende Bausteine übernehmen“ klicken oder die **Gerätesuche** starten. Jedes Gerät hat eine eigene Kachel; dort lässt sich die Quelle jedes Werts ändern.
2. Unter „Wann laden?“ PV-Überschuss und Preisgrenze einstellen, unter „Strompreis“ Netzgebiet und Aufschläge deines Vertrags. Dazu die Daten von Speicher, Warmwasser und Autos eintragen.
3. Unter **Loxone & App** die Vorlage für Virtuelle Eingänge (HTTP, MQTT oder UDP) herunterladen und die App-Seite als Weblink einbinden.

### Geräte und Quellen

| Gerät | Werte (`ingest=`) |
|---|---|
| Netz | `grid` Leistung (+ Bezug, − Lieferung), `limit` max. Bezugsleistung, `load` Hausverbrauch |
| PV | `pv` Leistung |
| Speicher | `soc` Ladestand |
| Warmwasser | `ww` Temperatur, `wwpower` Leistung; Wärmezähler (nur Loxone-Zähler mit Aufzeichnung) |
| Wärmepumpen | `wp1`, `wp2` Leistung, `heizvl` Vorlauf, `heizrl` Rücklauf, `raum` Raumtemperatur; Wärmezähler (nur Loxone-Zähler mit Aufzeichnung) |
| E-Autos | `soc1`, `home1`, `ziel1`, `soc2`, `home2`, `ziel2`, `autos` Ladeleistung |
| Haushaltsgeräte | `waschen` Leistung von Waschmaschine, Trockner und Geschirrspüler zusammen |
| Anwesenheit | `presence`, `persons` |

- **Loxone-Baustein auswählen** (am einfachsten): Das Plugin liest die Struktur deines Miniservers und bietet alle Bausteine samt Ausgängen zur Auswahl an, passende werden vorgeschlagen. Gelesen wird jede Minute mit dem Zugang, der in LoxBerry eingetragen ist; in Loxone Config ist nichts zu ändern. Sichtbar sind Bausteine, die dieser Benutzer in der Loxone-App sehen darf. Wärmepumpen, Haushaltsgeräte, Autos und Personen lassen sich aus mehreren Bausteinen addieren.
- **Loxone per Virtuellem Ausgang:** Ein Virtueller Ausgang schickt den Wert bei jeder Änderung an die angezeigte Adresse. Am genauesten für die Viertelstunden-Spitzen.
  Solange die Übersicht oder die App-Seite offen ist, werden Energiefluss und Gerätekacheln zusätzlich alle 10 Sekunden gelesen. Empfehlungen, Pläne und MQTT rechnen weiter alle 5 Minuten; die offene Seite übernimmt sie dann von selbst.
- **MQTT** und **HTTP:** Das Plugin liest alle 5 Minuten, wahlweise ein Feld aus einer JSON-Antwort. Bei MQTT muss der Wert „retained" sein. Für die Viertelstunden-Spitzen ist das zu ungenau.
- **Gerätesuche:** findet im Heimnetz (/24) Shelly Gen1–4, go-e, Fronius, OpenDTU, Tasmota, my-PV und HeishaMon samt Messwerten und übernimmt sie als HTTP-Quelle. Es wird nur gelesen, der Miniserver wird ausgelassen. Geräte mit offenem Modbus TCP werden angezeigt, aber nicht direkt gelesen.
- **Plugin Stellantis:** Ladestand und Standort von Opel, Peugeot, Citroën, Fiat.
- **Namen:** Speicher, Warmwasser, Wärmepumpen und Autos heißen wie ihr Loxone-Baustein, das Gerät aus der Gerätesuche oder das Auto im Stellantis-Plugin. Ein eigener Name geht vor.
- Leistungen in **kW**; für Watt den Faktor `0,001` eintragen.

## Stromkosten und Ersparnis

- **Erwartete Kosten** für heute und morgen (`kosten_erwartet_…`), bisherige Kosten je Tag und Monat. Netzbezug zum Preis jeder Stunde, ohne Grundgebühr.
- **Ersparnis je Gerät** (`ersparnis_heute_eur`, `ersparnis_monat_eur`): Autos, Warmwasser und Wärmepumpen gegenüber denselben kWh aus dem Netz zum Durchschnittspreis des Tages. Sonne, Speicher und günstige Stunden zählen mit.
- **Ersparnis des Fahrplans** (`plan_ersparnis_eur`): gegenüber sofortigem Einschalten, beim Warmwasser gegenüber den üblichen Heizzeiten. Kostet der Plan mehr, weil er die Viertelstundenspitze klein hält, steht das dabei.
- **All-in-Preise:** Fahrplan und Preiszonen rechnen mit Energie samt Aufschlag, Netz, Abgaben und USt und zeigen die Aufteilung. Die Grundgebühren stehen im Fahrplan als eigene Zeile, anteilig für die gezeigten Stunden. Aufschlag und Grundgebühr des Lieferanten unter **Einstellungen → Strompreis** eintragen, sonst ist der Preis zu niedrig.
- **Kostenwarnung** (`kosten_warnung`, `kosten_warnung_text`): wenn der Tag mindestens 1 € und 20 % teurer wird als am Morgen erwartet, mit den größten Ursachen.

## Lastmanager

- Mittelwert der laufenden **Viertelstunde**, erwarteter Endwert und noch freie Leistung (`leistung_…`), Ampel `last_stufe` (0 frei, 1 knapp, 2 über der Grenze).
- Tages- und Monatsspitze, erwartete Spitze heute und morgen. Tage ohne eigene Messung zeigen die höchste Stunde.
- Alle Ladepläne und die Verbrauchsprognose bleiben unter der maximalen Bezugsleistung. Verschobenes Autoladen erscheint in der Prognose zur späteren Stunde.
- **Leistungspreis:** Mit „Netztarif mit Leistungsmessung" rechnet das Plugin die Kosten der Monatsspitze und lädt langsamer, wenn eine neue Spitze teurer käme als die günstige Stunde bringt. Regeln laut [Netzentgelt-Check der E-Control](https://check.stromnetztarife.at/): Es zählt die höchste Viertelstunde des Monats, mindestens 2 kW; der höhere Preis gilt nur für den Teil über 10 kW.
- **Neues Netzentgelt:** gilt ab 1.7.2027 in Kärnten und Klagenfurt, ab 1.10.2027 in Salzburg, ab 1.1.2028 in den übrigen Gebieten (Kleinwalsertal ab 1.7.2028). Die Übersicht vergleicht es mit dem alten Tarif. Die Preise für 2028 stammen aus dem Begutachtungsentwurf und können sich ändern.

## Betriebsmodus

- **Kostenoptimiert:** Speicher, Warmwasser und Autos nutzen auch günstigen Netzstrom, wenn es sich lohnt.
- **Max. Autarkie:** Alles folgt der Sonne. Der Speicher lädt nie aus dem Netz. Autos bekommen Netzstrom nur bis zum einstellbaren Mindestladestand (Standard 40 %), Warmwasser nur unter der Mindesttemperatur.
- Wert für Loxone: `betriebsmodus` (0 Kosten, 1 Autarkie).

## Stromrechnung

- Rechnet Monat, Abrechnungsjahr und Folgejahr hoch: Energie, Grundgebühr des Lieferanten, Netz, Leistungspreis, Abgaben, USt und Einspeiseerlös (`rechnung_…`).
- Gemessene Stunden zählen mit ihrem echten Preis. Fehlende Tage schätzt das Plugin aus Verbrauch, Heizbedarf, PV-Ertrag und den Börsenpreisen desselben Monats im letzten Jahr.
- Die Auswahl des Stromlieferanten trägt Grundgebühr und Aufschlag von 28 Stundentarifen ein (Stand siehe Einstellungen). Bitte mit dem eigenen Vertrag vergleichen; Rabatte, Boni und Fixpreistarife sind nicht berücksichtigt.
- Am genauesten wird es mit Netzbezug und Einspeisung aus der letzten Jahresabrechnung.

## Anbindung an Energiemanager und Lastmanager

| Wert | Ziel in Loxone |
|---|---|
| `em_offset_kw` | Energiemanager `O`: erlaubter Netzbezug in günstigen Stunden, sonst 0 |
| `em_min_soc_proz` | Energiemanager `MinSoc`: hält oder füllt den Speicher |
| `em_max_speicher_kw` | Energiemanager `MaxSpwr` |
| `lm_max_kw` | Lastmanager `MaxP` |
| `ww_heizen_jetzt`, `ww_solltemp` | Warmwasserbereitung |
| `ww_patrone_freigabe` | Heizstab |

### Wallbox nach Ladeplan

`wb_eco_kw` ist die Ladeleistung, die der Plan für diese Stunde vorsieht (sonst 0), `wb_max_kw` die Obergrenze: im Plan dieselbe Leistung, außerhalb 0, ohne verlässlichen Plan die volle Leistung. Den Sonnenstrom ergänzt Loxone selbst, weil es ihn sekundengenau kennt:

| Eingang am Wallbox Manager | Baustein Formel |
|---|---|
| `Peco` | `MAX(I1;I2)` mit I1 = Überschuss, I2 = `wb_eco_kw` |
| `Pmax` | `MIN(I1;MAX(I2;I3))` mit I1 = bisheriger Wert (z. B. Lastmanager), I2 = Überschuss, I3 = `wb_max_kw` |

Sieh eine Taste „Sofort laden" vor, die `Pmax` auf den bisherigen Wert schaltet, und überwache `lebenszeichen` (ändert sich alle 5 Minuten). Schritt für Schritt steht es im Reiter „Loxone & App".

Bei veralteten Messwerten gibt das Plugin neutrale Werte aus. Fällt der LoxBerry ganz aus, behält Loxone den letzten Wert: die Anbindung deshalb über einen Schalter „Automatik" führen und `alter_min` überwachen.

## Warmwasser als Speicher

Aus Inhalt, Mindest- und Höchsttemperatur berechnet das Plugin die gespeicherte und die noch mögliche Wärmemenge, lernt den täglichen Verbrauch aus dem Temperaturverlauf und legt die Heizzeit in die günstigsten Stunden (eigener Überschuss zählt mit dem Lieferpreis). Unter der Mindesttemperatur wird immer geheizt. Der Hygieneschutz (Legionellen) bleibt Aufgabe der Heizungsregelung.

Wie viel Strom 1 °C mehr im Speicher braucht, misst das Plugin aus Speichertemperatur und Strom der letzten 35 Tage (`ww_kwh_je_grad`). Bis genug Daten da sind, rechnet es mit Speichergröße und Arbeitszahl.

**Verbrauch nach Anwesenheit:** Gelernt wird je Stunde, wie stark der Speicher durch Zapfen und Stillstand abkühlt, getrennt nach Werktagen und freien Tagen (Wochenende, österreichische Feiertage). Ist niemand zuhause, zählt nur der Stillstand. Mit der Quelle `persons` ändert sich der gezapfte Teil mit der Personenzahl. Daraus folgen der Heizplan, `ww_reicht_h`, `ww_prognose_24h_kwh` und `ww_prognose_morgen_kwh`.

## Heizung nach Außentemperatur

Mit der Stundenvorhersage aus **Weather4Lox** (an den aktuellen Messwert angeglichen) berechnet das Plugin den Strombedarf der Heizung je Stunde, für 24 Stunden und für morgen.

**Heizkennlinie:** Je Tag gehört zum gemessenen Strom der Wärmepumpe (kWh) das Tagesmittel der Außentemperatur. Daraus lernt das Plugin, unter welcher Temperatur geheizt wird (`heiz_grenze_gelernt`) und wie viel Strom jedes Grad kälter kostet (`heiz_je_grad_kwh`). Die Prognose wird mit den letzten sieben Tagen abgeglichen. Zeichnet der gewählte Loxone-Zähler seinen Stand auf (Statistik), werden die letzten Monate einmal übernommen und danach täglich ergänzt. Sonst dauert das Lernen sieben Tage; bis dahin gilt der Wert aus dem Verbrauchstrend. Mit Kennlinie rechnet auch die Verbrauchsprognose die Heizung getrennt vom übrigen Haus.

**Werte aus Loxone übernehmen:** Kennt der Miniserver einen Wert genauer als die Einstellungen, schlägt das Plugin ihn unter „Messwerte aus Loxone“ vor: Ladeleistung der Wallbox, Warmwasser-Solltemperatur, Arbeitszahlen aus Wärme- und Stromzähler, Bezug und Lieferung im Jahr. Übernommen wird erst nach „Werte übernehmen“ und Speichern.

**Raumtemperatur:** Mit einem oder mehreren Raumfühlern als Quelle wird ab `raum_max` (Standard 24 °C) nicht mehr vorgeheizt, im letzten Grad darunter weniger.

**Haus ohne Heizung:** Das Plugin lernt, wie schnell das Haus auskühlt, und sagt mit Außentemperatur- und PV-Vorhersage voraus, wie warm es ohne Heizung bleibt: `haus_temp_12h`, `haus_temp_24h`, `haus_aenderung_24h`, `haus_haelt_h`, `haus_haelt_bis` (bis zur eingestellten Mindesttemperatur), `haus_traegheit_h` und `aussen_trend_24h`. Es braucht dafür etwa drei Wochen Daten: Heizungsstrom mit gelernter Kennlinie, Raumtemperatur (am besten ein Raumregler „Zentral“ mit Aufzeichnung in Loxone, sonst sammelt das Plugin selbst) und Außentemperatur (Aufzeichnung in Loxone, sonst Weather4Lox). Aufzeichnungen liest es einmal täglich. Verwendet wird das Ergebnis nur, wenn es unbekannte Zeiträume besser vorhersagt als „bleibt gleich“. Es ist eine Information; der Heizplan ändert sich dadurch nicht.

**Absenken oder durchheizen?** Mit der gelernten Trägheit vergleicht das Plugin eine Heizpause (nachts, tagsüber, zwei Tage) mit Durchheizen, jeweils bis das Haus wieder gleich warm ist: gesparter Wärmeverlust gegen Mehrbedarf beim Aufheizen. Werte: `absenkung_nacht` (1 spart, 0 unsicher, −1 lohnt sich nicht), `absenkung_nacht_kwh`, `absenkung_ab_h` (ab dieser Dauer lohnt es sich), `absenkung_text`. Annahme: je °C wärmerem Vorlauf sinkt die Arbeitszahl um 2,5 %. Wie stark der Vorlauf steigt, lernt das Plugin aus Vorlauf, Raumtemperatur und Leistung, bis dahin rechnet es mit einer Spanne. Aufgeheizt wird nach einer kurzen Pause bis zur nächsten, sonst in 24 Stunden oder höchstens der halben Pausendauer. Unter 3 % Ersparnis, bezogen auf den Strom der Pause, gilt als „lohnt sich nicht“. Zusätzlich vergleicht es gemessene Tage mit langer Heizpause mit ähnlichen Tagen ohne und nennt das Ergebnis, sobald es eindeutig ist. Pausen, bei denen der Heizstab einspringt, sind nicht berücksichtigt.

**Effizienz:** Das Plugin meldet (`effizienz_warnung`, `effizienz_text`), wenn die Arbeitszahl der letzten 7 Tage unter 70 % der eingestellten liegt. Dafür Wärme- und Stromzähler als Quelle wählen. Ohne Wärmezähler vergleicht es den Stromverbrauch fürs Warmwasser mit den Wochen davor (ab dem 1,5-Fachen) und die Heizung mit der Kennlinie (ab 25 % mehr).

**Warmwasser ohne Wärmezähler:** Fehlt der Zähler oder ist er unplausibel, rechnet das Plugin mit Speichertemperatur und Strom: Wie viel °C bringt 1 kWh Strom diese Woche (`ww_grad_je_kwh`), wie viel in den Wochen davor? Dieses Verhältnis mal der eingestellten Arbeitszahl ergibt `ww_cop_7t`, daraus folgt die Wärme `ww_waerme_7t_kwh`. `ww_cop_quelle` = 1 heißt berechnet, 0 aus dem Wärmezähler. Als unplausibel gilt der Zähler, wenn seine Arbeitszahl weit stärker gefallen ist als die Erwärmung des Speichers je kWh (unter 70 % davon). Die Stundenwerte liest das Plugin einmal täglich aus der Aufzeichnung in Loxone, sonst sammelt es sie selbst. Eine schleichende Verschlechterung über Monate erkennt das Verfahren nicht.

**Ladeziel aus dem Auto:** Mit `ziel1`/`ziel2` gilt das Ladelimit des Autos statt des festen Ladeziels.

**Estrich-Füllstand messen:** Mit Vorlauf und Rücklauf als Quelle misst das Plugin den Füllstand (`estrich_proz`, `estrich_temp`): Estrich ≈ Rücklauf − 0,3 × (Vorlauf − Rücklauf), Mittel der letzten Stunde. Aus 48 Heizstunden lernt es, wie warm der Estrich bei welchem Wetter normal ist; das sind 0 %. Bis dahin und bei unbrauchbaren Werten, etwa während der Warmwasserbereitung, wird gerechnet (`estrich_gemessen` = 0). Die Umwälzpumpe muss laufen, sonst misst der Fühler die Luft im Technikraum.

**Estrich als Speicher:** Der Fahrplan zeigt die Heizleistung je Stunde und die zusätzlich im Estrich gespeicherte Wärme (`estrich_kwh`). Mit Fläche und Dicke wird die Speichermenge berechnet (rund 0,036 kWh je m² und Grad bei 6,5 cm), sonst aus „Haus hält die Wärme". Vorheizen zählt mit der gemessenen Leistung der Wärmepumpe zur Viertelstundenspitze. Bei Luft-Wärmepumpen zählt auch, dass sie bei milder Luft weniger Strom brauchen (angenommen 2,7 % je Grad).

Daraus entsteht `heiz_modus`: `2` vorheizen (billige oder milde Stunden, vor einem Kälteeinbruch), `1` normal, `0` absenken, solange das Haus vorgeheizt ist. `heiz_anhebung_k` ist dieselbe Empfehlung als Sollwert-Verschiebung. Raumtemperatur und Frostschutz regelt weiterhin Loxone bzw. die Heizung.

**Gelernte Trägheit im Heizplan:** Sobald das Auskühlen gelernt ist, bestimmt das Plugin selbst, wie lange teure Stunden überbrückt werden: so lange, wie das Haus höchstens 0,5 °C abkühlt (`heiz_puffer_gelernt_h`, 2 bis 24 Stunden). Ohne den Schalter „Gelernte Trägheit verwenden“ gilt der eigene Wert.

**Absenktest:** Misst, ob die Nachtabsenkung Strom spart. Einzelne Nächte streuen zu stark, deshalb vergleicht der Test acht Blöcke von je vier Tagen, vier mit und vier ohne Absenkung in wechselnder Reihenfolge. Das dauert mindestens 32 Tage. Ein Block beginnt um 22 Uhr, wenn es kalt genug ist und die Räume mindestens 0,5 °C über der Mindesttemperatur liegen. Das Plugin schaltet nichts: Loxone muss `absenktest_jetzt` auswerten (1 = jetzt absenken, 22 bis 5 Uhr) und ihm während des Tests Vorrang vor `heiz_modus` geben. Blöcke, in denen der Zähler keine echte Pause zeigt, zählen nicht.

## UDP an den Miniserver

Einstellungen, Verbindung, **UDP**: Das Plugin schickt die gewählten Werte direkt an einen virtuellen UDP-Eingang, ein Datagramm je Wert, z. B. `strommanager pv_w=1200`.
- **Schnell:** Leistungswerte werden alle 10 Sekunden gelesen und bei einer Änderung (ab 50 W) sofort gesendet, Pläne und Preise alle 5 Minuten. Alle 10 Minuten kommen alle Werte noch einmal, damit der Miniserver sie nach einem Neustart wieder hat. Leistungswerte, die nur per MQTT oder HTTP ins Plugin kommen, werden alle 5 Minuten gelesen.
- **Port:** Die Seite zeigt die belegten UDP-Ports, warnt bei doppelter Verwendung und schlägt einen freien Port vor. Dazu liest sie das auf dem Miniserver gespeicherte Loxone-Projekt (nur lesend; behalten werden nur Namen und Ports). Der Miniserver-Benutzer des LoxBerry braucht dafür Vollzugriff.
- **Auswahl und Vorlage:** Vorgewählt sind die Werte für Energiefluss, Steuerung und Preise. Die Vorlage für Loxone Config enthält genau die gespeicherte Auswahl.

## Speicher

Die Übersicht zeigt Batterie, E-Autos, Warmwasser und Estrich mit Inhalt in kWh und %:
- **Strom:** Ladestand × Akkugröße. Bei der Batterie steht dabei, wie viel über der Reserve nutzbar ist, bei Autos der Bedarf bis zum Ladeziel. Der weiße Strich im Balken ist Reserve bzw. Ladeziel.
- **Wärme:** Warmwasser zwischen Mindest- und Höchsttemperatur, Estrich über dem Normalzustand. Der Estrich erscheint nur, solange geheizt werden muss.
- **Potential** von Stromspeichern, Wärmespeichern und Summe (`speicher_platz_strom_kwh`, `speicher_platz_waerme_kwh`, `speicher_platz_kwh`): was jetzt noch hineinpasst, Wärme über die Arbeitszahl in Strom umgerechnet; Autos zählen nur zuhause.

Für Loxone: `batterie_kwh`, `speicher_strom_kwh`, `speicher_strom_proz`, `speicher_waerme_kwh`, `speicher_waerme_proz`, `speicher_gesamt_kwh`, `speicher_gesamt_proz` und die drei Potentiale.

## Plan und Wirklichkeit

Zu Beginn jeder Stunde hält das Plugin fest, was der Fahrplan für Autos, Warmwasser und Heizung vorsieht, und vergleicht es danach mit den gemessenen kWh. Die Übersicht zeigt die letzten 24 Stunden; für Loxone gibt es `plan_treffer_proz`, `plan_ausserhalb_kwh` und `plan_mehrkosten_eur`. Sonnenstrom außerhalb des Plans zählt nicht als Mehrkosten.

## Preise

**Börsenpreise Österreich** (EPEX Spot über [aWATTar AT](https://www.awattar.at/), ohne Schlüssel)
- Börsenpreis jetzt / nächste Stunde, Tagestief / -hoch / -mittel, „günstig jetzt" (1/0)
- **Bezugspreis** = (Börse + Aufschlag) × (1 + MwSt / 100)
- **Lieferpreis** laut Einspeisetarif, siehe unten; ohne Auswahl Börse × Faktor + Auf-/Abschlag
- Die Auf-/Abschläge stellst du selbst ein, weil Netzkosten, Abgaben und Einspeiseverträge je Anbieter verschieden sind. Netto-Börsenpreis = reiner EPEX-Spot.
- **Zeitfenster** (optional): Für Hoch-/Niedertarif oder tageszeitabhängige Netzentgelte legst du Fenster an (z. B. 22:00–06:00), in denen eigene Auf-/Abschläge für Bezug und Lieferung gelten. Leere Felder übernehmen die Grundwerte, ein Fenster darf über Mitternacht reichen, das erste passende gewinnt. Das aktuell gültige Fenster steht als Wert `tarif_fenster` auch in Loxone bereit.

**Einspeisetarif** (Einstellungen, Strompreis, Lieferung)
- **ÖMAG-Marktpreis**, **Referenzmarktwert** der E-Control, **Fixpreis** oder fertige Tarife: aWATTar SUNNY Spot, Energie AG Team Sonne Float / Loyal Float, Energie Steiermark SonnenStrom Flex / Spot, smartENERGY smartSUNHOURLY.
- Monatspreise holt das Plugin am Monatsanfang direkt von [OeMAG](https://www.oem-ag.at/marktpreis) und [E-Control](https://www.e-control.at/referenzmarktwert). Den laufenden Monat schätzt es aus den Börsenpreisen, gewichtet mit dem Sonnenverlauf (`lieferung_geschaetzt` = 1). Beim ÖMAG-Preis gelten die gesetzlichen Grenzen: 60 bis 100 % des Quartalsmarktpreises, abzüglich Ausgleichsenergie.
- Die Stromrechnung zeigt unter „Einspeisetarife im Vergleich“, was deine Einspeisung im Abrechnungsjahr mit jedem Tarif gebracht hätte.
- Mengenstaffeln (z. B. Salzburg AG, LINZ AG) kennt das Plugin nicht; dort den für dich gültigen Preis als Fixpreis eintragen.

**Netzkosten & Gesamtpreis** (optional)
- Wählst du dein **Netzgebiet/Netzbetreiber**, rechnet das Plugin Netzentgelt, Netzverlust und Abgaben (Elektrizitätsabgabe, Ökostrom-Förderbeitrag, Gebrauchsabgabe) auf den Energiepreis und gibt den **Gesamtpreis** `gesamt_ct` (inkl. 20 % USt) aus, dazu `netzkosten_ct`, `abgaben_ct` und die monatlichen `fixkosten_monat_eur` (Messentgelt, Grund- und Ökostrompauschale).
- Formel: `gesamt = (Börse + Energie-Aufschlag + Netznutzung + Netzverlust + Abgaben) × (1 + MwSt)`.
- Die Netzpreise kommen aus einer mitgelieferten Tabelle (E-Control, Netzebene 7) und lassen sich pro Feld überschreiben. Enthalten sind **2026** und **2027** (SNE-T-V 2027); die Umstellung passiert automatisch am 1.1.2027. Der zeitabhängige **Niedertarif** (Sommer 10–16 Uhr, ab Oktober 2027 Winter 23–5 Uhr) wird berücksichtigt.
- **Aktualisierung:** Das Plugin prüft wöchentlich, ob in diesem Repository eine neuere Tabelle liegt; „Netzpreise aktualisieren" prüft sofort. Direkt bei der E-Control gibt es keine maschinenlesbare Quelle, neue Verordnungen werden deshalb hier eingepflegt.
- Annahme 2027: Erneuerbaren-Förderbeitrag und -Förderpauschale sind ausgesetzt (Nationalratsbeschluss Dezember 2026). Bitte mit der Netzabrechnung abgleichen.

**Preisverlauf:** Diagramme für gestern bis morgen (je Stunde) und die letzten 30 Tage (Tagesmittel), Bezug gesamt und Lieferung.

## Prognosen

- **PV:** Stundenwerte des Plugins **PV Solcast NG**, korrigiert mit dem Verhältnis Ist/Prognose der letzten zwei Tage (`pv_korrektur_proz`), etwa bei Schnee.
- **Verbrauch:** Stundenwerte der letzten 60 Tage, Werktag oder freier Tag (auch Feiertage), Anwesenheit von Personen und Autos (wer länger als 14 Stunden weg ist, gilt noch einmal so lange als abwesend, höchstens 48 Stunden) sowie die **Außentemperatur** (Tagesmittel der GeoSphere-Station deines Netzgebiets; `verbrauch_je_grad_kwh`). Autoladen wird getrennt betrachtet. Bei einer Neuinstallation beginnt die Prognose nach einer Lernphase.
- **Wetter:** aus dem Plugin **Weather4Lox**, falls installiert.

## Handlungsempfehlungen

- **Speicher** (`speicher_modus`): `0` Normalbetrieb, `1` halten, `2` aus dem Netz laden, `3` Überschuss zuerst einspeisen und den Speicher später laden (dann ist `em_max_speicher_kw` 0,1). Der günstigste Fahrplan wird mit dem Normalbetrieb verglichen; unter 10 ct Vorteil bleibt es beim Normalbetrieb.
- **Peak Shaving** (Einstellungen → Stromspeicher, standardmäßig aus): Der Speicher deckt den Netzbezug über einer Grenze (`ps_grenze_kw`) ab und hält dafür Energie zurück (`ps_reserve_kwh`, `ps_reserve_proz`). Reicht der Inhalt nicht, lädt er vorher in den günstigsten Stunden. Ohne eigene Grenze lernt das Plugin sie **für jeden Monat** (`ps_monat_kw`, `ps_folgemonat_kw`): Es rechnet den Speicher Stunde für Stunde über die nächsten Tage (Temperaturvorhersage, Heizkennlinie, PV-Prognose) und über die gemessenen Tage der letzten zwei Monate, umgerechnet auf Temperatur und Sonnenstand des Monats, dazu zwei kalte, trübe Tage. Es gilt die kleinste Grenze, die an allen Tagen hält und bei der die Autos noch voll werden. War die Spitze im laufenden Monat mit Leistungspreis schon höher, gilt dieser Wert. **Betriebsmodus:** Kostenoptimiert lädt der Speicher unter der Grenze günstig nach; bei max. Autarkie füllt ihn nur die Sonne, er versorgt das Haus und behält nur die Reserve für die nächsten Spitzen, die Grenze liegt dann im Winter deutlich höher. Der Vergleich steht in `ps_monat_text`. Teure Stunden plant es nach dem Preis (nach Verlust und Abnutzung). `ps_modus`: `0` normal, `1` Reserve halten, `2` Spitze abdecken, `3` teure Stunde; `ps_entladen_kw` ist der Vorschlag für die Entladeleistung, `ps_ersparnis_monat_eur` die Ersparnis beim Leistungspreis. Autos füllt der Speicher nicht, sie laden langsamer. Das Plugin rechnet alle 5 Minuten; das schnelle Regeln macht Loxone, Anleitung im Reiter „In Loxone“.
- **Je Auto** (Einstellungen → Wann laden?): eigene Abfahrtszeit und eigener Mindestladestand. Bis dorthin wird vor der Abfahrt immer geladen. Darüber darf das Auto warten: bei max. Autarkie auf die Sonne, kostenoptimiert mit Peak Shaving und geltendem Leistungspreis auf die nächsten Nächte. `auto1_abfahrt` und `auto1_abfahrt_proz` nennen Abfahrt und erwarteten Ladestand.
- **Wochenende:** eigene Abfahrtszeiten für Samstag, Sonntag und Feiertage, gemeinsam oder je Auto. Leer = wie an Werktagen.
- **Morgen voll:** Taste je Auto in der Übersicht und auf der App-Seite, oder aus Loxone mit `ingest=voll1&value=1` (`voll2` = Auto 2, `value=0` = wieder aus). Lädt einmalig bis zur nächsten Abfahrt auf 100 %, höchstens bis zum Ladelimit, das ein Auto selbst meldet (`ziel1`/`ziel2`). Die Bezugsgrenze gilt weiter. `auto1_voll` zeigt den Zustand.
- **Autos** (`auto1_laden_jetzt`, `…_laden_zeit`, `…_laden_kw`): günstigste Stunden bis zur eingestellten Uhrzeit.
- **Geräte** (`geraete_jetzt`, `geraete_zeit`): günstigstes 2-Stunden-Fenster.
- **Energiefahrplan:** Ein gemeinsames Bild von jetzt bis zum letzten bekannten Preis: Je Stunde sind Haus, Heizung, Warmwasser, Autos, Speicher und Geräte als farbige Blöcke gestapelt (Höhe = Leistung). Darüber liegt die PV-Kurve, violett schraffiert ist der Teil, den der Speicher liefert, grün hinterlegt sind die günstigen Zeiten. Unter „Leistung und Füllstände“ steht je Gerät eine Zeile mit den geplanten Zeiten (orange Netzstrom, grün Sonnenstrom, grau Speicher versorgt das Haus), der Füllstand von Speicher, Autos und Warmwasser als Linie, unten die höchste Viertelstunde je Stunde mit der Grenze. Wärmepumpen- und Geräteleistung ohne eigene Messung sind Annahmen. Mit der Quelle `waschen` nimmt das Plugin für Waschmaschine, Trockner und Geschirrspüler den gemessenen Tagesschnitt der letzten vier Wochen (`waschen_schnitt_kwh`) und verschiebt ihn im Bild in die günstigste Zeit.
- **Mindestlaufzeiten:** Autos, Warmwasser, Vorheizen und Geräte bleiben nach dem Start mindestens so viele Stunden eingeplant (Einstellungen, Wann laden?). Ausnahmen: Warmwasser unter der Mindesttemperatur, volle Speicher, erreichte Bezugsgrenze und ein Auto, das sonst bis zur Abfahrt nicht voll würde.
- **Warnung beim Laden:** `laden_warnung` (1/0) und `laden_warnung_text`, wenn ein Auto außerhalb des Plans mindestens 2 ct teurer lädt oder der Netzbezug über der geplanten Spitze liegt.
- **Günstigste Zeiten:** Reicht der PV-Überschuss nicht, plant das Plugin Autos, Speicher, Warmwasser, Vorheizen und Geräte in die billigsten Stunden. Alle halten zusammen eine Leistungsgrenze ein, damit die höchste Viertelstunde (Leistungspreis) klein bleibt; mehr Leistung plant es nur, wenn die Ersparnis größer ist als der Leistungspreis. Gilt noch kein Leistungspreis, rechnet die Planung mit dem nächsten bekannten (abschaltbar unter Strompreis, „Leistungspreis und Niedertarif“); Rechnung und Lastmanager bleiben davon unberührt. Wert: `spitze_plan_kw`.
- **Wohin mit PV-Überschuss:** Nur bei Überschuss, sonst ist `ueberschuss_rat_nr` −1. Einspeisen wird erst ab 2 ct Vorteil empfohlen. Für 1 kWh Überschuss vergleicht das Plugin Einspeisen, Speicher (nach Verlust und Abnutzung), Autos und Warmwasser. Werte: `ueberschuss_rat`, `ueberschuss_rat_nr` (0 einspeisen, 1 Speicher, 2 Auto, 3 Warmwasser), `speicher_wert_ct`, `eigenverbrauch_vorteil_ct` (negativ = Einspeisen bringt mehr, als der Bezug kostet).
- Hinweis bei negativem Lieferpreis.

## Preiszonen

- Jeder Tag wird in vier Zeitfenster geteilt: automatisch nach dem Preisverlauf (mindestens 2 Stunden je Zone) oder mit festen Uhrzeiten (Einstellungen, Strompreis).
- Jede Zone zeigt den mittleren Bezugspreis, den erwarteten PV-Überschuss, die Stufe (1 günstigste bis 4 teuerste **dieses Tages**) und was laut Plan von Speicher, Autos, Warmwasser, Heizung und Geräten zu tun ist.
- Werte für Loxone: `zone_nr`, `zone_stufe`, `zone_ende`, `zone_rat` für jetzt sowie `heute_zone1_zeit`, `…_stufe`, `…_ct`, `…_rat` bis `morgen_zone4_…`. Stufe 0 = Preise noch nicht bekannt (morgen erst ab dem frühen Nachmittag).
- Nicht verwechseln mit den Tarif-Zeitfenstern: Die ändern den Preis, die Preiszonen werten ihn nur aus.

## Ladesignal

Aus Gesamtpreis/Börse, PV-Überschuss (Einspeisung plus laufendes Autoladen) und den Auto-SOC leitet das Plugin ein einfaches Signal fürs Lastmanagement ab:

- `laden_empfehlung` – `0` warten, `1` günstiger Netzstrom, `2` PV-Überschuss
- `laden_jetzt` – `1`/`0` für Wallbox bzw. EnergyManager
- `laden_quelle` / `laden_grund` – Quelle (PV/Netz) und Klartext-Begründung

Einstellbar unter „Wann laden?“: ab welchem PV-Überschuss, das Ladeziel und wann Netzstrom genommen wird: **zur günstigsten Zeit** (laut Ladeplan bis zur Abfahrt; ohne Ladeplan gilt die Preisgrenze) oder **bis zu einem festen Preis** (ct/kWh Gesamtpreis). Empfohlen wird nur, solange ein Auto unter dem SOC-Ziel liegt (oder kein SOC bekannt ist). PV-Überschuss hat Vorrang vor günstigem Netzstrom, außer Einspeisen bringt mindestens 2 ct/kWh mehr, als das Laden später laut Ladeplan kostet.

## Updates

Neue Versionen meldet und installiert die **LoxBerry-Pluginverwaltung**; dort lässt sich auch das automatische Update einstellen. Einstellungen und Historie bleiben erhalten.

## Voraussetzungen

- LoxBerry **3.0** oder neuer
- Für MQTT: das MQTT-Gateway; `python3-paho-mqtt` installiert das Plugin
- Optional: PV Solcast NG, Weather4Lox, Stellantis

## Datenquellen

Börsenpreise: [aWATTar AT](https://www.awattar.at/). Netzpreise: Verordnungen der [E-Control](https://www.e-control.at/). Stromlieferanten: [gridbert](https://www.gridbert.at/stromtarife), Angaben der Anbieter. Temperaturen: [GeoSphere Austria](https://data.hub.geosphere.at/) (CC BY 4.0). Adresse oder Koordinaten werden nicht übertragen.

## Demo

`docs/strommanager-demo.html` ist die echte Oberfläche als eine Datei, online über GitHub Pages. `python demo/make_demo.py` baut sie neu: Das Plugin rechnet dafür einen Tag eines erfundenen Hauses durch, ohne Netzwerk und ohne Daten einer echten Anlage. Die Seite selbst lädt nichts nach und sendet nichts. Dateiname und Link bleiben gleich, damit bestehende Verweise funktionieren.

## Entwicklung

`bin/` ist reines Python 3 (Standardbibliothek, MQTT über `paho`). Tests ohne Netzwerk:

```
python tests/test_solarweb.py
```

Paket bauen (Windows): `pwsh ./build.ps1`

Lizenz: MIT (siehe LICENSE).
