# Bekannte Einschränkungen und Roadmap – Stand 23.12.2026

## App und lokale Einstellungen
- Grenzwerte: lokal zeitweilig veränderte Werte wurden zunächst zurückgelesen; nach Stunden waren wieder die in der App eingestellten Werte in HA sichtbar. Die Einheit/Skalierung der Durchfluss-Grenzwerte ist nicht verifiziert, daher Rohwert ohne Einheit.
- Dauer der temporären Deaktivierung: auf der Geräte-Weboberfläche von 1 auf 2 Stunden geändert, wenige Minuten später wieder 1 Stunde, wie in der App. Die Dauer ist ein gespeicherter Parameter, kein Countdown. Reaktivierung ändert die Einstellung nicht.
- Abwesenheitsautomatik: in R19 per App gelesen. `amchange` 0/1 (aus/ein), `amtime` Stunden ohne Wasserentnahme, `amreact` 0/1 (Abwesend/Ventil schließen; Zuordnung plausibel, nicht vollständig isoliert getestet). R20 lokaler 24→48-Stunden-Wert bestätigt, Nachprüfung innerhalb 8 min 38 s wieder 24 laut lokaler Abfrage und App. Die tatsächliche automatische Auslösung nicht abgewartet.
- Fazit: alle drei Parametergruppen in der Integration nur lesbar, Einstellung in der Hersteller-App. App-/Cloud-Überschreibung ist eine plausible Erklärung, nicht abschließend belegt. Ein lokaler Rücklesewert beweist weder wirksame Änderung der Schutzschwelle noch Cloud-Synchronisation.

## Tropfenleckagetest und Gartenbewässerung
Zeitplanung (Tage/Uhrzeiten) lokal nicht zuverlässig, über die App möglich. Manueller Tropfenleckagetest konnte lokal angestoßen werden; Ergebnis nur in der App eindeutig erkennbar. Keine dieser Funktionen im Release. Gartenbewässerung nicht benötigt und nicht getestet, deshalb ausgeschlossen.

## Roadmap 2.0
In einem separaten, ausdrücklich freigegebenen Versuch mögliche Cloud-Überschreibungen untersuchen: kontrolliert Cloud-Verbindung trennen, lokale Erreichbarkeit und Herstellerfunktionen prüfen, Beständigkeit von Einstellungen über mehrere Tage und Neustart kontrollieren. Kein solcher Router-Eingriff in 0.1.0. Cloudunabhängigkeit nicht nachgewiesen.

## Sicherheits- und Kompatibilitätsgrenzen
Firmware 2.7.2 $3100.1021 2 19; andere Firmware nur lesend, sofern interpretierbar. Reale Tests: RC2 Ventil in beiden Modi, RC3 temporäre Deaktivierung und Reaktivierung in beiden Modi. Kein vollständiger realer Zeitablauftest. Keine Herstellerfreigabe, keine Garantie der Schutzwirkung. Herstellerreferenz: https://www.rehau.com/downloads/796562/re-guard.pdf

## IP-Rekonfiguration ab 0.1.1
Die dokumentierte LPRG-Kennung (beide Statusfelder, LPRG plus neun Ziffern) ist keine kryptografische Authentifizierung. Altgeräte ohne passende Felder bleiben lesbar, sichere Rekonfiguration ist dann nicht möglich. Die alte IP bleibt als historische Unique ID reserviert. Falls Reload fehlschlägt, neue geprüfte Adresse behalten und Integration erneut laden. Keine automatische Rückkehr auf alte IP.
