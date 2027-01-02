# Junkers Heating Manager

Version 0.9.0 beobachtet in Stufe C0 die Heizzonen, den Brenner und einen optionalen Gaszähler. Die Integration sendet keine Befehle an Thermostate, MQTT oder die Therme.

## Vorlauf und gemeinsame Heizphasen über 48 Stunden

Im Modus „Lernen + Simulation“ wird die gelernte Abweichung vom aktuellen Soll auf ±1 K begrenzt. Die Korrektur startet mit maximal 0,5 K und ändert sich regulär höchstens alle 15 Minuten um 0,5 K. Die Gerätegrenze, fehlende Daten, ein Richtungswechsel oder Komfortbedarf können die Korrektur sofort zurücknehmen. Eine Änderung der realen Heizkurve wird nicht verzögert. Ohne gültige Lernempfehlung bleibt die Ausgabe leer.

Parallel prüft das Modell bei vollständigen Daten und bestehendem Heizbedarf bis zu zwei zusätzliche Räume für maximal 15 Minuten. Der Abstand zwischen Phasenstarts beträgt bei durchgehender Beobachtung mindestens 30 Minuten. Ein Raum muss am Soll oder darunter liegen und bereits oder voraussichtlich in 15 Minuten mindestens 0,1 K zurückliegen. Die Schätzung verwendet den Temperaturtrend aus mindestens drei Ruhefenstern. Der überwachte Komfortraum, ausgeschaltete Räume und Sollwerte unter 16 °C bleiben von der zusätzlichen Gruppierung ausgenommen. Reale Anforderungen werden nie aufgeschoben. Bei möglicher Westsonne wird die Gruppierung pausiert.

Die Simulation speichert ihre Entscheidungen im Recorder am Simulationsstatus. Der 48-Stunden-Vergleich wertet pro Fünf-Minuten-Intervall höchstens einen Punkt mit passendem Heizkurvenprofil aus. Für die Trefferquote zählen nur Vorschläge mit drei vollständigen Folgepunkten über rund 15 Minuten. Ein Treffer bedeutet eine später beobachtete Anforderung im vorgeschlagenen Raum. Das ist weder ein Nachweis über eingespartes Gas noch über vermiedene Brennerstarts. „Nur lernen“ pausiert neue Versuche. Ältere Daten ohne diese Entscheidungen werden nicht nachträglich als Simulation ausgegeben.

## Getrennte Lernreihen und Raumprognosen

Für die Empfehlung zählen nur Abschnitte mit demselben Basispunkt, Endpunkt, Mindestvorlauf und manuellen Korrekturwert. Bei aktiver Übersteuerung oder fehlender Zuordnung pausiert die Empfehlung. Alte Messpunkte werden anhand der aufgezeichneten MQTT-Parameter eingeordnet. Schwankungen der Vorlaufgrenze bis 1 K sind innerhalb eines Fensters zulässig.

Wenn Tado CE länger als 30 Minuten keine Daten liefert, dienen eindeutig über die Geräteseriennummer zugeordnete HomeKit-Thermostate als Ersatz. Alle Geräte einer Zone müssen frische, konsistente Werte liefern. Ein Quellenwechsel in einem Prioritätsraum beginnt ein neues Fenster. Fehlende Nebenräume sperren Absenkungen.

Aus mindestens drei Aufheizfenstern wird eine lineare Restzeit bis zum Raumziel geschätzt. Die Nachtidee erlaubt maximal zwei Stunden Wiederaufheizung und 2 K Absenkung vom höchsten beobachteten Soll der letzten 72 Stunden. Im überwachten Raum gilt zusätzlich die Komfortreferenz als Untergrenze. Das sind hypothetische Werte, keine Zeitplanänderungen. Die Westwindanalyse vergleicht nächtliche Ruhephasen bei 225–315° mit anderen Windrichtungen ohne Kausalitätsannahme.

Die Gasprüfung zeigt eine separate Variante. Sie zählt größere positive Sprünge bei beobachteter Brennzeit, lückenlosem Flammensignal und höchstens einer Stunde Abstand bis zur angenommenen Grenze von 2,5 m³/h anteilig zur Intervalllänge. Die bisherigen Gaswerte bleiben unverändert. Die Zeitprüfung bestätigt keine Zählerablesung.

## Warmwasser mit Speicher

