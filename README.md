# LoxBerry-Plugin Solarweb Wetter

Holt aus **Fronius Solar.web** die Wettervorhersage, die **PV-Ertragsprognose** (erwarteter Ertrag heute/morgen) und den **aktuellen Energiefluss** (PV, Verbrauch, Netz, Batterie, einzelne Verbraucher) und stellt alles Loxone bereit – als **Virtuelle Eingänge** (HTTP oder MQTT-Gateway) und als fertige **Wetterseite für die Loxone-App**.

## Warum nicht der eingebaute Wetterdienst?

Bei **Miniserver Generation 2 ab Loxone Config 16** prüft der Miniserver beim Abruf von `weather.loxone.com` das TLS-Zertifikat. Ein eigener Wetterdienst lässt sich damit nicht mehr vortäuschen – das ist bewusst nicht umgangen. Dieses Plugin liefert die Werte deshalb als Virtuelle Eingänge und eine eigene Webseiten-Kachel in der App.

## Werte

- Erwarteter Ertrag **heute** und **morgen** (kWh)
- Produktion heute/Monat/Jahr, Erlös heute
- Wetter jetzt: Temperatur, Lage, Wind, Niederschlag, Einstrahlung, Sonnenauf-/untergang
- 9-Tage-Vorschau (Höchst-/Tiefstwert, Wetter je Tag)
- Energiefluss: PV-Leistung, Hausverbrauch, Netz (Einspeisung/Bezug), Batterie (Leistung, Ladestand), Autarkie
- Jeder gemessene Verbraucher einzeln (z. B. Warmwasser, Heizung)

## Einrichtung

1. Plugin installieren, im Reiter **Einstellungen** die Adresse der Solar.web-Übersicht (mit `pvSystemId`), Fronius-E-Mail und Passwort eintragen.
2. **Jetzt abrufen** drücken – die Werte und die Wetterseite werden erzeugt.
3. Im Reiter **Loxone & App**: Vorlage für Virtuelle Eingänge herunterladen und in Loxone Config importieren, und/oder die Wetterseite als Weblink in der App einbinden.

## Datenschutz & rechtliches

- Das Passwort geht nur verschlüsselt an `login.fronius.com`, wird lokal gespeichert und nie angezeigt.
- Es gibt **keine Captcha-Umgehung**: verlangt Fronius eins, hält das Plugin an und bittet um eine einmalige Browser-Anmeldung.
- Die verwendete Solar.web-Schnittstelle ist **nicht offiziell dokumentiert** und kann sich ändern. Die Nutzung muss zu deinem Fronius-Vertrag passen.
- „Fronius", „Solar.web" und „Loxone" sind Marken der jeweiligen Inhaber. Dieses Plugin steht in keiner Verbindung zu ihnen.

Lizenz: MIT (siehe LICENSE).
