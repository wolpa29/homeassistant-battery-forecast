# Battery SoC Forecast

Home Assistant 2026.12+ · [Deutsch](docs/README.de.md) · [Sensors & examples](docs/reference.md)

Will the battery last until sunrise? I built this card so I could see when my battery might hit its reserve. It reads your sensors and runs locally. It never changes how the battery charges.

<p align="center">
  <img src="assets/card.png" width="430" alt="Example battery forecast from 42% to full at 11:48, then down to the 15% reserve at 07:18">
  <br><sub>Example day · Full by 11:48. Back at the 15% reserve by 07:18 the next morning.</sub>
</p>

## 1. Install

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=wolpa29&repository=homeassistant-battery-forecast&category=integration)

Select **Install** and connect GitHub if prompted. You can also paste [this repository URL](https://github.com/wolpa29/homeassistant-battery-forecast) into **Settings → Marketplace → Add from link**. Choose **Integration** if asked.

Restart Home Assistant. If setup doesn't open, go to **Settings → Devices & services → Add integration → Battery SoC Forecast**.

**Already using 0.0.x?** Back up first, then update under **Settings → Updates**. Keep your existing entry. Check the units below via **⋮ → Reconfigure**.

## 2. Pick three sensors

For a battery discharging at 1 kW, these are the readings I'd expect.

| Field | Example | What to select |
| --- | ---: | --- |
| State of charge | 50% | Current battery level |
| Charging power | 0 W | Power going into the battery |
| Discharging power | 1,000 W | Power coming out of the battery |

Use two separate power sensors in W or kW. Both readings must be positive or zero. The inactive direction reads zero.

Enter the capacity at 100%, then set your reserve and charge limit. A **10 kWh** battery at **50%** with a **10%** reserve has **4 kWh** left to use. At 1 kW that's about **4 hours**.

## 3. Include solar if you have it

Turn on **Include solar production and house load** for a curve like the one above.

- **PV forecast** → Choose *Forecast power* or *Safe forecast power* from [PV Forecast Planner](https://github.com/wolpa29/homeassistant-pv-forecast-planner).
- **Total household power** → Choose whole-home consumption excluding battery charging. Grid import can be zero while your house is using power.

The calculation holds that reading steady until the next update. Without solar data it uses the battery's current power.

## 4. Add the card

Reload the page. Open **Edit dashboard → Add card → Battery SoC Forecast** and select the main percentage sensor. Drag across the curve to see a time and charge level.

[Manual installation](docs/reference.md#manual-installation) · [Card YAML](docs/reference.md#dashboard-card) · [Reserve alert example](docs/reference.md#sensors-and-automation)