Für Speicherladung, Brennerzeit, Gasaufteilung und Heiztakte ist das MQTT-Signal `water_buffer` maßgeblich. `water_now` steht für die Sofortanforderung. Ohne Speichersignal bleibt die Zuordnung offen. Die Lernkurve und ihre Vergleiche verwerfen auch rückwirkend Messpunkte während der Ladung und in den ersten drei Minuten danach. Die ursprünglichen Recorder-Daten bleiben erhalten.

Die beobachtete Schaltspanne ist die Temperatur am Ladeende minus Temperatur beim Start. Der Abstand zum Soll wird separat berechnet. Der Median über 72 Stunden zählt vollständige Ladungen mit Flamme, Temperaturanstieg und unverändertem, aktuell gültigem Soll. Entnahmen und die Auflösung des Fühlers beeinflussen das Ergebnis. Es handelt sich um eine Schätzung, keine ausgelesene Geräteeinstellung.

## Lernende Heizkurve

Der Heizkurvenmodus wechselt zwischen „Lernen + Simulation“ und „Nur lernen“. Beide speichern Messungen. Nur die erste Option zeigt die neue Empfehlung und Korrektur an. Die fünf älteren Vergleichsmodelle bleiben unabhängig. Es gibt keinen Live-Modus.

Alle fünf Minuten werden im Recorder die Ist- und Solltemperaturen sowie Heizanforderungen der Prioritätsräume gespeichert. Ohne Auswahl zählen alle Zonen. Die Auswertung nutzt die letzten 72 Stunden und gruppiert Außentemperaturen in 2,5-K-Bereiche. Pro Bereich sind mindestens drei Abschnitte von je rund 30 Minuten mit stabilem Raum-Soll erforderlich. Fehlende Daten, erkannte Warmwasserphasen und mögliche Westsonne unterbrechen die Reihe. Fünf-Minuten-Stichproben können kürzere Ereignisse übersehen.

Bei anhaltendem Defizit ab 0,3 K trotz häufiger Wärmeanforderung und höchstens 0,1 K Erwärmung stimmt ein Abschnitt für +0,5 K, ab 0,6 K für +1 K. Sind alle Räume nahe am Soll oder wärmer, weitgehend stabil und fordern wenig Wärme an, stimmt er für −0,5 K. Mindestens zwei Drittel müssen dieselbe Richtung unterstützen. Der Median bestimmt die Korrektur. Das Modell extrapoliert nicht in unbeobachtete Bereiche. Der Referenzwert ist das aktuelle Soll der Therme. Die beobachteten Raumreaktionen belegen weder ein Optimum noch die Verbrauchswirkung einer anderen Vorlauftemperatur.

## Analyse über 72 Stunden

Der Recorder liefert alle fünf Minuten vollständige Heiztakte und gemeldete Speicherladungen. Die letzten zehn Heiztakte enthalten Vorlauf, Steigung, Spitze, zwei Minuten Nachlauf bei durchgehend inaktiver Flamme, Heizbedarf und vorherige Pause. Gas je Lauf ist eine Schätzung nur bei plausiblen Zählerständen höchstens 30 Sekunden vor beiden Grenzen. Eine nächtliche Speicheränderung von 23:30 bis 05:30 Ortszeit kann Entnahmen enthalten. Während der Nacht ist der Wert vorläufig.

Die Simulation vergleicht den Sollwert mit −2 K, −4 K und dem Raummodell. Das Taktmodell zieht versuchsweise 1 K ab, wenn die letzten drei vollständigen Heiztakte innerhalb von zwei Stunden jeweils unter drei Minuten dauerten und mindestens 3 K über Start-Soll lagen. Im kombinierten Modell hat eine Raumaufheizung Vorrang. Alle Varianten sind hypothetisch.

Optional in den Integrationsoptionen lokale IPv4-Adresse, Komfortraum, Referenztemperatur und Wetterquelle wählen. Jede Minute werden /api/runtime und /api/config/general per lokalem HTTP GET gelesen. Die Ausfallprognose bezieht sich auf die Heizfreigabe nach MQTT-Ausfall mit gültiger Uhrzeit in der HA-Zeitzone. Ein Ausfall von HA allein löst sie nicht zwingend aus. Während HA selbst ausfällt entstehen Datenlücken. Buswert und angeforderter Warmwassersollwert können abweichen.

## Installation über HACS

