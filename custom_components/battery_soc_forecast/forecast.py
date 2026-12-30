"""Bounded battery simulation. All intervals are half-open and start in UTC."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from math import isfinite

from .const import MAX_HOURS, STEP

MAX_SLOTS = MAX_HOURS * 4
# A full week plus one day's historical context, even across a DST change.
MAX_INPUT_POINTS = MAX_SLOTS + 100
EPSILON = 1e-9


class InvalidInput(ValueError):
    """A missing or invalid input identified by a localizable reason code."""


def number(value: object, reason: str) -> float:
    """Parse nonnegative, finite measurements without treating absence as zero."""
    if isinstance(value, bool) or not isinstance(value, (str, float, int)):
        raise InvalidInput(reason)
    try:
        parsed = float(value)
    except (ValueError, OverflowError) as err:
        raise InvalidInput(reason) from err
    if not isfinite(parsed) or parsed < 0:
        raise InvalidInput(reason)
    return parsed


def timestamp(raw: object, local_zone: tzinfo, reason: str) -> datetime:
    """Require a time. Accept unambiguous naive local timestamps from older versions."""
    if not isinstance(raw, str) or len(raw) < 16:
        raise InvalidInput(reason)
    try:
        value = datetime.fromisoformat(raw)
        if value.tzinfo is None:
            value = value.replace(tzinfo=local_zone)
            if value.utcoffset() != value.replace(fold=1).utcoffset():
                # Neither a nonexistent spring slot nor a repeated autumn hour is safe.
                raise InvalidInput(reason)
        return value.astimezone(UTC)
    except (ValueError, OverflowError) as err:
        raise InvalidInput(reason) from err


def curve(rows: object, zone: tzinfo, reason: str) -> dict[datetime, float]:
    """Parse [interval start, W] pairs. Reject ambiguous timestamps and malformed rows."""
    if not isinstance(rows, (list, tuple)) or not 1 <= len(rows) <= MAX_INPUT_POINTS:
        raise InvalidInput(reason)
    result: dict[datetime, float] = {}
    for item in rows:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise InvalidInput(reason)
        start = timestamp(item[0], zone, reason)
        if start in result or start.minute % 15 or start.second or start.microsecond:
            raise InvalidInput(reason)
        result[start] = number(item[1], reason)
    return result


def validate_pv(attrs: Mapping[str, object], zone: tzinfo) -> dict[datetime, float]:
    """Validate the curve's own unit, independently of HA display conversions."""
    if attrs.get("interval_minutes", 15) != 15:
        raise InvalidInput("invalid_pv")
    if "forecast_format" in attrs:
        fmt = attrs["forecast_format"]
        if not isinstance(fmt, (tuple, list)) or tuple(fmt) != (
            "datetime",
            "pv_power_w",
        ):
            raise InvalidInput("invalid_pv")
    elif attrs.get("unit_of_measurement", "W") != "W":
        # Old integrations publish pairs without metadata. Only assume watts
        # for those when the sensor does not explicitly say otherwise.
        raise InvalidInput("invalid_pv")
    return curve(attrs.get("forecast"), zone, "invalid_pv")


@dataclass(frozen=True, slots=True)
class Model:
    """Usable energy limits and the optional AC-side simulation parameters."""

    capacity_kwh: float
    minimum: float
    maximum: float
    hours: float
    charge_efficiency: float = 100
    discharge_efficiency: float = 100
    max_charge_w: float = 0
    max_discharge_w: float = 0

    def __post_init__(self) -> None:
        if not (
            0.1 <= self.capacity_kwh <= 1000
            and 0 <= self.minimum < self.maximum <= 100
            and 1 <= self.hours <= MAX_HOURS
            and 1 <= self.charge_efficiency <= 100
            and 1 <= self.discharge_efficiency <= 100
            and 0 <= self.max_charge_w <= 1_000_000
            and 0 <= self.max_discharge_w <= 1_000_000
        ):
            raise InvalidInput("invalid_settings")

    def ac_to_battery_w(self, power: float) -> float:
        """Clip AC power before applying charge/discharge losses."""
        if power >= 0:
            return min(power, self.max_charge_w or power) * (
                self.charge_efficiency / 100
            )
        return -min(-power, self.max_discharge_w or -power) / (
            self.discharge_efficiency / 100
        )


