"""Thin client for the Intervals.icu public API.

Intervals.icu works as a proxy for device platforms (COROS, Garmin, Suunto,
Wahoo, ...): each connected platform syncs activities and wellness into it, and
Intervals.icu pushes planned workouts created here to every platform that has
workout upload enabled. Nothing in this module talks to those platforms directly,
so it works the same whichever watch or bike computer the athlete uses.

Auth: HTTP basic with username "API_KEY" and your key as password.
Athlete id "0" means "the athlete that owns the key".
"""

from __future__ import annotations

import os
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

import httpx

BASE_URL = "https://intervals.icu/api/v1"

# Seconds; Intervals.icu parses the file before answering, which can take a while.
UPLOAD_TIMEOUT = 120.0
# A batch with a time budget doesn't start a file with less than this left for it.
MIN_UPLOAD_TIME = 15.0

# Files Intervals.icu imports as activities. A .zip may hold several activity files.
ACTIVITY_SUFFIXES = (".fit", ".tcx", ".gpx", ".zip", ".gz")

# Sport types Intervals.icu accepts for planned workouts (subset that matters here).
SPORTS = ("Run", "Ride", "Swim", "WeightTraining", "Walk", "Hike", "VirtualRide", "VirtualRun", "Workout")

# Fields worth returning for an activity list; the raw payload has ~150 keys.
ACTIVITY_SUMMARY_FIELDS = (
    "id", "start_date_local", "type", "name", "distance", "moving_time", "elapsed_time",
    "total_elevation_gain", "average_heartrate", "max_heartrate", "average_speed",
    "pace", "icu_average_watts", "icu_training_load", "icu_intensity", "trimp",
    "perceived_exertion", "feel", "description",
)

INTERVAL_FIELDS = (
    "type", "label", "start_index", "elapsed_time", "moving_time", "distance",
    "average_heartrate", "max_heartrate", "average_speed", "average_watts",
    "average_cadence", "intensity", "zone",
)

WELLNESS_FIELDS = (
    "id", "ctl", "atl", "rampRate", "ctlLoad", "atlLoad", "restingHR", "hrv", "hrvSDNN",
    "sleepSecs", "sleepScore", "weight", "fatigue", "soreness", "stress", "mood", "readiness",
)

EVENT_FIELDS = (
    "id", "start_date_local", "category", "type", "name", "description",
    "moving_time", "distance", "icu_training_load", "paired_activity_id",
)


class IntervalsError(RuntimeError):
    """Raised when the Intervals.icu API answers with an error."""