1. In HACS im Menü oben rechts **Benutzerdefinierte Repositories** öffnen.
2. https://github.com/dmahhhh/ha-junkers-heating-manager mit Typ **Integration** hinzufügen.
3. **Junkers Heating Manager** herunterladen und Home Assistant neu starten.
4. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **Junkers Heating Manager** suchen.
5. Pro Raum genau eine Klimaentität auswählen, zum Beispiel die Tado-Zone. Einzelne Heizkörper desselben Raums nicht zusätzlich auswählen. Für eine andere Auswahl den Eintrag entfernen und neu einrichten.

## Vorlaufsimulation in 0.6.0

Alle fünf Minuten berechnet die Integration einen hypothetischen Vorlauf. Ausgangspunkt ist der aktuelle Sollwert der Therme. Die beobachtete Außentemperatur wird mitgeführt. Die Simulation ist eine überprüfbare Annahme. Ob sie Komfort, Verbrauch oder Taktzahl verbessert, lässt sich aus einem rein beobachtenden Vergleich nicht ableiten.

- Bei fehlenden Raumdaten, Vorlaufmeldungen älter als 15 Minuten, Raumdaten älter als 30 Minuten, fehlenden Betriebsdaten, Störung, Speicherladung, ausgeschaltetem Heizbetrieb oder ohne Heizanforderung wird kein Vergleichswert gebildet. Unveränderte MQTT-Sollwerte und Statusmeldungen können älter sein.
- Von den anfordernden Räumen bestimmt das größte gewichtete Temperaturdefizit die Korrektur. Prioritätsräume zählen voll, die übrigen zu 60 %. Ohne Prioritätsauswahl zählen alle voll. Je 0,3 K Defizit werden 0,5 K addiert. Liegt die bisherige Aufheizrate bei mindestens fünf Messfenstern unter 0,4 K/h, kommen bei mindestens 0,3 K gewichtetem Defizit weitere 0,5 K dazu.
- Bei höchstens 0,1 K Defizit aller anfordernden Räume und höchstens einem Drittel aktiver Zonen wird 1 K abgezogen, bei Außenwerten bis 0 °C nur 0,5 K. Sonst bleibt der Sollwert unverändert. Der Modellwert bleibt zwischen 20 °C und dem gemeldeten Maximum und höchstens 2 K über dem Sollwert. Alle Schwellen sind Modellannahmen.
- Der Recorder speichert den Simulationsstatus mit einem Zeitstempel und den zusammengehörigen Messwerten. Die Attribute des Vergleichssensors enthalten die Mittelwerte für 24, 48 und 72 Stunden aus gültigen Stichproben. Pro Fünfminutenintervall zählt höchstens eine Stichprobe. Unterbrechungen bleiben Lücken. Die Auswertung beginnt mit der Installation.

Unter **Konfigurieren** können Räume mit Westfenstern und ein Direktstrahlungssensor in W/m² gewählt werden. Sonnenhöhe ab 3°, Azimut 210–330° und mindestens 20 W/m² markieren mögliche Westsonne, ein Sonnenstand unter dem Horizont die Nacht. Ohne Strahlungswert reicht der Sonnenstand allein nicht für die Vergleichsgruppe. Für beide Gruppen werden die Temperaturtrends bei inaktiver Zone und konstantem Sollwert separat ermittelt. Ein Fenster erfordert mindestens 30 Minuten und Abstände bis 7,5 Minuten. Die Strahlung kann eine Prognose sein. Diese Gruppen ändern den simulierten Sollwert nicht.

## Thermische Raumanalyse in 0.5.0

Alle 15 Minuten wertet die Integration die letzten 72 Stunden aus dem Home-Assistant-Recorder aus. Der Verlauf der gewählten Klimaentitäten muss inklusive der Attribute aufgezeichnet sein. Bereits vorhandene Daten zählen ab der ersten Auswertung. Ein Neustart beginnt die Messreihe nicht von vorn.

Zwei Sensoren pro Raum zeigen die typische Temperaturänderung in Kelvin pro Stunde. Ein Wert von −0,4 K/h entspricht einem Rückgang um 0,4 °C pro Stunde.

- **Aufheizrate** berücksichtigt Zeitfenster mit durchgehend gemeldetem Heizbedarf und anfangs mindestens 0,3 K Abstand unter Soll. Auch ein Temperaturabfall trotz Anforderung geht ein.
- **Temperaturtrend ohne Heizbedarf** nutzt Phasen mit inaktiver oder ausgeschalteter Zone. Nachwärme, Sonne und benachbarte Räume können zu positiven Werten führen.