@dataclass(frozen=True, slots=True)
class Series:
    """PV power and household demand by UTC interval, in watts."""

    pv: Mapping[datetime, float]
    household_w: float
    valid_until: datetime | None = None
    degraded: str | None = None
    load_by_slot: Mapping[datetime, float] | None = None
    load_method: str = "instant"

    def power_at(self, slot: datetime) -> float:
        if slot not in self.pv or (self.valid_until and slot >= self.valid_until):
            raise InvalidInput("pv_gap")
        demand = (
            self.load_by_slot.get(slot, self.household_w)
            if self.load_by_slot
            else self.household_w
        )
        power = self.pv[slot] - demand
        if not isfinite(power):
            raise InvalidInput("invalid_pv")
        return power


@dataclass(frozen=True, slots=True)
class Forecast:
    """One immutable forecast shared by all entities for an entry."""

    generated_at: datetime
    points: Sequence[tuple[datetime, float]]
    mode: str
    full_at: datetime | None
    empty_at: datetime | None
    remaining_h: float | None
    status: str
    reason: str | None


def _slot(at: datetime) -> datetime:
    return at.replace(minute=at.minute // 15 * 15, second=0, microsecond=0)


def simulate(
    now: datetime,
    model: Model,
    soc: float,
    measured_w: float | None,
    series: Series | None = None,
    fallback: str | None = None,
) -> Forecast:
    """Project from a real SoC. Stop before gaps, never invent a future PV slot."""
    if now.tzinfo is None or not 0 <= soc <= 100:
        raise InvalidInput("invalid_measurement")
    now = now.astimezone(UTC)
    end = now + timedelta(hours=model.hours)
    if series:
        try:
            series.power_at(_slot(now))
        except InvalidInput as err:
            # There is no PV basis at the current time. Use measured battery power.
            series, fallback = None, str(err)
    mode = "advanced" if series else "linear"
    status = "linear_fallback" if fallback else "ok"
    reason = fallback
    if series and series.degraded:
        status, reason = "partial", series.degraded
    points = [(now, round(soc, 1))]
    empty = full = None
    eta = None
    if series is None:
        # Never pass off unavailable battery meters as a zero-watt fallback.
        if measured_w is None or not isfinite(measured_w):
            raise InvalidInput("invalid_power")
        # Measured charge/discharge is already battery-side power.
        if measured_w > 0 and soc < model.maximum:
            eta = (model.maximum - soc) * model.capacity_kwh * 10 / measured_w
        elif measured_w < 0 and soc > model.minimum:
            eta = (soc - model.minimum) * model.capacity_kwh * 10 / -measured_w
        elif soc <= model.minimum:
            mode, empty, eta = "empty", now, 0.0
        elif soc >= model.maximum:
            mode, full, eta = "full", now, 0.0
        else:
            mode = "idle"
        if eta is not None and not isfinite(eta):
            eta = None

    at = now
    for _ in range(MAX_SLOTS + 1):
        if at >= end:
            break
        slot = _slot(at)
        until = min(slot + STEP, end)
        power = measured_w
        if series:
            try:
                power = model.ac_to_battery_w(series.power_at(slot))
            except InvalidInput as err:
                status, reason = "partial", str(err)
                break
        if power is None or not isfinite(power):
            raise InvalidInput("invalid_measurement")
        # A reading outside the limits is genuine. Only permit movement back
        # toward the range. On recovery the original limits take effect again.
        pct_h = power / (model.capacity_kwh * 10)
        before = soc
        delta = pct_h * ((until - at).total_seconds() / 3600)
        if pct_h > 0:
            soc = min(max(model.maximum, before), before + delta)
        elif pct_h < 0:
            soc = max(min(model.minimum, before), before + delta)

        hit = None
        if pct_h > 0 and before < model.maximum and soc >= model.maximum - EPSILON:
            soc = model.maximum
            hit = min(until, at + timedelta(hours=min((soc - before) / pct_h, 0.25)))
            full = full or hit
        elif pct_h < 0 and before > model.minimum and soc <= model.minimum + EPSILON:
            soc = model.minimum
            hit = min(until, at + timedelta(hours=min((soc - before) / pct_h, 0.25)))
            empty = empty or hit
        elif series and at == now:
            if before <= model.minimum and power <= 0:
                empty = now
            elif before >= model.maximum and power >= 0:
                full = now
        if series and hit and at < hit < until:
            # The charge level stays on the boundary for the rest of the slot.
            points.append((hit, round(soc, 1)))
        if series is None and hit:
            # An active linear forecast ends at the physical boundary.
            until = hit
        if until > at:
            points.append((until, round(soc, 1)))
        if hit and series is None:
            break
        at = until

    if series:
        first_limit = min((t for t in (empty, full) if t is not None), default=None)
        if first_limit:
            eta = (first_limit - now).total_seconds() / 3600
    return Forecast(now, tuple(points), mode, full, empty, eta, status, reason)
