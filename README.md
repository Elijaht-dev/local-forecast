# Local Forecast for Home Assistant

Forecast recorded numeric entities on your own hardware. **Forecast Lab** lets you inspect recorded data, add explanatory inputs, compare models with seasonal baselines, and publish forecasts for dashboards and automations.

## Adaptive beta 0.2.0-beta.1

**Breaking changes.** Back up Home Assistant and the engine together before updating. Paused beta projects with no additional inputs can open in expert mode with the existing target, model and a curve objective. The original settings remain on disk until you save or enable the project. Other legacy projects stay preserved and need to be recreated. Remove the old standalone Lovelace resource and review automations, dashboard entities and Energy sources. Restore the matching versions and backup to roll back.

Install both components at version 0.2.0-beta.1. The dashboard card is included.

1. On Home Assistant OS, [add the engine app repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FElijaht-dev%2Flocal-forecast-engine). Install **Local Forecast Engine** and start it. The app uses a private network and generates its pairing token. For Home Assistant Container, see [Compose instructions](https://github.com/Elijaht-dev/local-forecast-engine#standalone-docker).
2. On HA 2026.11 or newer install **Local Forecast** through its [custom integration repository](https://github.com/Elijaht-dev/local-forecast) with pre-releases enabled. For manual installation extract the contents of [`local_forecast.zip`](https://github.com/Elijaht-dev/local-forecast/releases/download/v0.2.0-beta.1/local_forecast.zip) into `config/custom_components/local_forecast/`. Restart Home Assistant.
3. Accept the discovery in **Settings → Devices & services**. If the integration was installed first, start the app. If discovery is missing, restart the app and check its log. For Docker, enter the URL and pairing token manually.
4. In **Forecast Lab → Quick analysis**, choose a numeric target with recorded data. Choose one objective and review any sources before granting access. Run **Adaptive** with just the target to start offline. Give the project a name, save it and click **Publish forecast**. Quick runs do not publish or create sensors.
5. The Lab is for administrators. Users need read access to both the target and the project sensor to request forecast details.

## Dashboard card

Select **Local Forecast** in the dashboard editor and choose a forecast sensor. The card and chart ship with the integration. If a manually managed frontend needs a resource, use `/local_forecast_static/local-forecast-card.js` as a JavaScript module only once. Remove any older standalone module and reload the browser before troubleshooting.

```yaml
type: custom:local-forecast-card
entity: sensor.solar_production_next_interval
horizon_hours: 48
show_uncertainty: true
```

## Choosing a forecast

Each project publishes one curve. The primary objective can be a curve, total, minimum or maximum, time of peak, threshold crossing, or time in the selected condition. The evaluation window covers the forecast or the following local day. A threshold uses inclusive comparisons. Set the minimum continuous time to a multiple of the forecast step. A gap prevents confirmation of a complete total or duration. The first interval of a peak plateau wins.

Expert mode allows a fixed model or weighted objectives. The score is the weighted mean of errors divided by the user tolerances in sensor units, integrated units for totals, or minutes for time objectives. An incomplete required metric blocks promotion. Review previous settings and save to revert a change. Check permissions before restoring sources.

Built-in forecasts work without downloading weights. **Adaptive** starts from a seasonal median. Background trials compare challengers using the same inputs available at each decision. Observations take time to arrive. Review historical simulations separately from published results. Optional models require approval to download and validate. Installed models can then be tested across projects on that engine.

## Data and models

The default forecast is hourly for 48 hours, refreshed every hour, from up to 28 days of history. Preview the target's history to enable 15-minute forecasts when Recorder has at least 32 usable 15-minute observations in the selected window. Eligible sensors can use hourly recorder statistics for older periods. Historical gaps stay missing. A cumulative meter forecasts the energy, water, or other increment per interval.

Use a recorded numeric entity or binary state as an input. For inputs with future values, choose HA hourly weather, an existing Forecast.Solar configuration, or a numeric timestamp/value array in an entity attribute. Choose a historical counterpart for Forecast.Solar or attribute arrays. For weather, the matching recorded attribute is used when available. Use the preview to see which inputs have usable coverage.

For energy or volume amounts already reported per interval, use **Amount per interval**. Each recorded update is treated as an amount in the interval containing its timestamp. A missing update remains unknown. Select **Cumulative counter** for an index and **Measurement** for a rate such as power. A one-hour adaptive request on an hourly grid includes two points to leave one full future interval for evaluation.

## Solar

Choose a recorded PV power sensor or cumulative production meter and enable **Solar forecast for the Energy dashboard**. In **Settings → Dashboards → Energy**, select the Local Forecast project as the forecast for your measured solar production source. Each published solar project has its own config entry. The forecast provides hourly Wh, remaining energy today, energy tomorrow, and the upcoming peak. A daily sensor is unavailable when coverage for the requested day is incomplete.

## Actions

```yaml
action: local_forecast.get_forecast
data:
  entity_id: sensor.solar_production_next_interval
response_variable: forecast
```

The response includes `forecast_nominal`, `forecast_reason` and a nullable `forecast`. Check availability before using `forecast.summary.can_start`, `next_start` or `windows` (UTC seconds). The sensor exposes `publication_id`, `issued_at` and `forecast_until`. When the primary model fails, a fallback or compatible unexpired cached forecast may be used. Strict projects expose no forecast during degradation, including through Energy. The status sensor stays readable. Secondary sensors can be enabled in the entity registry. `local_forecast.refresh` accepts the same sensor and queues a new run for a published project. Forecast arrays are read through the action and card API.

## Build and test

```sh
npm ci
npm run build
python scripts/package.py
docker run --rm --entrypoint python -e PYTHONPATH=/repo -v "$PWD:/repo:ro" \
  ghcr.io/home-assistant/home-assistant:2026.11.0 -m unittest discover -v -s /repo/tests
```

`tests/smoke_ha.mjs` checks a disposable HA instance configured with `tests/fixtures/configuration.yaml`. Expose HA on loopback port 18123 and run the engine on the same Docker network. Set `LF_TOKEN` and, if needed, `LF_TEST_ENGINE_URL`. Set `LF_OFFLINE=1` for built-in models or install Timestral-5M on the test engine first. Set `LF_TEST_CARD=1` to create the disposable card dashboard. With Node 24, run `node tests/smoke_ha.mjs`. The test imports synthetic recorder data, checks interval eligibility, runs and refreshes the real model, verifies its sensors and actions, selects two solar projects through the Energy API, and compares forecasts against held-out history.

The integration is MIT licensed. The engine links to each model's upstream license.
