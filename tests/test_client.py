import base64
import json

import httpx
import pytest

from intervals_icu import IntervalsClient, IntervalsError
from intervals_icu.client import activity_files
from intervals_icu.cli import build_parser, main, run


class FakeApi:
    """Records requests and answers from a route table."""

    def __init__(self, routes):
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = (request.method, request.url.path)
        if key not in self.routes:
            return httpx.Response(404, text="not found")
        status, body = self.routes[key]
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)


def make_client(routes):
    api = FakeApi(routes)
    return IntervalsClient("secret", transport=httpx.MockTransport(api)), api


def test_authenticates_as_api_key_user_for_own_athlete():
    client, api = make_client({("GET", "/api/v1/athlete/0/activities"): (200, [])})

    client.activities("2027-01-01", "2027-01-07")

    auth = api.requests[0].headers["authorization"]
    assert auth == "Basic " + base64.b64encode(b"API_KEY:secret").decode()


def test_activities_sends_range_and_trims_fields():
    raw = {"id": "i1", "type": "Run", "distance": 10000.0, "icu_training_load": 60,
           "some_internal_field": "x", "average_heartrate": None}
    client, api = make_client({("GET", "/api/v1/athlete/0/activities"): (200, [raw])})

    result = client.activities("2027-01-01", "2027-01-07")

    assert api.requests[0].url.params["oldest"] == "2027-01-01"
    assert api.requests[0].url.params["newest"] == "2027-01-07"
    assert result == [{"id": "i1", "type": "Run", "distance": 10000.0, "icu_training_load": 60}]


def test_activity_includes_intervals():
    raw = {"id": "i1", "type": "Run", "icu_intervals": [{"type": "WORK", "average_heartrate": 165, "junk": 1}]}
    client, api = make_client({("GET", "/api/v1/activity/i1"): (200, raw)})

    result = client.activity("i1")

    assert api.requests[0].url.params["intervals"] == "true"
    assert result["intervals"] == [{"type": "WORK", "average_heartrate": 165}]


def test_wellness_adds_form():
    client, _ = make_client({("GET", "/api/v1/athlete/0/wellness"): (
        200, [{"id": "2027-01-01", "ctl": 50.0, "atl": 62.34}, {"id": "2027-01-02", "hrv": 55}])})

    result = client.wellness("2027-01-01", "2027-01-02")

    assert result[0]["form"] == -12.3
    assert "form" not in result[1]


def test_create_workout_posts_planned_event():
    client, api = make_client({("POST", "/api/v1/athlete/0/events"): (200, {"id": 42, "name": "Tempo"})})

    result = client.create_workout("2027-01-05", "Run", "Tempo", "- 10m Z2\n- 20m Z3")

    assert json.loads(api.requests[0].content) == {
        "category": "WORKOUT", "start_date_local": "2027-01-05T00:00:00",
        "type": "Run", "name": "Tempo", "description": "- 10m Z2\n- 20m Z3",
    }
    assert result == {"id": 42, "name": "Tempo"}


def test_update_sends_only_changed_fields():
    client, api = make_client({("PUT", "/api/v1/athlete/0/events/42"): (200, {"id": 42})})

    client.update_workout(42, day="2027-01-06")

    assert json.loads(api.requests[0].content) == {"start_date_local": "2027-01-06T00:00:00"}


def test_update_with_nothing_fails():
    client, _ = make_client({})
    with pytest.raises(IntervalsError, match="Nothing to update"):
        client.update_workout(42)


def test_rejects_unknown_sport_without_calling_api():
    client, api = make_client({})
    with pytest.raises(IntervalsError, match="Unknown sport"):
        client.create_workout("2027-01-05", "Running", "x", "- 10m Z2")
    assert api.requests == []


def test_api_error_is_raised_with_status():
    client, _ = make_client({("DELETE", "/api/v1/athlete/0/events/42"): (403, {"error": "denied"})})
    with pytest.raises(IntervalsError, match="403"):
        client.delete_workout(42)


