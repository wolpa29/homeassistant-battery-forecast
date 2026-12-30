# <img src="../assets/icon.png" width="38" alt=""> Battery Forecast

Home Assistant ab 2026.12 · [English](../README.md) · [Sensoren und Beispiele](reference.md) · [Version 0.2.0](https://github.com/wolpa29/homeassistant-battery-forecast/releases/tag/v0.2.0)

**Reicht der Akku bis zum Sonnenaufgang?** Battery Forecast zeigt, wann dein Heimspeicher voraussichtlich voll ist und wann er die Reserve erreicht. Die Integration berechnet den Ladestand (SoC) lokal und greift nie in die Ladesteuerung ein.

<p align="center">
  <img src="../assets/card-de.png" width="430" alt="Um 09:00 Uhr liegt der Ladestand bei 42 %. Für die erste Viertelstunde rechnet das Profil mit 950 W Hausverbrauch.">
  <br><sub>Um 11:48 Uhr ist der Akku voll. Am nächsten Morgen um 06:06 Uhr erreicht er die Reserve von 15 %.</sub>
</p>

## 1. Installieren

<!-- ha-marketplace:exclude-start -->
[![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wolpa29&repository=homeassistant-battery-forecast&category=integration)
[![Im Home Assistant Marketplace öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=wolpa29&repository=homeassistant-battery-forecast&category=integration)
<!-- ha-marketplace:exclude-end -->

- **HACS** · Suche nach **Battery Forecast** und wähle **Herunterladen**.
- **Marketplace** · Wähle bei **Battery Forecast** die Option **Installieren**.

**Starte Home Assistant neu.** Bei der ersten Einrichtung öffne **Einstellungen → Geräte & Dienste → Integration hinzufügen → Battery Forecast**.

**Update von Battery SoC Forecast?** Behalte deinen Eintrag und nutze **⋮ → Neu konfigurieren**. Deine Sensor-IDs und selbst vergebenen Namen bleiben erhalten. [Hinweise zum Update](reference.md#updating)

## 2. Drei Sensoren auswählen

So sehen die Werte aus, wenn dein Akku gerade 1 kW abgibt.

| Ladestand | Ladeleistung | Entladeleistung |
| ---: | ---: | ---: |
| 50 % | 0 W | 1.000 W |

Wähle getrennte Leistungssensoren in W oder kW. Gib die volle Kapazität vor Abzug der Reserve ein. Bei **10 kWh** Kapazität, **50 %** Ladestand und **10 %** Reserve kann der Akku etwa **4 Stunden** lang 1 kW liefern.

## 3. Solarstrom und Hausverbrauch einbeziehen

Für eine Kurve wie im Bild aktiviere **PV-Erzeugung und Hausverbrauch einbeziehen**.

- Wenn alle Anlagen den Speicher laden, wähle in [PV Forecast](https://github.com/wolpa29/homeassistant-pv-forecast) am Gesamtgerät **Prognoseleistung** (früher **Leistung**).
- Wähle den gesamten Hausverbrauch ohne Batterieladung. Gib die Leistungsgrenzen des Wechselrichters auf der Wechselstromseite in Watt ein. 0 bedeutet unbegrenzt.

Das voreingestellte Profil lernt aus lokal gespeicherten Stundenwerten der letzten 14 Tage. Bis genügend Daten vorliegen, nutzt es den geglätteten Verbrauch oder den aktuellen Messwert. [Tagesprofil und Datenschutz](reference.md#household-demand-and-privacy)

## 4. Karte hinzufügen

Lade die Seite neu. Wähle **Dashboard bearbeiten → Karte hinzufügen → Battery Forecast** und den Hauptsensor mit dem Ladestand in Prozent. Ziehe über die Kurve, um den Wert zu einer bestimmten Uhrzeit zu sehen.

[Manuelle Installation](reference.md#manual-installation) · [Karten-YAML](reference.md#dashboard-card) · [Reservewarnungen](reference.md#reserve-alerts)

Ab Version 0.2.0 gilt die Lizenz [GPL-3.0-only](../LICENSE).
