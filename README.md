# <img src="assets/icon.png" width="38" alt=""> Battery Forecast

Home Assistant 2026.12+ · [Deutsch](docs/README.de.md) · [Sensors & examples](docs/reference.md) · [Release 0.2.0](https://github.com/wolpa29/homeassistant-battery-forecast/releases/tag/v0.2.0)

**Will your home battery last until sunrise?** Battery Forecast shows when it should be full and when it will reach its reserve. It forecasts the state of charge (SoC) locally and never controls the battery.

<p align="center">
  <img src="assets/card.png" width="430" alt="At 09:00 the battery is at 42%. The profile estimates 950 W of household demand for the first interval.">
  <br><sub>Full at 11:48. Back at the 15% reserve at 06:06 the next morning.</sub>
</p>

## 1. Install

<!-- ha-marketplace:exclude-start -->
[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wolpa29&repository=homeassistant-battery-forecast&category=integration)
[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=wolpa29&repository=homeassistant-battery-forecast&category=integration)
<!-- ha-marketplace:exclude-end -->

- **HACS** · Search for **Battery Forecast** and select **Download**.
- **Marketplace** · Open **Battery Forecast** and select **Install**.

**Restart Home Assistant.** For a new installation, go to **Settings → Devices & services → Add integration → Battery Forecast**.

**Updating from Battery SoC Forecast?** Keep your entry and use **⋮ → Reconfigure**. Sensor IDs and custom names stay in place. [Upgrade notes](docs/reference.md#updating)

## 2. Pick three sensors

For a battery discharging at 1 kW, look for these readings.

| State of charge | Charging power | Discharging power |
| ---: | ---: | ---: |
| 50% | 0 W | 1,000 W |

Use separate power sensors in W or kW. Enter the full capacity before deducting the reserve. A **10 kWh** battery at **50%** with a **10%** reserve can supply 1 kW for about **4 hours**.

## 3. Add solar and household demand

For a curve like the one above, turn on **Include solar production and house load**.

- In [PV Forecast](https://github.com/wolpa29/homeassistant-pv-forecast), choose **Power** for the whole site if all arrays charge the battery.
- Select **Total household power** excluding battery charging. Enter the inverter’s AC limits in watts. Zero means unlimited.

The default profile learns from up to 14 days of hourly averages stored locally. Until it has enough data, it uses smoothed demand or the current reading. [Profile settings and privacy](docs/reference.md#household-demand-and-privacy)

## 4. Add the card

Reload the page. Open **Edit dashboard → Add card → Battery Forecast** and select the main percentage sensor. Drag across the curve to see the charge at a particular time.

[Manual installation](docs/reference.md#manual-installation) · [Card YAML](docs/reference.md#dashboard-card) · [Reserve alerts](docs/reference.md#reserve-alerts)

Licensed under [GPL-3.0-only](LICENSE) from version 0.2.0.
