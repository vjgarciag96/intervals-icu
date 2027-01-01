import asyncio

from intervals_icu.mcp_server import mcp


def list_tools():
    return {t.name: t for t in asyncio.run(mcp.list_tools())}


def test_exposes_every_operation():
    assert set(list_tools()) == {
        "get_activities", "get_activity", "get_fitness", "get_calendar",
        "create_workout", "update_workout", "delete_workout", "upload_activity", "upload_activities",
    }


def test_read_tools_are_marked_read_only_and_delete_as_destructive():
    tools = list_tools()

    read_only = {name for name, t in tools.items() if t.annotations.read_only_hint}
    destructive = {name for name, t in tools.items() if t.annotations.destructive_hint}

    assert read_only == {"get_activities", "get_activity", "get_fitness", "get_calendar"}
    assert destructive == {"delete_workout"}


def test_create_workout_teaches_the_workout_syntax():
    description = list_tools()["create_workout"].description

    assert "5x" in description and "Z2" in description


def test_instructions_ask_to_agree_the_plan_before_writing():
    assert "wait for the user to agree" in mcp.instructions


def test_upload_activities_uploads_a_batch_and_hands_back_the_rest(tmp_path, monkeypatch):
    import httpx
    from intervals_icu import IntervalsClient, mcp_server

    def api(request):
        return httpx.Response(201, json={"activities": [{"id": "i1"}]})
    monkeypatch.setattr(mcp_server, "_client", IntervalsClient("secret", transport=httpx.MockTransport(api)))
    for n in range(mcp_server.UPLOAD_BATCH + 2):
        (tmp_path / f"{n:03}.fit").write_bytes(b"x")

    batch = mcp_server.upload_activities([str(tmp_path)])

    assert len(batch["results"]) == mcp_server.UPLOAD_BATCH
    assert len(batch["remaining"]) == 2
    assert "remaining" in list_tools()["upload_activities"].description
