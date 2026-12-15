"""Availability and access checks on all Home Assistant surfaces."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.exceptions import ConfigEntryError, Unauthorized

from custom_components.local_forecast.binary_sensor import WindowSensor
from custom_components.local_forecast.client import Engine, EngineError
from custom_components.local_forecast.commands import require_read
from custom_components.local_forecast.const import DOMAIN
from custom_components.local_forecast.energy import async_get_solar_forecast
from custom_components.local_forecast.runtime import Project, project_settings
from custom_components.local_forecast.sensor import ForecastSensor


class Fixture(Project):
    @property
    def current(self):
        return self.result

    @property
    def target(self):
        return "sensor.home"


class Tests(IsolatedAsyncioTestCase):
    def test_paused_beta_project_keeps_its_target_and_model(self):
        old = dict(name="Weather", target="sensor.outdoor", model="timestral-123m",
                   enabled=False, inputs=[], horizon_hours=48)
        settings = project_settings(old)
        self.assertTrue(settings["expert"])
        self.assertEqual(settings["weights"], {"curve": 1})
        self.assertNotIn("weights", old)
        for key in old:
            self.assertEqual(settings[key], old[key])
        for updates in ({"enabled": True}, {"inputs": [{"kind": "history"}]}):
            with self.assertRaises(ConfigEntryError):
                project_settings({**old, **updates})

    def setUp(self):
        self.clock = patch("custom_components.local_forecast.runtime.time", return_value=600)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)
        p = self.p = Fixture.__new__(Fixture)
        p.entry = SimpleNamespace(entry_id="test")
        p.settings = dict(name="QA", enabled=True, refresh_minutes=60, strict=True)
        p.result = dict(
            id="id1",
            cutoff=0,
            issued_at=12,
            nominal=True,
            model="ridge",
            solar=None,
            step_minutes=15,
            points=[dict(start=900 * i, value=2) for i in range(4)],
            unit="kW",
            timezone="UTC",
            rule=dict(threshold=2, minutes=30),
            adaptation={"candidate": "private"},
        )
        p.task = p.error = p._summary_cache = None
        p.warnings = ["private"]
        self.hass = SimpleNamespace(data={DOMAIN: SimpleNamespace(projects={"test": p})})

    async def test_strict_outage_and_return(self):
        p = self.p
        window = WindowSensor(p)
        status = ForecastSensor(p, "status", "Status")
        value = ForecastSensor(p, "maximum", "Maximum")
        assert window.is_on and value.available
        assert value.extra_state_attributes["publication_id"] == "id1"
        p.error = "administrative detail"
        assert not value.available and not window.available and status.available
        assert p.public_result()["forecast"] is None
        assert "administrative" not in str(status.extra_state_attributes)
        p.result["solar"] = {"wh_hours": {}}
        assert await async_get_solar_forecast(self.hass, "test") is None
        p.result["solar"] = None
        p.settings["strict"] = False
        public = p.public_result()
        assert public["forecast"]["issued_at"] == 12 and not public["forecast_nominal"]
        assert "private" not in str(public) and not public["error"]
        p.error = None
        assert p.nominal and p.public_result()["forecast"]["id"] == "id1"
        self.now.return_value = 3600
        assert p.status == "expired" and not window.available and not value.available

    async def test_strict_refuses_degraded_model(self):
        self.p.result.update(nominal=False, reason="missing_input")
        assert self.p.reason == "missing_input" and not self.p.usable
        self.p.settings["strict"] = False
        assert self.p.usable and not self.p.nominal

    async def test_target_permission_required(self):
        user = Mock()
        user.permissions.check_entity.side_effect = [True, False]
        with self.assertRaises(Unauthorized):
            require_read(user, self.p, "sensor.forecast")

    async def test_capability_gate(self):
        engine = Engine(None, "http://local", "token")
        engine.request = AsyncMock(return_value={"api": 1, "id": "old"})
        with self.assertRaises(EngineError):
            await engine.health()

    async def test_restore_during_engine_outage(self):
        p = self.p
        p.key = "same"
        p.listeners = set()
        p.entry.data = {"engine_entry_id": "one"}
        p.next_run = 0
        p.result["config_key"] = p.key
        cached = p.result
        p.result = None
        p.cache = SimpleNamespace(async_load=AsyncMock(return_value=cached))
        engine = SimpleNamespace(request=AsyncMock(side_effect=EngineError("Offline")))
        p.state = SimpleNamespace(engines={"one": engine})
        await p.restore()
        self.assertEqual(p.status, "stale")
        self.assertIsNone(p.public_result()["forecast"])
        p.settings["strict"] = False
        self.assertEqual(p.public_result()["forecast"]["issued_at"], 12)
        engine.request = AsyncMock(return_value={**cached, "id": "new", "issued_at": 590})
        await p.restore()
        self.assertTrue(p.nominal)
        self.assertEqual(p.public_result()["forecast"]["id"], "new")

    async def test_cache_with_other_settings_is_never_used(self):
        p = self.p
        p.key = "updated"
        p.listeners = set()
        p.entry.data = {"engine_entry_id": "one"}
        p.cache = SimpleNamespace(
            async_load=AsyncMock(return_value={**p.result, "config_key": "old"})
        )
        p.result = None
        p.state = SimpleNamespace(engines={})
        await p.restore()
        self.assertFalse(p.usable)
        self.assertIsNone(p.public_result()["forecast"])
