# Battery SoC Forecast

Home Assistant ab 2026.12 · [English](../README.md) · [Sensoren und Beispiele](reference.md)

Reicht der Akku bis zum Sonnenaufgang? Genau das wollte ich morgens und abends auf einen Blick sehen. Die Integration liest deine Sensoren und berechnet die Kurve lokal. Sie greift nicht in die Ladesteuerung ein.

<p align="center">
  <img src="../assets/card-de.png" width="430" alt="Beispiel mit 42 % Ladestand, vollem Akku um 11:48 Uhr und 15 % Reserve am nächsten Morgen">
  <br><sub>Beispiel · Um 11:48 Uhr ist der Akku voll. Am nächsten Morgen um 07:18 Uhr erreicht er die Reserve.</sub>
</p>

## 1. Installieren

[![Im Home Assistant Marketplace öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=wolpa29&repository=homeassistant-battery-forecast&category=integration)

Wähle **Installieren** und verbinde bei Bedarf GitHub. Du kannst auch unter **Einstellungen → Marketplace** [diesen GitHub-Link](https://github.com/wolpa29/homeassistant-battery-forecast) hinzufügen. Wähle als Typ **Integration**.

Starte Home Assistant neu. Falls sich die Einrichtung nicht öffnet, gehe zu **Einstellungen → Geräte & Dienste → Integration hinzufügen → Battery SoC Forecast**.

**Du nutzt schon 0.0.x?** Erstelle ein Backup und installiere das Update unter **Einstellungen → Updates**. Behalte deinen Eintrag und prüfe über **⋮ → Neu konfigurieren** die Einheiten der Sensoren.

## 2. Drei Sensoren auswählen

So sollten die Werte aussehen, wenn dein Akku gerade 1 kW abgibt.

| Feld | Beispiel | Welcher Wert? |
| --- | ---: | --- |
| Ladestand | 50 % | Aktueller Akkustand |
| Ladeleistung | 0 W | Leistung, die in den Akku fließt |
| Entladeleistung | 1.000 W | Leistung, die der Akku abgibt |

Laden und Entladen brauchen zwei getrennte Sensoren in W oder kW. Beide Werte sind positiv oder null. Die inaktive Richtung zeigt null an.

Gib die Kapazität bei 100 % an. Reserve und Ladegrenze trägst du separat ein. Bei **10 kWh** Kapazität, **50 %** Ladestand und **10 %** Reserve bleiben **4 kWh** übrig. Bei 1 kW reicht das für etwa **4 Stunden**.

## 3. Optional mit Solarstrom rechnen

Für eine Kurve wie im Bild aktiviere **PV-Erzeugung und Hausverbrauch einbeziehen**.

- **PV-Prognose** → Wähle die Gesamtprognose (*Leistung* oder *Vorsichtige Prognoseleistung*) aus [PV Forecast](https://github.com/wolpa29/homeassistant-pv-forecast).
- **Gesamter Hausverbrauch** → Wähle den Verbrauch des Hauses ohne Batterieladung. Dein Netzbezug kann auch bei laufender Waschmaschine 0 W betragen.

Bis zur nächsten Aktualisierung rechnet die Prognose mit gleichbleibendem Verbrauch. Fehlen die PV-Daten, verwendet sie die aktuelle Batterieleistung.

## 4. Karte hinzufügen

Lade die Seite neu. Wähle **Dashboard bearbeiten → Karte hinzufügen → Battery SoC Forecast** und den Hauptsensor mit dem Ladestand in Prozent. Ziehe über die Kurve, um den Wert zu einer bestimmten Uhrzeit zu sehen.

[Manuelle Installation](reference.md#manual-installation) · [Karten-YAML](reference.md#dashboard-card) · [Beispiel für Automationen](reference.md#sensors-and-automation)
