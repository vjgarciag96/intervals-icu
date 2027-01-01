# intervals-icu

[![Tests](https://github.com/vjgarciag96/intervals-icu/actions/workflows/tests.yml/badge.svg)](https://github.com/vjgarciag96/intervals-icu/actions/workflows/tests.yml)

Read your training from Intervals.icu and plan workouts that Intervals.icu pushes to
your watch or bike computer. Intervals.icu acts as a proxy: it already connects to
COROS, Garmin, Suunto, Wahoo and others, so this works with any of them without
talking to those platforms directly. One library, two front-ends:

- `intervals-mcp` — MCP server over stdio. This is how an AI assistant (Claude,
  ChatGPT, Cursor or any other MCP client) reaches your data: the tools, their
  descriptions and the server instructions carry the units, form ranges, workout
  syntax and the "agree the plan before writing" rule.
- `intervals` — CLI printing JSON, for you: quick checks and debugging.

```
COROS / Garmin / … ──activities, wellness──▶ Intervals.icu ──planned workouts──▶ COROS / Garmin / … ──▶ watch
                          ▲
                intervals_icu.client
                  ├── cli.py         (intervals)
                  └── mcp_server.py  (intervals-mcp)
```

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[mcp,dev]'
export INTERVALS_API_KEY=...   # Intervals.icu → Settings → Developer Settings
# optional: INTERVALS_ATHLETE_ID (defaults to 0 = the key's owner)
```

In Intervals.icu → Settings → Connections, open your device platform (COROS, Garmin,
…) and make sure uploading planned workouts is enabled, or created workouts stay in
Intervals.icu.

## Use

```bash
.venv/bin/intervals activities --from 2027-01-01
.venv/bin/intervals fitness
.venv/bin/intervals calendar
.venv/bin/intervals create --date 2027-01-05 --sport Run --name "Easy" --description "- 45m Z2"
```

Register the MCP server with your AI client. Most clients take a JSON entry like this
(in their MCP settings file or UI):

```json
{
  "mcpServers": {
    "intervals": {
      "command": "/absolute/path/to/.venv/bin/intervals-mcp",
      "env": { "INTERVALS_API_KEY": "..." }
    }
  }
}
```

Some have a command for it, e.g. Claude Code:

```bash
claude mcp add intervals --env INTERVALS_API_KEY=$INTERVALS_API_KEY -- "$PWD/.venv/bin/intervals-mcp"
```

## Tests

```bash
.venv/bin/pytest
```

## License

MIT, see [LICENSE](LICENSE).
