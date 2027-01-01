import base64
import json

import httpx
import pytest

from intervals_icu import IntervalsClient, IntervalsError
from intervals_icu.cli import build_parser, run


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
