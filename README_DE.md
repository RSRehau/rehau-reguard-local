# REHAU RE.GUARD 2.0 – lokale Home-Assistant-Integration (inoffiziell)
Version 0.1.0 · Öffentlicher Freigabeentwurf (noch kein offizieller Release)

[English documentation](README.md) · [Bekannte Einschränkungen](BEKANNTE_EINSCHRAENKUNGEN.md) · [MIT-Lizenz](LICENSE)

Die Integration liest die lokale HTTP-Oberfläche eines RE.GUARD 2.0 ab. Die bisher real getestete Firmware lautet `2.7.2 $3100.1021 2 19`. Keine Zusage, dass andere Firmwareversionen funktionieren. Keine offizielle REHAU-Integration und kein Ersatz für die Gerätefunktionen, Wartung oder Hersteller-App.

## Funktionsumfang
- Gesamtwasserverbrauch (m³), Durchfluss (L/h), Druck, Temperatur, Backup-Batterie, Fehler-/Ereigniscode, Firmware.
- Gemeldeter Ventilzustand, Anwesenheit und Status der Deaktivierung.
- Grenzwerte für Anwesend/Abwesend, gespeicherte Deaktivierungsdauer sowie Abwesenheitsautomatik (Aktivierung, Stunden ohne Wasserentnahme, Reaktion).
- Drei bestätigungspflichtige HA-Aktionen, standardmäßig deaktiviert: Anwesenheit ändern; Ventil öffnen/schließen in beiden Anwesenheitsmodi; temporäre Deaktivierung starten bzw. reaktivieren.

## Bedienung
Nach Einbindung per privater IPv4-Adresse sind die Sensoren lesbar. In den Integrationsoptionen kann ein Administrator bewusst die manuelle Steuerung freigeben. Unter **Entwicklerwerkzeuge → Aktionen** die gewünschte REHAU-Aktion auswählen. Zielzustand wählen, vor Ort prüfen und bestätigen. Wenn mehrere RE.GUARD-Einträge vorhanden sind, ist die Geräte-IP erforderlich. Es gibt bewusst keine nativen Schreib-Switches oder Number-Entitäten; die Zustände sind Sensoren und die Bedienung erfolgt über explizite Aktionen.

Die drei Aktionen akzeptieren ausschließlich ihre Zielzustände; keine Dauer oder Grenzwerte können übergeben werden. Ein direkter Administrator-Kontext ohne übergeordneten Kontext ist erforderlich; das ist keine technische Garantie menschlicher Anwesenheit und kein Schutz gegen bewusst missbräuchliche Administrator-Skripte. Automationen für Öffnung, Anwesenheit und Deaktivierung sind nicht der freigegebene Bedienweg dieser Version.

## Einschränkungen
- Schreibzugriff nur für die genannte Firmware, bei vollständig lesbaren und konsistenten Feldern. Bei normalem Betrieb, Null-Durchfluss und ohne gemeldeten Fehler/Ereignis sind Ventilbefehle in beiden Anwesenheitsmodi zulässig. Der Anwesenheitswechsel wurde bei offenem Ventil und regulärem Betrieb getestet.
- Temporäre Deaktivierung nur bei offenem Ventil, mit der vorher in der Hersteller-App eingestellten Dauer. Reaktivierung benutzt die aktuell gelesene Dauer (nicht eine alte erwartete Dauer); diese ist keine Restzeit. Keine permanente Deaktivierung oder Änderung der Dauer. Bei unklarer Rückmeldung direkt Hersteller-App/Gerät prüfen. Bei gefährlichen Zuständen nicht auf HA verlassen.
- Kein automatischer Schreibbefehl beim Start, Wiederverbinden, Abfragen, nach Alarm oder Zeitablauf. Keine automatische Wiederöffnung. Eine manuelle Öffnung ist nur zulässig, wenn keine Leckage oder unklare Schließursache vorliegt; der lokale Status allein kann das nicht feststellen.
- Eine Schreiboperation wird genau einmal gesendet. Rücklesung bis zu dreimal nach 2, 3 und 5 Sekunden **zusätzlich zur Dauer der HTTP-Abfragen**. Keine optimistische Zustandsanzeige. Bei widersprüchlichen Antworten keine weitere Aktion. Gleichzeitige Bedienung durch App/Cloud oder andere HA-Instanzen kann nicht atomar ausgeschlossen werden.
- Einstellungen von Grenzwerten, Dauer und Abwesenheitsautomatik in der Hersteller-App. Lokale Änderungen können später überschrieben werden; Details siehe Einschränkungen.
- Kein Tropfenleckagetest (manuell oder automatisch), keine Gartenbewässerung. Keine Cloud-Steuerung.
- Die lokale Schnittstelle verwendet HTTP ohne hier implementierte Authentifizierung oder Verschlüsselung. Nur in vertrauenswürdigem lokalem Netzwerk verwenden, nicht per Router-Portfreigabe ins Internet exponieren.

Hersteller-Anleitung: https://www.rehau.com/downloads/796562/re-guard.pdf (insbesondere Kap. 04.04 und 05.01.03). Laut Anleitung setzt die temporäre Deaktivierung die Schutzfunktion vorübergehend außer Kraft; der automatisch endende Normalbetrieb ist Herstellerbeschreibung und wurde im Projekt nicht durch einen vollständigen realen Zeitablauf nachgeprüft.

## Installation allgemein
Ordner `custom_components/rehau_local` in das HA-Konfigurationsverzeichnis kopieren, HA neu starten, Integration über Geräte & Dienste hinzufügen. Diese Version benötigt keine externen Python-Pakete außer den von Home Assistant bereitgestellten. Konfiguration per IP; keine automatische Suche. Getestet mit HA Core 2026.12.3 und HA OS 18.4 (RC2/RC3). Die finale Paketversion benötigt noch einen Installations-Smoke-Test.

Die Integration ist kostenlos und quelloffen (MIT). Das Icon 04 liegt im Integrationsordner unter `brand/`. Die Marketplace-Veröffentlichung steht noch aus.
