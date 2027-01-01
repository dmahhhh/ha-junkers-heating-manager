# Junkers Heating Manager

Eine Home-Assistant-Integration zur Beobachtung von Heizzonen. Version 0.1.0 ist ein erster Baustein der Stufe C0. Sie sendet keine Befehle an Thermostate, MQTT oder die Therme.

## Installation über HACS

1. In HACS im Menü oben rechts **Benutzerdefinierte Repositories** öffnen.
2. https://github.com/dmahhhh/ha-junkers-heating-manager mit Typ **Integration** hinzufügen.
3. **Junkers Heating Manager** herunterladen und Home Assistant neu starten.
4. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **Junkers Heating Manager** suchen.
5. Pro Raum genau eine Klimaentität auswählen, zum Beispiel die Tado-Zone. Einzelne Heizkörper desselben Raums nicht zusätzlich auswählen. Für eine andere Auswahl den Eintrag entfernen und neu einrichten.

## Was bedeutet der Sensor?

Der Sensor zählt ausgewählte Klimaentitäten mit `hvac_action=heating`. Er reagiert auf Zustandsänderungen. Die Attribute listen heizende und nicht auswertbare Entitäten auf. Bei einer Teilauswertung zählt er nur bekannte Meldungen. Fehlen alle Meldungen, ist der Sensor nicht verfügbar. Bei einer unterbrochenen Verbindung können alte Meldungen erhalten bleiben. Eine Alterserkennung ist noch nicht enthalten.

Beispiel mit drei Zonen: Eine meldet Heizen, eine Leerlauf und eine ist offline. Der Sensor zeigt 1, im Attribut `unavailable_zones` steht die dritte Zone. Der Wert sagt nichts über Ventilöffnung, Brennerbetrieb oder Gasverbrauch aus.

## Geplante Schritte

- C0 erweitern um Brennerlaufzeiten und separate Auswertung der Speicherladung.
- C1 für die Thermenregelung, C2 für begrenzte Sollwertkorrekturen und C3 für koordinierte Heizphasen getrennt erproben.
- Zeitplanquelle unabhängig von der Regelstufe wählen.

Die Auswahl der Räume bleibt im lokalen Home Assistant. Dieses Projekt ist unabhängig von JunkersControl und Tado.

## Tests

`python -m unittest discover -s tests` prüft die Auswertung ohne laufende Home-Assistant-Instanz.
