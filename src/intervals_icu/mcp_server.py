"""MCP server exposing the same operations as the CLI. Run with `intervals-mcp` (stdio)."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from intervals_icu.client import IntervalsClient

INSTRUCTIONS = """\
The user's training data from Intervals.icu, which acts as a proxy for their device
platforms (COROS, Garmin, Suunto, Wahoo, ...). Those platforms sync activities and
wellness (HRV, resting HR, sleep) into Intervals.icu, and workouts created here are
pushed by Intervals.icu to the platforms where workout upload is enabled, and from
there to the user's watch or bike computer.

Writing changes the user's watch. Before creating, moving or deleting workouts, show
the plan (a table for several sessions) and wait for the user to agree. After writing,
call get_calendar to confirm what landed.

Units in results: distance in metres, moving_time/elapsed_time in seconds,
average_speed in m/s (pace in min/km = 1000 / speed / 60). icu_training_load is the
session's training load."""

WORKOUT_SYNTAX = """\
Description uses Intervals.icu workout syntax:
- One step per line starting with '- ': a duration or distance, then a target.
- Durations: 30s, 10m, 1h15m. Distances: 400mtr, 2km, 1mi.
- Targets: zones 'Z2' (the user's zones for that sport), '75-85% HR',
  '4:30-4:40/km Pace', '90% Pace' (of threshold pace), '250w' or '88-94%' (cycling power).
- Optional cue text before the duration: '- Strides 20s Z5'.
- Repeats: a line '5x' followed by its steps, with a blank line before and after the block.
- Free text above the first step becomes the workout notes.
Example:
  - 15m Z2

  3x
  - 10m Z3
  - 3m Z1

  - 10m Z1"""

mcp = MCPServer("intervals", instructions=INSTRUCTIONS)

READ = ToolAnnotations(read_only_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)
DESTROY = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)

_client: IntervalsClient | None = None


def client() -> IntervalsClient:
    global _client
    if _client is None:
        _client = IntervalsClient()
    return _client


@mcp.tool(annotations=READ)
def get_activities(oldest: str, newest: str) -> list[dict[str, Any]]:
    """Completed activities (synced into Intervals.icu from the user's devices) between two days, YYYY-MM-DD inclusive."""
    return client().activities(oldest, newest)


@mcp.tool(annotations=READ)
def get_activity(activity_id: str) -> dict[str, Any]:
    """One activity with its laps/intervals (pace, HR, power per interval)."""
    return client().activity(activity_id)


@mcp.tool(annotations=READ)
def get_fitness(oldest: str, newest: str) -> list[dict[str, Any]]:
    """Daily fitness, fatigue, form and wellness between two days, YYYY-MM-DD inclusive.

    ctl = fitness (42-day load average), atl = fatigue (7-day), form = ctl - atl
    (roughly: below -30 high risk, -30 to -10 productive, -10 to +5 fresh, above +5 losing fitness),
    rampRate = weekly ctl change, plus hrv, restingHR and sleepSecs.
    """
    return client().wellness(oldest, newest)


@mcp.tool(annotations=READ)
def get_calendar(oldest: str, newest: str) -> list[dict[str, Any]]:
    """Planned workouts and events between two days, YYYY-MM-DD inclusive.
    Each has an id to use with update_workout and delete_workout."""
    return client().calendar(oldest, newest)


@mcp.tool(annotations=WRITE, description=(
    "Plan a workout on a day (YYYY-MM-DD). Intervals.icu pushes it to the user's watch or bike computer, "
    "so agree the plan with the user first.\n"
    "sport: Run, Ride, Swim, WeightTraining, Walk, Hike, VirtualRide, VirtualRun or Workout.\n\n"
    + WORKOUT_SYNTAX
))
def create_workout(date: str, sport: str, name: str, description: str) -> dict[str, Any]:
    return client().create_workout(date, sport, name, description)


@mcp.tool(annotations=WRITE)
def update_workout(
    event_id: str,
    date: str | None = None,
    sport: str | None = None,
    name: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Change the day, sport, name or description of a planned workout (id from get_calendar).
    A new description replaces the old one and uses the same syntax as create_workout."""
    return client().update_workout(event_id, day=date, sport=sport, name=name, description=description)


@mcp.tool(annotations=DESTROY)
def delete_workout(event_id: str) -> dict[str, str]:
    """Delete a planned workout (id from get_calendar)."""
    client().delete_workout(event_id)
    return {"deleted": event_id}


# Per upload_activities call, so one call stays well inside MCP clients' timeouts.
UPLOAD_BATCH = 25  # files
UPLOAD_BUDGET = 45.0  # seconds


@mcp.tool(annotations=WRITE)
def upload_activity(
    path: str, name: str | None = None, description: str | None = None
) -> dict[str, Any]:
    """Upload one recorded activity file from this machine: .fit, .tcx or .gpx, a .gz of one,
    or a .zip of several (keep zips to about 20 activities; large ones are rejected).
    path is a local file path. created is false when Intervals.icu already had the file;
    activity_ids lists what it holds. For many files use upload_activities."""
    return client().upload_activity(path, name=name, description=description)


@mcp.tool(annotations=WRITE, description=(
    "Upload many recorded activity files from this machine, e.g. history exported from a device "
    "platform. paths are local files or folders; folders are searched for .fit, .tcx, .gpx, .gz "
    f"and .zip files. Each call uploads at most {UPLOAD_BATCH} files, one at a time, for up to about "
    f"{UPLOAD_BUDGET:.0f} seconds, and returns a "
    "result per file (created, already uploaded, or error) plus `remaining`: the paths not tried "
    "yet. Call again with `remaining` until it is empty. Files Intervals.icu already has are "
    "reported with created false and never duplicated, so repeating a call is safe."
))
def upload_activities(paths: list[str]) -> dict[str, Any]:
    return client().upload_activities(paths, limit=UPLOAD_BATCH, time_budget=UPLOAD_BUDGET)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
