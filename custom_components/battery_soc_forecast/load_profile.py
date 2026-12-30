"""Estimate household demand from elapsed time and completed local hours."""

import asyncio
import logging
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from statistics import median

from homeassistant.components.recorder import get_instance, statistics
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from sqlalchemy.exc import SQLAlchemyError

from .const import (
    DEFAULT_INTERVAL_S,
    DOMAIN,
    INTERVAL,
    LOAD,
    LOAD_METHOD,
    SLOT_MINUTES,
    STEP,
)

_LOGGER = logging.getLogger(__name__)
_HOUR = 3600
_HISTORY = 14 * 24 * _HOUR


def _hour(t: float) -> int:
    return int(t // _HOUR) * _HOUR


def _valid(value: object) -> bool:
    # Also bound bad statistics before multiplying watts by a duration.
    return type(value) in (float, int) and 0 <= value <= 1e9


def _store(hass: HomeAssistant, entry: ConfigEntry) -> Store[dict]:
    return Store(
        hass, 1, f"{DOMAIN}.{entry.entry_id}.load", private=True, atomic_writes=True
    )


def _read_hours(hass: HomeAssistant, entity: str, end: int) -> dict[int, float]:
    """One bounded query on the Recorder executor. Always request watts."""
    ids = {entity}
    meta = statistics.get_metadata(hass, statistic_ids=ids).get(entity)
    if (
        not meta
        or meta[1]["unit_of_measurement"]
        not in (UnitOfPower.WATT, UnitOfPower.KILO_WATT)
        or meta[1]["mean_type"] != StatisticMeanType.ARITHMETIC
    ):
        return {}
    rows = statistics.statistics_during_period(
        hass,
        datetime.fromtimestamp(end - _HISTORY, UTC),
        datetime.fromtimestamp(end, UTC),
        ids,
        "hour",
        {"power": UnitOfPower.WATT},
        {"mean"},
    )
    result = {}
    for row in rows.get(entity, ()):
        stamp, mean = row.get("start"), row.get("mean")
        if (
            type(stamp) in (float, int)
            and end - _HISTORY <= stamp < end
            and stamp % _HOUR == 0
            and row.get("end") == stamp + _HOUR
            and _valid(mean)
        ):
            result[int(stamp)] = mean
    return result


class LoadProfile:
    """One private rolling load history per battery and household meter."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        meter = entry.data.get(LOAD)
        self._meter = meter if isinstance(meter, str) else ""
        self._learn = bool(
            self._meter and entry.data.get(LOAD_METHOD, "profile") == "profile"
        )
        interval = entry.data.get(INTERVAL, DEFAULT_INTERVAL_S)
        if not _valid(interval) or interval < 30:
            interval = DEFAULT_INTERVAL_S
        self._max_gap = min(_HOUR, 2 * interval) + 30
        self._store: Store[dict] | None = None
        self._history: dict[int, float] = {}
        self._seed: dict[int, float] = {}
        self._recent: deque[tuple[float, float, float]] = deque(maxlen=2048)
        self._last: tuple[float, float | None] | None = None

    @staticmethod
    async def async_remove(hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Remove only this entry's load history."""
        await _store(hass, entry).async_remove()

    async def async_load(self) -> None:
        """Keep entity names, raw measurements and Recorder data out of storage."""
        if not self._learn:
            return
        registry = er.async_get(self._hass).async_get(self._meter)
        key = registry.id if registry else self._meter
        self._key = sha256(f"{self._entry.entry_id}:{key}".encode()).hexdigest()
        end = _hour(dt_util.now().timestamp())
        store = _store(self._hass, self._entry)
        try:
            data = await store.async_load()
            if isinstance(data, dict) and data.get("source") == self._key:
                self._history = {
                    stamp: mean
                    for stamp, mean in data.get("hours", [])
                    if type(stamp) is int
                    and end - _HISTORY <= stamp < end
                    and not stamp % _HOUR
                    and _valid(mean)
                }
            elif data:
                await store.async_remove()
            self._store = store
        except (
            HomeAssistantError,
            OSError,
            LookupError,
            RuntimeError,
            TypeError,
            ValueError,
        ):
            _LOGGER.warning("Could not restore the load profile, learning in memory")
        if len(self._history) >= _HISTORY // _HOUR:
            return
        await self._async_seed(dt_util.now())
        if not self._seed:
            # One retry after startup. A missing Recorder must never block forecasts.
            self._entry.async_on_unload(
                async_call_later(self._hass, 90, self._async_seed)
            )

    async def _async_seed(self, now: datetime) -> None:
        if "recorder" not in self._hass.config.components:
            return
        try:
            async with asyncio.timeout(4):
                self._seed = await get_instance(self._hass).async_add_executor_job(
                    _read_hours, self._hass, self._meter, _hour(now.timestamp())
                )
        except (
            HomeAssistantError,
            SQLAlchemyError,
            LookupError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as err:
            _LOGGER.debug("Load statistics unavailable (%s)", type(err).__name__)

    def _mean(self, start: float, end: float, *, smooth: bool) -> float | None:
        """Weight by measured time, not update frequency. Ignore missing spans."""
        samples = [
            (watts, min(b, end) - max(a, start))
            for a, b, watts in self._recent
            if b > start and a < end
        ]
        duration = sum(seconds for _, seconds in samples)
        if duration < (900 if smooth else 2700):
            return None
        if not smooth:
            return sum(watts * seconds for watts, seconds in samples) / duration

        # Trim five percent of elapsed time from each tail. A three-minute
        # kettle spike in an otherwise steady hour cannot set the night load.
        trim = duration * 0.05
        elapsed = energy = 0.0
        for watts, seconds in sorted(samples):
            kept = min(elapsed + seconds, duration - trim) - max(elapsed, trim)
            energy += watts * max(0, kept)
            elapsed += seconds
        return energy / (duration - 2 * trim)

    def _append_sample(self, start: float, end: float, watts: float) -> None:
        """Keep an hour of high-frequency readings in the bounded deque."""
        if self._recent:
            a, b, last = self._recent[-1]
            # Merge only adjacent intervals. Short, time-weighted bins preserve
            # energy without interpolating across missing spans or UTC hours.
            if b == start and end - a <= 4 and _hour(a) == _hour(end):
                mean = last + (watts - last) * (end - start) / (end - a)
                self._recent[-1] = (a, end, mean)
                return
        self._recent.append((start, end, watts))

    def observe(self, now: datetime, watts: float | None) -> None:
        """Only extend the previous reading up to the next regular observation."""
        t = now.timestamp()
        prev = self._last
        self._last = t, watts if _valid(watts) else None
        if not prev:
            return
        before, value = prev
        if t < before or t - before > self._max_gap:
            self._recent.clear()
        elif t > before and value is not None:
            self._append_sample(before, t, value)
        end = _hour(t)
        if self._learn and end > _hour(before):
            self._history = {
                k: v for k, v in self._history.items() if end - _HISTORY <= k < end
            }
            self._seed = {
                k: v for k, v in self._seed.items() if end - _HISTORY <= k < end
            }
            mean = self._mean(end - _HOUR, end, smooth=False)
            if mean is not None:
                self._history[end - _HOUR] = round(mean, 1)
                if self._store:
                    # Entry-owned writes finish before reload or removal.
                    data = {"source": self._key, "hours": list(self._history.items())}
                    self._entry.async_create_task(
                        self._hass,
                        self._store.async_save(data),
                        "Save hourly household consumption",
                    )
        while self._recent and self._recent[0][1] <= t - _HOUR:
            self._recent.popleft()

    def _typical(self, end: int) -> dict[int, float]:
        """One vote per local date, including during a repeated autumn hour."""
        by_hour = defaultdict(lambda: defaultdict(list))
        zone = dt_util.DEFAULT_TIME_ZONE
        for stamp, mean in (self._seed | self._history).items():
            if end - _HISTORY <= stamp < end:
                local = datetime.fromtimestamp(stamp, zone)
                by_hour[local.hour][local.date()].append(mean)
        return {
            hour: median(median(values) for values in dates.values())
            for hour, dates in by_hour.items()
            if len(dates) >= 3
        }

    def estimate(
        self, now: datetime, hours: float, method: str
    ) -> tuple[dict[datetime, float], str]:
        """Return the load for each UTC quarter and the first quarter's method."""
        now = now.astimezone(UTC)
        t = now.timestamp()
        if (
            not self._last
            or self._last[1] is None
            or not 0 <= t - self._last[0] <= self._max_gap
        ):
            return {}, "instant"
        value, used = self._last[1], "instant"
        if method in ("profile", "smoothed"):
            average = self._mean(t - _HOUR, t, smooth=True)
            if average is not None:
                value, used = average, "smoothed"
        typical = self._typical(_hour(t)) if method == "profile" else {}
        slot = now.replace(
            minute=now.minute // SLOT_MINUTES * SLOT_MINUTES, second=0, microsecond=0
        )
        end = now + timedelta(hours=hours)
        result = {}
        while slot < end:
            estimate = value
            if typical:
                # Match the local start of the UTC measurement bin, including
                # zones whose hourly statistics start at :30 or :45 local time.
                local_hour = (
                    slot.replace(minute=0).astimezone(dt_util.DEFAULT_TIME_ZONE).hour
                )
                if local_hour in typical:
                    estimate = typical[local_hour]
                    if not result:
                        used = "profile"
            result[slot] = estimate
            slot += STEP
        return result, used