def test_rejects_bad_date():
    client, _ = make_client({})
    with pytest.raises(ValueError):
        client.activities("01/01/2027", "2027-01-07")


def test_missing_key_is_explained(monkeypatch):
    monkeypatch.delenv("INTERVALS_API_KEY", raising=False)
    with pytest.raises(IntervalsError, match="INTERVALS_API_KEY"):
        IntervalsClient()


def test_cli_create_routes_to_client():
    client, api = make_client({("POST", "/api/v1/athlete/0/events"): (200, {"id": 7})})
    args = build_parser().parse_args(
        ["create", "--date", "2027-01-05", "--sport", "Run", "--name", "Easy", "--description", "- 40m Z2"])

    assert run(args, client) == {"id": 7}
    assert json.loads(api.requests[0].content)["description"] == "- 40m Z2"


UPLOAD = ("POST", "/api/v1/athlete/0/activities")


def fit_file(tmp_path, name="run.fit", content=b"FITDATA"):
    path = tmp_path / name
    path.write_bytes(content)
    return path


def test_upload_sends_file_as_multipart_with_options(tmp_path):
    client, api = make_client({UPLOAD: (201, {"id": "u1", "activities": [{"id": "i9"}]})})

    result = client.upload_activity(fit_file(tmp_path), name="Long run", external_id="coros-1")

    request = api.requests[0]
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b'filename="run.fit"' in request.content and b"FITDATA" in request.content
    assert request.url.params["name"] == "Long run"
    assert request.url.params["external_id"] == "coros-1"
    assert "description" not in request.url.params
    assert result == {"file": str(tmp_path / "run.fit"), "created": True, "activity_ids": ["i9"]}


def test_upload_of_known_file_reports_not_created(tmp_path):
    client, _ = make_client({UPLOAD: (200, {"id": "u1", "activities": [{"id": "i9"}]})})

    assert client.upload_activity(fit_file(tmp_path))["created"] is False


def test_upload_of_missing_file_fails_without_calling_api(tmp_path):
    client, api = make_client({})
    with pytest.raises(IntervalsError, match="No such file"):
        client.upload_activity(tmp_path / "nope.fit")
    assert api.requests == []


def test_cli_upload_keeps_going_past_a_failed_file(tmp_path):
    client, api = make_client({UPLOAD: (201, {"activities": [{"id": "i1"}]})})
    good = fit_file(tmp_path)
    args = build_parser().parse_args(["upload", str(tmp_path / "missing.fit"), str(good)])

    results = run(args, client)

    assert "No such file" in results[0]["error"]
    assert results[1]["activity_ids"] == ["i1"]
    assert len(api.requests) == 1


def test_cli_upload_refuses_per_activity_options_for_several_files(tmp_path):
    client, api = make_client({})
    args = build_parser().parse_args(["upload", "a.fit", "b.fit", "--name", "x"])
    with pytest.raises(IntervalsError, match="single file"):
        run(args, client)
    assert api.requests == []


def test_cli_upload_exits_with_failure_when_a_file_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERVALS_API_KEY", "secret")
    assert main(["upload", str(tmp_path / "missing.fit")]) == 1


def test_network_failure_is_raised_as_intervals_error():
    def api(request):
        raise httpx.ReadTimeout("timed out", request=request)
    client = IntervalsClient("secret", transport=httpx.MockTransport(api))

    with pytest.raises(IntervalsError, match="ReadTimeout"):
        client.activities("2027-01-01", "2027-01-07")


def test_unreadable_file_is_raised_as_intervals_error(tmp_path, monkeypatch):
    client, api = make_client({})
    path = fit_file(tmp_path)
    monkeypatch.setattr(type(path), "open", lambda *a, **k: (_ for _ in ()).throw(
        PermissionError(13, "Permission denied")))

    with pytest.raises(IntervalsError, match="Cannot read .*Permission denied"):
        client.upload_activity(path)
    assert api.requests == []