Für jedes Fenster werden mindestens drei Meldungen über mindestens 30 Minuten benötigt. Wechsel des Sollwerts oder Heizstatus, ungültige Daten und Meldeabstände über 45 Minuten trennen die Abschnitte. Pro Fenster wird die Änderung zwischen erstem und letztem Messpunkt durch die Dauer geteilt. Die Sensoren zeigen den Median dieser Raten, bei fehlenden Fenstern bleibt der Wert unbekannt. Benachbarte Fenster können einen Endpunkt teilen.

**Junkers Raumanalyse** zählt Räume mit mindestens einem Fenster in beiden Kategorien. Das Attribut `rooms` liefert je Zone die Raten, Zahl und Dauer der Fenster, Temperaturspanne und erfasste Stunden. Die Stunden berücksichtigen Abstände zwischen gültigen Meldungen bis 45 Minuten. Die Zahl der Fenster ist keine Zahl unabhängiger Heizzyklen. Einzelne Fenster und unterschiedliche Wetterlagen erlauben keine verlässliche Aussage über die Gebäudedämmung. Die gemeldete Heizanforderung ist kein Nachweis für eine aktive Flamme.

## Verbrauch und Taktung in 0.4.0

Über **Konfigurieren** einen kumulativen Zähler in m³ oder m3 auswählen. Prioritätsräume müssen bereits zur Zonenauswahl gehören. Ihre Einstellungen bleiben lokal. Nach dem Speichern wird der Eintrag neu geladen.

- Die Tageswerte und die vergangenen 60 Minuten summieren positive Änderungen zum Zeitpunkt ihrer Meldung. Der Standardgrenzwert beträgt 0,10 m³ pro Schritt. Auflösung, Meldeabstand und Leistung bei der Wahl berücksichtigen. Rückgänge, zu große Schritte und fehlende Werte werden gezählt. Danach beginnt ein neuer Abschnitt. Die Summen können daher Teilmengen sein. Keine Rückrechnung über Datenlücken.
- Die Zeit seit der letzten Zähleränderung ist kein Verbindungsstatus. Ein unveränderter Stand kann auch Stillstand bedeuten. Ohne geeignete Messreihe bleibt der Wert unbekannt.
- Bei maximal 20 Minuten zwischen Änderungen und lückenlos beobachteter Flamme innerhalb desselben Tages wird der Zuwachs den enthaltenen Brennphasen zugerechnet. Die Aufteilung erfolgt proportional zur Brenndauer. Warmwasser hat Vorrang. Unklare Betriebsart, lange Intervalle, Tageswechsel und Zeitfenster ohne Flamme gehen in den ungeklärten Rest ein. Modulation und verzögerte Meldungen begrenzen die Aussagekraft.
- Die Kurzlaufquote bezieht sich auf vollständige Phasen unter drei Minuten. Der Brenneranteil bezieht sich auf die beobachtete Zeit. Die Pausenmessung verlangt zwei bestätigte Übergänge innerhalb des Tages. Das Attribut `outside_bands` gruppiert Starts und Beobachtungszeit nach Außentemperatur in 5-K-Schritten. Kurze Beobachtungszeiten sind wenig belastbar.
- Die Auswertung der Heizstarts ohne Bedarf erfordert Heizbetrieb, inaktives Warmwasser und vollständige Zonenmeldungen beim Start. Verzögerungen und nicht erfasste Heizflächen können das Ergebnis beeinflussen. Die Attribute `assessed` und `unknown` geben die Stichprobengröße und die Zahl fehlender Zuordnungen an.
- Das größte Raumdefizit ist der höchste positive Abstand zwischen Soll- und Isttemperatur. Das Attribut `target_minus_actual` enthält auch negative Abstände. Prioritätsräume werden gesondert gezählt, ohne Sollwerte zu ändern.

## Brenneranalyse ab 0.3.0

Mit aktivem Recorder liest die Integration minütlich den Verlauf ab lokaler Mitternacht bis zehn Sekunden vor dem Abruf. Flamme, Heizbetrieb und Warmwasser müssen in der Aufzeichnung enthalten sein. Nach Neustarts wird der Tag aus dem Verlauf neu berechnet.

