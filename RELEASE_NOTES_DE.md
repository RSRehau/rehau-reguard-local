# 0.1.1 – IP-Adresse nachträglich ändern

- Private IPv4-Adresse über „Neu konfigurieren“ im bestehenden Integrationseintrag ändern, ohne ihn zu löschen.
- Config Entry, Geräte-/Entitätsidentitäten, Namen und Optionen bleiben erhalten.
- Unabhängig bestätigte LPRG-Kennung anhand lesender Geräteantworten prüfen; belegte Hosts, reservierte Alt-IP, bekannte Gerätekennungen und noch in Registrierung befindliche Bindungen ablehnen.
- Integration nach Speicherung automatisch neu laden. Bei Reload-Fehler bleibt die geprüfte Adresse gespeichert; kein Rücksprung an eine möglicherweise neu vergebene IP.
- Gebundene Kennung bei Polling und vor/nach bestehender manueller Steuerung prüfen.
- Keine neuen Entitäten, Aktionen oder Schreibpfade; bestehende Administratorbestätigung unverändert.
- Abnahme: finale 0.1.1 in einer Home-Assistant-VirtualBox-Simulatorumgebung geprüft. 23 ursprüngliche Entitäten erhalten; 9/9 Registry-Prüfungen je IP-Adresse; Hin-/Rückwechsel und Ablehnung einer belegten IP mit zwei unterschiedlichen simulierten Kennungen bestätigt. Registry-/Konfigurationsprüfsummen beider Testeinträge und übrige REHAU-Konfiguration nach Ablehnung unverändert. Druckhistorie weiterhin sichtbar (5-Minuten-Aggregation). 96 Integrations- und 12 separate Simulator-Offline-Tests bestanden. Keine neuen realen Geräte-Schreibtests. Identitäts- und Firmwaregrenzen siehe README_DE.md.