def test_cli_upload_keeps_going_past_a_network_failure(tmp_path):
    def api(request):
        if b"first.fit" in request.content:
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(201, json={"activities": [{"id": "i2"}]})
    client = IntervalsClient("secret", transport=httpx.MockTransport(api))
    args = build_parser().parse_args(
        ["upload", str(fit_file(tmp_path, "first.fit")), str(fit_file(tmp_path, "second.fit"))])

    results = run(args, client)

    assert "ConnectError" in results[0]["error"]
    assert results[1]["activity_ids"] == ["i2"]


def test_activity_files_finds_activity_files_in_folders(tmp_path):
    for name in ["2026/run.FIT", "2026/ride.gpx.gz", "2025/swim.tcx", "notes.txt",
                 "2025/._run.fit", ".cache/old.fit"]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")

    found = activity_files([tmp_path, "missing.fit"])

    assert [str(p.relative_to(tmp_path)) for p in found[:-1]] == [
        "2025/swim.tcx", "2026/ride.gpx.gz", "2026/run.FIT"]
    assert str(found[-1]) == "missing.fit"


def test_upload_activities_stops_at_limit_and_returns_the_rest(tmp_path):
    client, api = make_client({UPLOAD: (201, {"activities": [{"id": "i1"}]})})
    for name in ["a.fit", "b.fit", "c.fit"]:
        fit_file(tmp_path, name)
    seen = []

    batch = client.upload_activities([tmp_path], limit=2, on_result=lambda n, total, r: seen.append((n, total)))

    assert [r["file"] for r in batch["results"]] == [str(tmp_path / "a.fit"), str(tmp_path / "b.fit")]
    assert batch["remaining"] == [str(tmp_path / "c.fit")]
    assert seen == [(1, 2), (2, 2)]
    assert len(api.requests) == 2


def test_upload_activities_with_nothing_to_upload_fails(tmp_path):
    client, _ = make_client({})
    with pytest.raises(IntervalsError, match="No activity files"):
        client.upload_activities([tmp_path])


def test_cli_upload_searches_folders(tmp_path):
    client, api = make_client({UPLOAD: (201, {"activities": [{"id": "i1"}]})})
    fit_file(tmp_path, "a.fit")
    fit_file(tmp_path, "b.fit")

    results = run(build_parser().parse_args(["upload", str(tmp_path)]), client)

    assert [r["created"] for r in results] == [True, True]
    assert len(api.requests) == 2


def test_cli_upload_passes_activity_options_for_a_single_file(tmp_path):
    client, api = make_client({UPLOAD: (201, {"activities": [{"id": "i1"}]})})
    args = build_parser().parse_args(["upload", str(fit_file(tmp_path)), "--name", "Long run"])

    results = run(args, client)

    assert api.requests[0].url.params["name"] == "Long run"
    assert results[0]["activity_ids"] == ["i1"]


@pytest.mark.parametrize("options", [{"limit": 0}, {"limit": -1}, {"time_budget": 5}])
def test_upload_activities_rejects_limits_that_would_never_progress(tmp_path, options):
    client, api = make_client({})
    fit_file(tmp_path)
    with pytest.raises(ValueError):
        client.upload_activities([tmp_path], **options)
    assert api.requests == []


def test_upload_activities_stops_starting_files_when_the_time_budget_runs_low(tmp_path, monkeypatch):
    timeouts = []

    def api(request):
        timeouts.append(request.extensions["timeout"]["read"])
        return httpx.Response(201, json={"activities": [{"id": "i1"}]})
    client = IntervalsClient("secret", transport=httpx.MockTransport(api))
    for name in ["a.fit", "b.fit", "c.fit"]:
        fit_file(tmp_path, name)
    now = iter([0.0, 0.0, 30.0, 50.0])  # start, then before each file
    monkeypatch.setattr("intervals_icu.client.time.monotonic", lambda: next(now))

    batch = client.upload_activities([tmp_path], time_budget=60)

    assert timeouts == [60.0, 30.0]  # each request cut to the time left
    assert [r["file"] for r in batch["results"]] == [str(tmp_path / "a.fit"), str(tmp_path / "b.fit")]
    assert batch["remaining"] == [str(tmp_path / "c.fit")]  # only 10s left: not started