- Ein Start ist ein beobachteter Wechsel von aus auf an. Eine nach einer Lücke bereits aktive Flamme zählt nicht als neuer Start.
- Die Laufzeit umfasst alle beobachteten Flammenabschnitte, auch laufende und über Mitternacht reichende. Mittelwert, letzte Dauer und Kurzläufe beziehen sich nur auf heute vollständig beobachtete Phasen. Unter drei Minuten gilt hier als Kurzlauf, eine frei gewählte Auswertungsschwelle. Ohne vollständige Phase sind diese Angaben unbekannt.
- Während die Flamme aktiv ist, hat das Warmwassersignal Vorrang. Warmwasser aus und Heizbetrieb an zählt als Heizzeit. Übrige Abschnitte bleiben ungeklärt. Das ist eine Zuordnung nach Gerätesignalen und keine Verbrauchsmessung.
- Die Abdeckung gibt an, für welchen Anteil des bisherigen Tages ein definierter Flammenzustand im Recorder vorliegt. Nicht gemeldete Ausfälle oder veraltete Zustände können unerkannt bleiben. Unbekannte Flammenzeiten zählen zu keiner Laufzeit.

## Cerasmarter ab 0.2.0

Beim Laden erkennt die Integration ein einzelnes über MQTT Discovery registriertes Cerasmarter-Gerät anhand seiner MQTT-Kennungen für Vorlauf, Sollwert und Flamme. Die Namen der Entitäten sind frei wählbar. Bei mehreren passenden Geräten oder fehlenden Pflichtquellen bleibt nur der Zonensensor aktiv. Nach einem späteren Hinzufügen oder Umbenennen die Integration neu laden. Nach einem Code-Update Home Assistant neu starten. Die bestehende Zonenauswahl bleibt erhalten.

- **Junkers Betriebszustand** zeigt Flamme aktiv, nur Pumpe oder Ruhe. Eine Flamme allein verrät nicht, ob gerade der Speicher geladen wird. Bei unbekannter Flamme oder unklarem Pumpenstatus ohne Flamme ist der Zustand nicht verfügbar.
- **Junkers Vorlaufabweichung** erfasst Ist minus Soll in Kelvin als Messreihe. Bei 35 °C Ist und 37 °C Soll ergibt sich −2 K. Fehlt einer der beiden Werte, gibt es keinen Messpunkt.

Die Attribute des Betriebszustands enthalten die letzten Meldungen. Temperaturen in °C sind `feed` (Vorlauf), `target` (Soll), `maximum`, `outside`, `water` und `water_target`. Weitere Felder sind `flame`, `pump`, `operation` (Heizbetrieb), `hot_water` und `error` (Fehlercode). `missing` nennt fehlende Werte und `sources` die Quellentitäten.

Für Zeitreihen der Rohdaten die Originalentitäten in **Verlauf** auswählen. Home Assistant zeichnet Änderungen gemäß den lokalen Recorder-Einstellungen auf. Die Integration ändert diese Einstellungen nicht, erfasst keine rückwirkenden Daten und erkennt keine veralteten MQTT-Werte, die weiterhin als gültig gemeldet werden.

## Was bedeutet der Zonensensor?

Der Sensor zählt ausgewählte Klimaentitäten mit `hvac_action=heating`. Er reagiert auf Zustandsänderungen. Die Attribute listen heizende und nicht auswertbare Entitäten auf. Bei einer Teilauswertung zählt er nur bekannte Meldungen. Fehlen alle Meldungen, ist der Sensor nicht verfügbar. Bei einer unterbrochenen Verbindung können alte Meldungen erhalten bleiben. Eine Alterserkennung ist noch nicht enthalten.

Beispiel mit drei Zonen: Eine meldet Heizen, eine Leerlauf und eine ist offline. Der Sensor zeigt 1, im Attribut `unavailable_zones` steht die dritte Zone. Der Wert sagt nichts über Ventilöffnung, Brennerbetrieb oder Gasverbrauch aus.

## Geplante Schritte

- C1 für die Thermenregelung, C2 für begrenzte Sollwertkorrekturen und C3 für koordinierte Heizphasen getrennt erproben.
- Zeitplanquelle unabhängig von der Regelstufe wählen.

Die Auswahl der Räume bleibt im lokalen Home Assistant. Dieses Projekt ist unabhängig von JunkersControl und Tado.

## Tests

`python -m unittest discover -s tests` prüft die Auswertung ohne laufende Home-Assistant-Instanz.