def _pick(obj: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {k: obj[k] for k in fields if obj.get(k) is not None}


def _iso_day(d: date | str) -> str:
    return d.isoformat() if isinstance(d, date) else date.fromisoformat(d).isoformat()


class IntervalsClient:
    def __init__(
        self,
        api_key: str | None = None,
        athlete_id: str | None = None,
        *,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        api_key = api_key or os.environ.get("INTERVALS_API_KEY")
        if not api_key:
            raise IntervalsError(
                "No API key. Set INTERVALS_API_KEY (Intervals.icu → Settings → Developer Settings)."
            )
        self.athlete_id = athlete_id or os.environ.get("INTERVALS_ATHLETE_ID") or "0"
        self._http = httpx.Client(
            base_url=base_url,
            auth=("API_KEY", api_key),
            timeout=30.0,
            transport=transport,
        )

    # -- plumbing -----------------------------------------------------------

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            resp = self._http.request(method, path, **kwargs)
        except httpx.TransportError as e:  # timeouts, refused or dropped connections
            raise IntervalsError(f"{method} {path} → {type(e).__name__}: {e}") from e
        if resp.status_code >= 400:
            raise IntervalsError(f"{method} {path} → {resp.status_code}: {resp.text[:300]}")
        return resp

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        resp = self._send(method, path, **kwargs)
        if not resp.content:
            return None
        return resp.json()

    @property
    def _athlete(self) -> str:
        return f"/athlete/{self.athlete_id}"

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> IntervalsClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- reading ------------------------------------------------------------

    def activities(self, oldest: date | str, newest: date | str) -> list[dict[str, Any]]:
        """Completed activities between two days (inclusive), newest first."""
        data = self._request(
            "GET", f"{self._athlete}/activities",
            params={"oldest": _iso_day(oldest), "newest": _iso_day(newest)},
        )
        return [_pick(a, ACTIVITY_SUMMARY_FIELDS) for a in data]

    def activity(self, activity_id: str) -> dict[str, Any]:
        """One activity with its laps/intervals."""
        data = self._request("GET", f"/activity/{activity_id}", params={"intervals": "true"})
        result = _pick(data, ACTIVITY_SUMMARY_FIELDS)
        result["intervals"] = [_pick(i, INTERVAL_FIELDS) for i in data.get("icu_intervals") or []]
        return result

    def wellness(self, oldest: date | str, newest: date | str) -> list[dict[str, Any]]:
        """Daily fitness (ctl), fatigue (atl), form (ctl-atl) and wellness metrics."""
        data = self._request(
            "GET", f"{self._athlete}/wellness",
            params={"oldest": _iso_day(oldest), "newest": _iso_day(newest)},
        )
        rows = []
        for w in data:
            row = _pick(w, WELLNESS_FIELDS)
            if w.get("ctl") is not None and w.get("atl") is not None:
                row["form"] = round(w["ctl"] - w["atl"], 1)
            rows.append(row)
        return rows

    def calendar(self, oldest: date | str, newest: date | str) -> list[dict[str, Any]]:
        """Planned workouts and other calendar events between two days."""
        data = self._request(
            "GET", f"{self._athlete}/events",
            params={"oldest": _iso_day(oldest), "newest": _iso_day(newest)},
        )
        return [_pick(e, EVENT_FIELDS) for e in data]

    # -- writing ------------------------------------------------------------

    def upload_activity(
        self,
        path: str | Path,
        *,
        name: str | None = None,
        description: str | None = None,
        external_id: str | None = None,
        timeout: float = UPLOAD_TIMEOUT,
    ) -> dict[str, Any]:
        """Upload a recorded activity file: .fit, .tcx or .gpx, a .gz of one, or a .zip
        of several (Intervals.icu imports every activity file in it, but rejects large zips).

        Intervals.icu de-dupes by a hash of the file, so uploading the same file twice
        is safe: `created` is False and no new activity appears. A multisport file or a
        zip becomes several activities, hence a list of ids.
        """
        path = Path(path)
        if not path.is_file():
            raise IntervalsError(f"No such file: {path}")
        params = {k: v for k, v in (("name", name), ("description", description),
                                    ("external_id", external_id)) if v is not None}
        try:
            f = path.open("rb")
        except OSError as e:
            raise IntervalsError(f"Cannot read {path}: {e.strerror or e}") from e
        with f:
            resp = self._send(
                "POST", f"{self._athlete}/activities",
                params=params, files={"file": (path.name, f)}, timeout=timeout,
            )
        data = resp.json() if resp.content else {}
        return {
            "file": str(path),
            "created": resp.status_code == 201,
            "activity_ids": [a["id"] for a in data.get("activities") or [] if a.get("id")],
        }

    def upload_activities(
        self,
        paths: Iterable[str | Path],
        *,
        limit: int | None = None,
        time_budget: float | None = None,
        on_result: Callable[[int, int, dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Upload activity files one request at a time; folders are searched for them.

        A file that fails gets an `error` result and the rest still upload. `limit` caps
        how many files are tried and `time_budget` how many seconds the batch may take:
        no file starts with less than MIN_UPLOAD_TIME left, and each request's timeout is
        cut to the time left. Files not tried come back in `remaining`, to pass to the
        next call. `on_result(n, total, result)` is called after each file.
        """
        if limit is not None and limit < 1:
            raise ValueError(f"limit must be at least 1, got {limit}")
        if time_budget is not None and time_budget < MIN_UPLOAD_TIME:
            raise ValueError(f"time_budget must be at least {MIN_UPLOAD_TIME}s, got {time_budget}")
        files = activity_files(paths)
        if not files:
            raise IntervalsError(f"No activity files ({', '.join(ACTIVITY_SUFFIXES)}) found.")
        batch = files if limit is None else files[:limit]
        start = time.monotonic()
        results: list[dict[str, Any]] = []
        for path in batch:
            timeout = UPLOAD_TIMEOUT
            if time_budget is not None:
                left = time_budget - (time.monotonic() - start)
                if left < MIN_UPLOAD_TIME:
                    break
                timeout = min(timeout, left)
            try:
                result = self.upload_activity(path, timeout=timeout)
            except IntervalsError as e:
                result = {"file": str(path), "error": str(e)}
            results.append(result)
            if on_result:
                on_result(len(results), len(batch), result)
        return {"results": results, "remaining": [str(p) for p in files[len(results):]]}

    def create_workout(
        self, day: date | str, sport: str, name: str, description: str
    ) -> dict[str, Any]:
        """Plan a workout on a day. `description` uses Intervals.icu workout syntax,
        e.g. "- 10m Z2\\n\\n4x\\n- 4m Z4\\n- 2m Z1\\n\\n- 10m Z1"."""
        _check_sport(sport)
        body = {
            "category": "WORKOUT",
            "start_date_local": f"{_iso_day(day)}T00:00:00",
            "type": sport,
            "name": name,
            "description": description,
        }
        return _pick(self._request("POST", f"{self._athlete}/events", json=body), EVENT_FIELDS)

    def update_workout(
        self,
        event_id: int | str,
        *,
        day: date | str | None = None,
        sport: str | None = None,
        name: str | None = None,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Change any of day, sport, name or description of a planned workout."""
        body: dict[str, Any] = {}
        if day is not None:
            body["start_date_local"] = f"{_iso_day(day)}T00:00:00"
        if sport is not None:
            _check_sport(sport)
            body["type"] = sport
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        if not body:
            raise IntervalsError("Nothing to update.")
        return _pick(
            self._request("PUT", f"{self._athlete}/events/{event_id}", json=body), EVENT_FIELDS
        )

    def delete_workout(self, event_id: int | str) -> None:
        self._request("DELETE", f"{self._athlete}/events/{event_id}")


def activity_files(paths: Iterable[str | Path]) -> list[Path]:
    """Expand folders into the activity files under them, skipping hidden files such as
    the ._ copies macOS leaves in unpacked archives. Other paths are kept as given, so a
    missing file is reported when its upload fails rather than dropped."""
    files: dict[Path, None] = {}
    for path in map(Path, paths):
        if path.is_dir():
            found = (f for f in path.rglob("*") if f.is_file()
                     and f.suffix.lower() in ACTIVITY_SUFFIXES
                     and not any(part.startswith(".") for part in f.relative_to(path).parts))
            files.update(dict.fromkeys(sorted(found)))
        else:
            files[path] = None
    return list(files)


def _check_sport(sport: str) -> None:
    if sport not in SPORTS:
        raise IntervalsError(f"Unknown sport {sport!r}; use one of {', '.join(SPORTS)}.")


def today() -> date:
    return datetime.now().date()
