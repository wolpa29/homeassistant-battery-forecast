"""Shared configuration and integration identifiers."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "battery_soc_forecast"
NAME = "Battery Forecast"
PLATFORMS = (Platform.SENSOR,)

STEP = timedelta(minutes=15)
SLOT_MINUTES = 15
MAX_HOURS = 168
DEFAULT_CAPACITY_KWH = 22.0
DEFAULT_MIN_SOC = 10.0
DEFAULT_MAX_SOC = 100.0
DEFAULT_HORIZON_H = 24.0
DEFAULT_INTERVAL_S = 300

SOC = "battery_soc_entity"
DISCHARGE = "discharge_w_entity"
CHARGE = "charge_w_entity"
PV = "pv_forecast_entity"
LOAD = "load_entity"
LOAD_METHOD = "load_method"
CAPACITY = "battery_max_kwh"
MIN_SOC = "min_soc"
MAX_SOC = "max_soc"
HORIZON = "max_forecast_h"
INTERVAL = "update_interval"
ADVANCED = "use_advanced_mode"
CHARGE_EFF = "charge_efficiency"
DISCHARGE_EFF = "discharge_efficiency"
CHARGE_LIMIT = "max_charge_w"
DISCHARGE_LIMIT = "max_discharge_w"

BASIC_SOURCES = (SOC, CHARGE, DISCHARGE)
SOLAR_SOURCES = (LOAD, PV)
MODES = {
    "linear": "Linear (Current Power)",
    "advanced": "Advanced (PV + Load)",
    "idle": "Idle",
    "full": "Full",
    "empty": "Empty",
}
