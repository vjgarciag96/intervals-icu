import asyncio

from intervals_icu.mcp_server import mcp


def list_tools():
    return {t.name: t for t in asyncio.run(mcp.list_tools())}


def test_exposes_every_operation():
    assert set(list_tools()) == {
        "get_activities", "get_activity", "get_fitness", "get_calendar",
        "create_workout", "update_workout", "delete_workout", "upload_activity",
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
