# Battery SoC Forecast reference

[Back to setup](../README.md)

## Manual installation

1. Back up Home Assistant and any files you added to the integration directory. Read the upgrade notes before replacing an older version.
2. Download [battery_soc_forecast-0.1.0.zip](https://github.com/wolpa29/homeassistant-battery-forecast/releases/download/v0.1.0/battery_soc_forecast-0.1.0.zip). Extract it into a temporary directory.
3. Copy the complete `custom_components/battery_soc_forecast` folder to `/config/custom_components/battery_soc_forecast`. Replace the previous integration folder as a whole so removed files do not linger.
4. Restart Home Assistant. For a first installation, follow [the setup steps](../README.md). For an upgrade, keep the existing entry.

The Marketplace manages updates for repositories installed through it. If you copy files manually, repeat these steps with the newer release when you update.

## Upgrading from 0.0.x

Keep the existing entry so the migration can preserve its main entity ID, history and dashboard links. Check that the charge level has a % unit and both power sensors have units such as W or kW. For solar mode, use total household consumption excluding battery charging. The old planned load setting is removed. Use **⋮ → Reconfigure** to change the inputs.

## Dashboard card


After restarting Home Assistant, refresh the dashboard page and select **Edit dashboard → Add card → Battery SoC Forecast**. The card is registered automatically. Pick the main percentage sensor in the visual editor. For a dashboard in YAML mode, use your own sensor ID.

```yaml
type: custom:battery-soc-forecast-card
entity: sensor.battery_soc_forecast
```

Select a time window to zoom into the curve. Drag across the chart or use the arrow keys to inspect a point. The summary describes the complete forecast, even when zoomed in. The header opens the sensor details. A dash means no crossing is predicted within the available time.

## Choose a calculation

**Current battery power** needs three distinct readings. Select the actual state of charge in percent, a positive charging power and a separate positive discharging power. The inactive direction should report zero. W and kW are converted automatically. Enter the energy represented by a full battery before deducting the reserve. Set the lower and upper limits, horizon from 1 to 168 hours and refresh interval from 30 to 3,600 seconds.

For a 10 kWh battery at 50% with a 10% reserve, 4 kWh are available. A constant discharge of 1 kW reaches the reserve after 4 hours. The plotted projection ends at the earlier of the configured horizon and the limit. The calculated remaining duration can extend beyond the chart.

**Solar and consumption** adds a second setup step. Choose a power forecast from [PV Forecast Planner](https://github.com/wolpa29/homeassistant-pv-forecast-planner) and the **total household demand excluding battery charging**. Using grid import alone can incorrectly show a charging battery while the home draws power from storage. This mode uses all of the following inputs.

| Input | Meaning |
| --- | --- |
| Solar power | A 15-minute `forecast` attribute with pairs of ISO interval start and watts. The first partial interval uses only its remaining time. Both regular and conservative projections work. |
| Household power | Each update subtracts the latest measured household demand from every PV interval. If this reading is missing, the model uses measured battery power. |
| Efficiency | AC-to-battery and battery-to-AC efficiencies. Both default to 100%. The measured battery power used in linear mode needs no conversion loss. |
| Power limits | Optional maximum AC-side charging and discharging power in W. Set either to zero for no cap in that direction. |

If the PV data starts too late, is malformed or has expired, the model switches to the linear projection. A later gap or the final covered interval ends the simulation. The last PV value is never extended into an uncovered period. A valid cached or partial source is flagged in the forecast status.

These are projections based on current conditions. Actual demand, inverter policy, weather and temperature can change the result. Keep the battery's own hardware protections and charge limits enabled.

## Sensors and automation

With the default English names, the first configuration creates `sensor.battery_soc_forecast` and six related sensors on the same device. The main state remains the current measured percentage. Additional sensors expose the projected charge at the end of the curve, time to the next limit, first expected charge-limit and reserve timestamps, active mode and diagnostic status. A time that cannot be determined is unknown. Status remains available if a required reading fails.

Example condition for a projected reserve crossing within the next two hours, using the default entity ID.

```yaml
condition: template
value_template: >-
  {% set battery = 'sensor.battery_soc_forecast' %}
  {% set reserve = as_timestamp(state_attr(battery, 'empty_at_iso'), none) %}
  {{ has_value(battery) and state_attr(battery, 'status') == 'ok'
     and reserve is not none and 0 <= reserve - as_timestamp(now()) <= 7200 }}
```

The live `forecast` attribute contains pairs of offset-aware ISO timestamps and SoC percentages. It is excluded from Recorder to keep long forecasts out of the database. Numerical states remain available for history. UTC drives interval calculations even during clock changes. Local times carry their UTC offset. The initial reading and exact ending point can lie between quarter hours.

| Main sensor attributes | Data |
| --- | --- |
| `full_at_iso`, `empty_at_iso` | First expected crossing of each limit inside the forecast, with date and UTC offset, or null |
| `full_at`, `empty_at` | Compatibility fields in local HH:MM or N/A |
| `generated_at`, `forecast_end`, `forecast_end_soc` | Creation time, last covered timestamp and its projected percentage |
| `remaining_time` | Hours to the next limit or null when no estimate is available |
| `mode_key`, `mode` | Stable code (linear, advanced, idle, full, empty) and the legacy label |
| `status`, `reason` | ok, partial or linear_fallback, with an optional reason code. See the translated diagnostic sensor on the device. |
| `interval_minutes`, `update_interval_seconds` | Nominal forecast spacing and separate recalculation interval |
| `min_soc_limit`, `max_soc_limit` | Configured reserve and charge limit in percent |

## Development

From the repository root in an isolated Python 3.14 environment, run these checks.

```bash
python -m pip install -r requirements-test.txt
python -m pytest -q
ruff check custom_components tests
node --check custom_components/battery_soc_forecast/www/card.js
```

Tests use synthetic data and a temporary Home Assistant configuration. They cover setup, migration, reconfiguration, unavailable sources, the chart horizon, unit conversion, daylight saving time, storage and changing household demand. The old pyscript implementation remains in `archive/` for reference.
