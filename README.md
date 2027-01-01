# intervals-icu

[![Tests](https://github.com/vjgarciag96/intervals-icu/actions/workflows/tests.yml/badge.svg)](https://github.com/vjgarciag96/intervals-icu/actions/workflows/tests.yml)

<!-- mcp-name: io.github.vjgarciag96/intervals-icu -->

Read your training and plan workouts on Intervals.icu from any AI assistant.
Intervals.icu acts as a proxy: it already connects to COROS, Garmin, Suunto, Wahoo
and others, so this works with any of them without talking to those platforms
directly. One library, two front-ends:

- `intervals-icu-tools` — MCP server over stdio. This is how an AI assistant (Claude,
  ChatGPT, Cursor or any other MCP client) reaches your data: the tools, their
  descriptions and the server instructions carry the units, form ranges, workout
  syntax and the "agree the plan before writing" rule.
- `intervals` — CLI printing JSON, for you: quick checks and debugging.

```
COROS / Garmin / … ──activities, wellness──▶ Intervals.icu ──planned workouts──▶ COROS / Garmin / … ──▶ watch
                          ▲
                intervals_icu.client
                  ├── mcp_server.py  (intervals-icu-tools)
                  └── cli.py         (intervals)
```

## Tools

| Tool | What it does |
|---|---|
| `get_activities` | Completed activities between two days |
| `get_activity` | One activity with its laps/intervals |
| `get_fitness` | Daily fitness, fatigue, form, HRV, resting HR and sleep |
| `get_calendar` | Planned workouts and events |
| `create_workout` | Plan a workout; Intervals.icu pushes it to your device |
| `update_workout` | Move or change a planned workout |
| `delete_workout` | Delete a planned workout |
| `upload_activity` | Upload one recorded activity file (.fit, .tcx, .gpx, .gz, or a .zip of several) |
| `upload_activities` | Upload many activity files or whole folders, in batches of 25 per call |

## Setup

1. Get an API key: Intervals.icu → Settings → Developer Settings.
2. In Intervals.icu → Settings → Connections, open your device platform (COROS,
   Garmin, …) and enable uploading planned workouts, or created workouts stay in
   Intervals.icu.
3. Add the server to your AI client. With [uv](https://docs.astral.sh/uv/) installed,
   most clients take an entry like this in their MCP settings:

   ```json
   {
     "mcpServers": {
       "intervals-icu": {
         "command": "uvx",
         "args": ["intervals-icu-tools"],
         "env": { "INTERVALS_API_KEY": "..." }
       }
     }
   }
   ```

   Or, in Claude Code:

   ```bash
   claude mcp add intervals-icu --env INTERVALS_API_KEY=... -- uvx intervals-icu-tools
   ```

`INTERVALS_ATHLETE_ID` is optional and defaults to the key's owner.

## CLI

```bash
uv tool install intervals-icu-tools     # or: pip install intervals-icu-tools
export INTERVALS_API_KEY=...
intervals activities --from 2027-01-01
intervals fitness
intervals calendar
intervals create --date 2027-01-05 --sport Run --name "Easy" --description "- 45m Z2"
intervals upload coros-export/          # backfill history from files or folders; known files are skipped
```

## Library

```bash
pip install intervals-icu-tools
```

```python
from intervals_icu import IntervalsClient

with IntervalsClient() as client:          # reads INTERVALS_API_KEY
    for day in client.wellness("2027-01-01", "2027-01-07"):
        print(day["id"], day.get("hrv"), day.get("restingHR"))
    client.create_workout("2027-01-09", "Run", "Easy", "- 45m Z2")
```

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

Releasing: bump `version` in `pyproject.toml` and in both places in `server.json`,
merge, then push a tag `vX.Y.Z`. The release workflow publishes to PyPI and to the
[MCP Registry](https://registry.modelcontextprotocol.io).

## License

MIT, see [LICENSE](https://github.com/vjgarciag96/intervals-icu/blob/main/LICENSE).
