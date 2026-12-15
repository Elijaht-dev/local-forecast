"""Manage published forecasts, schedules, and availability for HA."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta
from time import time

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .client import Engine, EngineError
from .const import DEFAULT_PROJECT
from .dataset import build_dataset, config_key, key_of, source_for
from .objectives import summarize
from .project import PROJECT, resolve
from .solar import current_solar

LOGGER = logging.getLogger(__name__)
TERMINAL = {"succeeded", "failed", "cancelled"}


@dataclass
class DomainData:
    engines: dict[str, Engine] = field(default_factory=dict)
    projects: dict[str, Project] = field(default_factory=dict)


def project_settings(raw: dict) -> dict:
    """Open compatible, paused beta projects in memory until the next explicit save."""
    if "weights" in raw:
        return raw
    if raw.get("enabled") is False and raw.get("inputs") == [] and raw.get("target"):
        try:
            return PROJECT({**DEFAULT_PROJECT, **raw, "expert": True})
        except vol.Invalid:
            pass
    raise ConfigEntryError(
        "Legacy beta project preserved. Recreate it in Forecast Lab after backing up Home Assistant."
    )


class Project:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, state: DomainData) -> None:
        self.hass = hass
        self.entry = entry
        self.state = state
        self.settings = project_settings(entry.data["project"])
        self.key = config_key(self.settings)
        self.cache = Store(hass, 1, f"local_forecast.{entry.entry_id}")
        self._summary_cache = None
        self.published_mae = None
        self.track_accuracy = False
        self.result: dict | None = None
        self.error: str | None = None
        self.warnings: list[str] = []
        self.job: dict | None = None
        self.task: asyncio.Task | None = None
        self.restore_task: asyncio.Task | None = None
        self.next_run = time() + 15
        self.listeners: set[Callable] = set()
        self.unsubscribe: Callable | None = None
        self._solar_cache: tuple[tuple[int, str], dict] | None = None

    @property
    def id(self) -> str:
        return self.entry.entry_id

    @property
    def target(self) -> str:
        return resolve(self.hass, self.settings["target"])

    @property
    def engine(self) -> Engine:
        if engine := self.state.engines.get(self.entry.data["engine_entry_id"]):
            return engine
        raise EngineError("The paired engine connection is disabled or missing")

    @property
    def enabled(self) -> bool:
        return self.settings["enabled"]

    @property
    def current(self) -> dict | None:
        result = self.result
        if not result or result.get("config_key") != self.key:
            return None
        try:
            source = source_for(
                self.hass, self.target, self.settings["mode"], self.settings["solar"]
            )
        except ValueError:
            return None
        identity = key_of(
            self.settings["target"],
            source.unit,
            source.mode,
            self.settings["solar"],
            self.settings["step_minutes"],
        )
        return result if result["series_key"] == identity else None

    @property
    def valid(self) -> bool:
        result = self.current
        return bool(
            self.enabled
            and result
            and result["points"]
            and time() < result["points"][-1]["start"] + result["step_minutes"] * 60
        )

    @property
    def nominal(self):
        return bool(
            self.valid
            and not self.error
            and self.current.get("nominal", False)
            and time() - self.current["issued_at"] <= 120 * self.settings["refresh_minutes"]
        )

    @property
    def usable(self):
        return self.valid and (not self.settings.get("strict") or self.nominal)

    @property
    def reason(self):
        if not self.valid:
            return self.status
        if self.error or self.status == "stale":
            return "stale"
        return self.current.get("reason")

    def summary(self):
        if not self.usable:
            return {}
        result = self.current
        now = int(time())
        key = (result["id"], now)
        if not self._summary_cache or self._summary_cache[0] != key:
            actual = result.get("actual", [])
            value = summarize(
                result["points"],
                result["step_minutes"] * 60,
                result.get("rule", {}),
                now,
                actual[-1]["value"] if actual else None,
                result["unit"],
                result["timezone"],
                result["cutoff"],
            )
            self._summary_cache = key, value
        return self._summary_cache[1]

    @property
    def status(self) -> str:
        if not self.enabled:
            return "paused"
        if self.valid:
            if (
                self.error
                or time() - self.current["issued_at"] > 120 * self.settings["refresh_minutes"]
            ):
                return "stale"
            return "ready" if self.current.get("nominal", False) else "fallback"
        if self.current:
            return "expired"
        if self.task and not self.task.done():
            return "running"
        return "error" if self.error else "waiting"

    @callback
    def notify(self) -> None:
        for listener in tuple(self.listeners):
            listener()

    @callback
    def listen(self, listener: Callable) -> Callable:
        self.listeners.add(listener)
        return lambda: self.listeners.discard(listener)

    @callback
    def start(self) -> None:
        self.restore_task = self.entry.async_create_background_task(
            self.hass,
            self.restore(),
            f"local_forecast_restore_{self.id}",
        )
        self.unsubscribe = async_track_time_interval(self.hass, self.tick, timedelta(seconds=15))

    @callback
    def tick(self, _now) -> None:
        if self.enabled and time() >= self.next_run:
            self.refresh()
        self.notify()

    async def delivered(self):
        result = self.result
        if result and result.get("confirm_delivery") and not result.get("delivered_at"):
            self.notify()
            with suppress(EngineError):
                ack = await self.engine.request(
                    "POST", f"/projects/{self.id}/delivered/{result['id']}"
                )
                result.update(ack)

    async def restore(self) -> None:
        with suppress(Exception):
            cached = await self.cache.async_load()
            if cached and cached.get("config_key") == self.key and not self.result:
                self.result = cached
                self.error = "Checking engine availability"
                self.notify()
        try:
            result = await self.engine.request("GET", f"/projects/{self.id}/forecast")
            if (
                result
                and result.get("config_key") == self.key
                and (not self.result or result["issued_at"] >= self.result["issued_at"])
            ):
                self.error = None
                self.result = result
                if self.usable:
                    await self.delivered()
                    self.next_run = max(
                        self.next_run, result["issued_at"] + self.settings["refresh_minutes"] * 60
                    )
        except EngineError as error:
            self.error = str(error)
        self.notify()

    @callback
    def refresh(self) -> None:
        if not self.enabled or (self.task and not self.task.done()):
            return
        self.next_run = time() + self.settings["refresh_minutes"] * 60
        self.task = self.entry.async_create_background_task(
            self.hass,
            self.run(),
            f"local_forecast_refresh_{self.id}",
        )
        self.notify()

    async def run(self) -> None:
        engine = None
        job_id = None
        try:
            engine = self.engine
            dataset, preview = await build_dataset(self.hass, self.id, self.settings)
            self.warnings = preview["warnings"]
            self.job = await engine.request(
                "POST",
                "/forecasts",
                {"dataset": dataset, "model": self.settings["model"], "publish": True},
            )
            job_id = self.job["id"]
            async with asyncio.timeout(2400):
                while self.job["state"] not in TERMINAL:
                    await asyncio.sleep(2)
                    self.job = await engine.request("GET", f"/jobs/{job_id}")
            if self.job["state"] != "succeeded":
                raise EngineError(self.job.get("error") or "The forecast job was cancelled")
            if self.job["result"]["config_key"] != self.key:
                raise EngineError("Obsolete configuration")
            self.result = {**self.job["result"], "id": job_id, "available_at": int(time())}
            self.error = None
            self.cache.async_delay_save(lambda: self.result, 2)
            await self.delivered()
            if self.track_accuracy:
                with suppress(EngineError):
                    self.published_mae = (
                        await self.engine.request("GET", f"/projects/{self.id}/accuracy")
                    ).get("mae")
        except asyncio.CancelledError:
            raise
        except (EngineError, ValueError, TimeoutError) as error:
            self.error = str(error) or "The forecast timed out"
        except Exception:
            LOGGER.exception("Unable to refresh forecast project %s", self.id)
            self.error = "Could not prepare the forecast. Check the Home Assistant log."
        finally:
            if job_id and self.job["state"] not in TERMINAL:
                with suppress(EngineError):
                    await engine.request("DELETE", f"/jobs/{job_id}")
            self.task = None
            self.notify()

    async def stop(self) -> None:
        if self.unsubscribe:
            self.unsubscribe()
        tasks = [task for task in (self.task, self.restore_task) if task and not task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def public_result(self, *, admin=False) -> dict:
        result = {**self.current, "summary": self.summary()} if self.usable else None
        if result and not admin:
            for private_key in (
                "inputs",
                "used_keys",
                "adaptation",
                "config_key",
                "series_key",
                "peak_rss_mb",
                "sources",
            ):
                result.pop(private_key, None)
        if result and result["solar"]:
            result = {**result, "solar": self.solar_view(result)}
        return {
            "status": self.status,
            "forecast_nominal": self.nominal,
            "forecast_reason": self.reason,
            "error": self.error if admin else None,
            "warnings": self.warnings if admin else [],
            "forecast": result,
        }

    def solar_view(self, result: dict) -> dict:
        now = int(time())
        key = (now // 60, result["id"])
        if self._solar_cache is None or self._solar_cache[0] != key:
            self._solar_cache = (key, current_solar(result, now))
        return self._solar_cache[1]
