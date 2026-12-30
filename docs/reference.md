# Battery Forecast reference

[Setup](../README.md) · [Deutsch](README.de.md) · [Dashboard card](#dashboard-card) · [Reserve alerts](#reserve-alerts)

Battery Forecast 0.2.0 requires Home Assistant 2026.12 or newer. From version 0.2.0, the project is licensed under [GPL-3.0-only](../LICENSE).

## Manual installation

1. Back up Home Assistant and any files you added to the integration directory. Read [Updating](#updating) before replacing an older version.
2. Download [battery_soc_forecast-0.2.0.zip](https://github.com/wolpa29/homeassistant-battery-forecast/releases/download/v0.2.0/battery_soc_forecast-0.2.0.zip) and extract it into a temporary directory.
3. Copy the complete `custom_components/battery_soc_forecast` folder to `/config/custom_components/battery_soc_forecast`. Replace the previous integration folder as a whole so removed files do not linger.
4. Restart Home Assistant. For a first installation, follow [the setup steps](../README.md). For an upgrade, keep the existing entry.

For a Marketplace or HACS installation, use the same manager for subsequent releases. For a manual installation, repeat the steps above with the newer package.

## Updating

When updating from 0.1.0 or earlier, keep the existing entry. Open **⋮ → Reconfigure** to check the sensors, capacity and inverter limits. The exact default title **Battery SoC Forecast** becomes **Battery Forecast**. Custom titles and registered sensor IDs stay in place. The integration domain remains `battery_soc_forecast`.

Solar mode now defaults to **Learned daily profile**. To keep the previous calculation, select **Current reading** under **Consumption forecast**.

### Updating the PV source

If you used a second forecast in an older version of [PV Forecast](https://github.com/wolpa29/homeassistant-pv-forecast), select **Power** on the site device. In German, look for **Prognoseleistung** (formerly **Leistung**). Setup suggests the site total when it finds one unambiguous, usable total.

For example, if the roof and carport both charge one battery, use their total. If only the roof charges it, select the roof sensor and confirm **Use just this array**. Reconfiguring an existing single-array selection keeps that choice.

### Upgrading from 0.0.x

The migration links the old main sensor to the existing entry to preserve history and dashboard links. Check that the charge level has a % unit and both power sensors have units such as W or kW. The obsolete planned load field is removed.

## Dashboard card

Refresh the dashboard after restarting Home Assistant. Open **Edit dashboard → Add card → Battery Forecast**. The card registers automatically. Select the integration’s main percentage sensor in the visual editor. A PV power forecast or a plain battery reading cannot supply a charge curve.

A new installation with default names typically uses this YAML.

```yaml
type: custom:battery-soc-forecast-card
entity: sensor.battery_forecast
```

An existing installation may still use the following configuration. Use the actual entity ID shown on your device.

```yaml
type: custom:battery-soc-forecast-card
entity: sensor.battery_soc_forecast
```

Select a time window to zoom in. Drag across the chart or use the arrow keys to inspect a point. The summary describes the complete forecast, even when zoomed in. The header opens the sensor details. A dash means no crossing is predicted within the available time. **Forecast ended** means the predicted limit time has passed and the card is awaiting an update.

## Choose a calculation

Both modes require a measured state of charge (SoC) in percent. Select separate charging and discharging sensors in W or kW. Use nonnegative values, with zero for the inactive direction. Enter the energy represented by a full battery before deducting the reserve. Set the lower and upper limits, a horizon of 1–168 hours and a refresh interval of 30–3,600 seconds.

### Current battery power

The linear projection holds measured battery power constant. A 10 kWh battery at 50% with a 10% reserve has 4 kWh available. At 1 kW discharge the reserve is four hours away. The active curve ends at the earlier of the configured horizon and the limit. The calculated remaining duration can extend beyond the chart.

### Solar and consumption

Enable **Include solar production and house load**. Select the [PV source](#updating-the-pv-source) and the **total household demand excluding battery charging**. Grid import can be zero while your house is drawing power from storage.

The forecast subtracts estimated household demand from solar production for each 15-minute interval. It uses only the remaining time of the first interval. A crossing between quarter hours appears at its calculated time, followed by a flat segment until the end of that interval.

- **Power limits** apply to AC charging and discharging before losses. Set either to 0 W for unlimited power in that direction. If a 3 kW inverter receives 8 kW of surplus solar power, enter 3,000 W as the charge limit.
- **Efficiency** defaults to 100% in each direction. Enter known AC-to-battery and battery-to-AC efficiencies to account for losses. Linear mode uses battery-side readings directly.
- **PV format** requires `forecast` pairs of ISO interval start and watts, on quarter-hour boundaries. An explicit `forecast_format` must be `["datetime", "pv_power_w"]`. The sensor may display kW while the curve remains in W. For older sources without format metadata, use a sensor in W.

### Household demand and privacy

| Consumption forecast | How demand is estimated |
| --- | --- |
| **Learned daily profile** | For each local hour, use the median hourly demand from at least three different dates in the past 14 days. For hours without enough data, use smoothed demand or the current reading. |
| **Smoothed demand** | Average the last hour by elapsed time, excluding the highest and lowest 5% of observed time. With less than 15 minutes of usable data, use the current reading. |
| **Current reading** | Apply the latest reading to every interval. A brief load spike can therefore change the entire overnight estimate. |

The card shows the estimated demand and method for the first interval. Later hours may use a different estimate. For example, **Home load · Profile 950 W** describes the starting interval only.

The profile can start with existing hourly power statistics from Home Assistant Recorder. Without them, it learns from live readings. A locally learned hour needs at least 45 minutes of coverage. Missing readings do not count as zero. The profile uses local time, and a repeated hour during a clock change counts as one date.

Battery Forecast calculates locally. Profile mode stores up to 14 days of hourly averages and a hashed meter identifier in Home Assistant’s private storage. The profile file contains no raw readings or sensor names. Changing to a different meter starts a separate history. Removing the integration entry deletes its profile. The other methods use no additional persistent history. Home Assistant’s own Recorder settings and any external services used by your sensor providers are separate.

### Missing data and warnings

| Situation | What happens |
| --- | --- |
| Missing, restored or invalid SoC | The forecast is unavailable. Check the diagnostic status sensor. |
| Missing household reading, expired or malformed PV data, or no current PV interval | The calculation switches to measured battery power if both power readings are valid. Otherwise it is unavailable. |
| Later PV gap or end of coverage | The curve stops at the last covered time. No solar value is extended across the gap. |
| Valid cached or partial PV source | The card flags the source. It can still cover the whole requested horizon. |
| Missing or invalid battery power, or charging and discharging both positive | With valid SoC, solar and household readings, the solar curve remains visible with a warning. A linear projection cannot use these readings. |

Actual demand, inverter policy, weather and temperature can change the result. Battery Forecast never controls the inverter. Keep the battery’s own protections and charge limits enabled.

## Sensors and automation

The main sensor reports the measured percentage. Six more sensors show projected end level, time to the next limit, first charge-limit and reserve times, active mode and diagnostic status. A time that cannot be determined is unknown. Status remains available if a required reading fails.

When a measured limit is already reached and the projection stays there, the time holds at the first observation during this run. Leaving the limit, losing the SoC reading or reloading the entry resets that observation.

### Reserve alerts

Use either template as a **condition** in an automation. Replace the battery ID with your actual main sensor ID. Both examples require a fresh calculation and a future reserve time within two hours and within the available curve. A condition alone does not send a notification.

**Strict.** Accept only a forecast with status `ok`.

```yaml
condition: template
value_template: >-
  {% set b = 'sensor.battery_forecast' %}
  {% set t = as_timestamp(now()) %}
  {% set start = as_timestamp(state_attr(b, 'generated_at'), none) %}
  {% set end = as_timestamp(state_attr(b, 'forecast_end'), none) %}
  {% set reserve = as_timestamp(state_attr(b, 'empty_at_iso'), none) %}
  {% set interval = state_attr(b, 'update_interval_seconds') | int(0) %}
  {{ has_value(b) and state_attr(b, 'status') == 'ok'
     and start is not none and 0 <= t - start < interval
     and end is not none and reserve is not none
     and t < reserve <= end and reserve - t <= 7200 }}
```

**Allow a shorter solar horizon.** This also accepts a forecast cut short solely by a later PV gap. For example, the reserve may be one hour away even if the last few minutes of a 24-hour forecast are missing. It excludes cached or partial PV sources, battery power warnings and linear fallback.

```yaml
condition: template
value_template: >-
  {% set b = 'sensor.battery_forecast' %}
  {% set t = as_timestamp(now()) %}
  {% set start = as_timestamp(state_attr(b, 'generated_at'), none) %}
  {% set end = as_timestamp(state_attr(b, 'forecast_end'), none) %}
  {% set reserve = as_timestamp(state_attr(b, 'empty_at_iso'), none) %}
  {% set interval = state_attr(b, 'update_interval_seconds') | int(0) %}
  {% set status = state_attr(b, 'status') %}
  {% set shorter = status == 'partial'
     and state_attr(b, 'mode_key') == 'advanced'
     and state_attr(b, 'reason') == 'pv_gap'
     and state_attr(b, 'coverage_shortened') is true %}
  {{ has_value(b) and (status == 'ok' or shorter)
     and state_attr(b, 'pv_condition') is none
     and state_attr(b, 'power_issue') is none
     and start is not none and 0 <= t - start < interval
     and end is not none and reserve is not none
     and t < reserve <= end and reserve - t <= 7200 }}
```

### Main sensor attributes

The live `forecast` attribute contains pairs of offset-aware ISO timestamps and SoC percentages. Recorder excludes the curve, creation and end times and the first interval’s household demand. Numerical sensor states remain available for history. Calculations use UTC across clock changes. Local times carry their UTC offset.

| Attribute | Meaning |
| --- | --- |
| `full_at_iso`, `empty_at_iso` | First charge-limit and reserve timestamps, including the UTC offset, or null |
| `full_at`, `empty_at` | Compatibility fields in local HH:MM or N/A |
| `generated_at`, `forecast_end`, `forecast_end_soc` | Creation time, last covered timestamp and its projected percentage |
| `remaining_time` | Hours to the next limit or null when no estimate is available |
| `mode_key`, `mode` | Stable code (`linear`, `advanced`, `idle`, `full`, `empty`) and the legacy label |
| `status`, `reason` | `ok`, `partial` or `linear_fallback`, with an optional reason code |
| `power_issue` | `power_unavailable`, `invalid_power`, `conflicting_power` or null |
| `pv_condition`, `coverage_shortened` | `pv_cached`, `pv_partial` or null, plus a separate flag for a solar curve ending early |
| `household_w`, `load_method` | First interval’s demand in W and method (`profile`, `smoothed` or `instant`). Both are null outside solar mode. |
| `interval_minutes`, `update_interval_seconds` | Nominal forecast spacing and separate recalculation interval |
| `min_soc_limit`, `max_soc_limit` | Configured reserve and charge limit in percent |

## Development

From the repository root in an isolated Python 3.14 environment, run these checks. Playwright and Chromium enable the dashboard tests.

```bash
python -m pip install -r requirements-test.txt
python -m pip install playwright==1.66.1
python -m playwright install chromium
python -m pytest -q -rs
ruff check custom_components tests
node --check custom_components/battery_soc_forecast/www/card.js
```

Tests use synthetic data and a temporary Home Assistant configuration. They cover setup, migration, reconfiguration, unavailable sources, the chart horizon, unit conversion, daylight saving time, storage and changing household demand. The old pyscript implementation remains in `archive/` for reference.
