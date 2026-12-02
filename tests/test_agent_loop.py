"""Tests for the tool-calling loop."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace

import pytest

import llm_file_assistant as assistant_module
from llm_file_assistant import (
    FileAssistant,
    MAX_TOOL_RESULT_CHARS,
    Workspace,
    _shrink_result,
    execute_tool,
)


def _response(content=None, tool_calls=None):
    """Create a fake chat completion."""
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call(name, arguments, call_id):
    """Create a fake tool call."""
    if not isinstance(arguments, str):
        arguments = json.dumps(arguments)
    function = SimpleNamespace(name=name, arguments=arguments)
    return SimpleNamespace(id=call_id, type="function", function=function)


class ScriptedClient:
    """Mock client that returns scripted responses."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        completions = SimpleNamespace(create=self.create)
        self.chat = SimpleNamespace(completions=completions)

    def create(self, **kwargs):
        # Snapshot because messages are mutated between calls.
        self.calls.append(copy.deepcopy(kwargs))
        if not self.script:
            raise AssertionError("The assistant made more calls than the script allows")
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _assistant(client, tmp_path, *, max_steps=12):
    return FileAssistant(
        client,
        "fake-model",
        Workspace(tmp_path),
        max_steps=max_steps,
        verbose=False,
    )


def test_run_executes_tool_and_returns_final_answer(tmp_path):
    (tmp_path / "resume.txt").write_text(
        "Jane Doe\nPython developer\n",
        encoding="utf-8",
    )
    client = ScriptedClient(
        [
            _response(
                tool_calls=[
                    _tool_call("read_file", {"filepath": "resume.txt"}, "call_read")
                ]
            ),
            _response(content="Jane Doe knows Python."),
        ]
    )
    assistant = _assistant(client, tmp_path)

    answer = assistant.run("Who knows Python?")

    assert answer == "Jane Doe knows Python."
    assert len(client.calls) == 2

    first = client.calls[0]
    assert first["model"] == "fake-model"
    assert first["tools"] == assistant_module.TOOL_SPECS
    assert [message["role"] for message in first["messages"]] == ["system", "user"]

    second_messages = client.calls[1]["messages"]
    assert [message["role"] for message in second_messages] == [
        "system",
        "user",
        "assistant",
        "tool",
    ]

    echoed = second_messages[2]
    assert echoed["tool_calls"][0]["id"] == "call_read"
    assert echoed["tool_calls"][0]["function"]["name"] == "read_file"

    tool_message = second_messages[3]
    assert tool_message["tool_call_id"] == "call_read"
    payload = json.loads(tool_message["content"])
    assert payload["ok"] is True
    assert payload["filepath"] == "resume.txt"
    assert "Python developer" in payload["content"]

    assert assistant.messages[-1] == {"role": "assistant", "content": answer}


def test_run_handles_multiple_tool_calls_in_one_turn(tmp_path):
    (tmp_path / "a.txt").write_text("Alice", encoding="utf-8")
    (tmp_path / "b.txt").write_text("Bob", encoding="utf-8")
    client = ScriptedClient(
        [
            _response(
                tool_calls=[
                    _tool_call("read_file", {"filepath": "a.txt"}, "call_a"),
                    _tool_call("read_file", {"filepath": "b.txt"}, "call_b"),
                ]
            ),
            _response(content="Alice and Bob."),
        ]
    )

    answer = _assistant(client, tmp_path).run("Read both files")

    assert answer == "Alice and Bob."
    tool_messages = [
        message
        for message in client.calls[1]["messages"]
        if message["role"] == "tool"
    ]
    assert [message["tool_call_id"] for message in tool_messages] == [
        "call_a",
        "call_b",
    ]
    assert all(json.loads(message["content"])["ok"] for message in tool_messages)


def test_invalid_json_arguments_are_sent_back_as_a_tool_error(tmp_path):
    client = ScriptedClient(
        [
            _response(
                tool_calls=[
                    _tool_call("read_file", "{not valid json", "call_bad")
                ]
            ),
            _response(content="I could not parse that call."),
        ]
    )
    assistant = _assistant(client, tmp_path)

    answer = assistant.run("Read something")

    assert answer == "I could not parse that call."
    tool_message = next(
        message for message in assistant.messages if message["role"] == "tool"
    )
    payload = json.loads(tool_message["content"])
    assert payload["ok"] is False
    assert payload["error"]["code"] == "invalid_json_arguments"


def test_workspace_blocks_paths_outside_the_root(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    result = execute_tool(
        "read_file",
        {"filepath": "../outside.txt"},
        Workspace(tmp_path),
    )

    assert result["ok"] is False
    assert result["error"]["code"] == "path_outside_workspace"


def test_list_files_wrapper_reports_a_missing_directory(tmp_path):
    result = execute_tool(
        "list_files",
        {"directory": "missing"},
        Workspace(tmp_path),
    )

    assert result["ok"] is False
    assert result["error"]["code"] == "directory_not_found"


def test_unknown_tool_returns_an_error_envelope(tmp_path):
    result = execute_tool("delete_everything", {}, Workspace(tmp_path))

    assert result["ok"] is False
    assert result["error"]["code"] == "unknown_tool"


def test_max_steps_stops_a_looping_model(tmp_path):
    (tmp_path / "a.txt").write_text("Alice", encoding="utf-8")
    looping_response = _response(
        tool_calls=[_tool_call("read_file", {"filepath": "a.txt"}, "call_loop")]
    )
    client = ScriptedClient([looping_response, looping_response])
    assistant = _assistant(client, tmp_path, max_steps=2)

    answer = assistant.run("Loop forever")

    assert "stopped after 2" in answer
    assert len(client.calls) == 2


def test_chat_retries_a_rate_limit(monkeypatch, tmp_path):
    class RateLimitError(Exception):
        status_code = 429

    sleeps = []
    monkeypatch.setattr(assistant_module.time, "sleep", sleeps.append)
    client = ScriptedClient([RateLimitError("busy"), _response(content="recovered")])

    answer = _assistant(client, tmp_path).run("Hi")

    assert answer == "recovered"
    assert len(client.calls) == 2
    assert sleeps == [2.0]


def test_chat_does_not_retry_bad_credentials(monkeypatch, tmp_path):
    class AuthenticationError(Exception):
        status_code = 401

    sleeps = []
    monkeypatch.setattr(assistant_module.time, "sleep", sleeps.append)
    error = AuthenticationError("invalid key")
    client = ScriptedClient([error])

    with pytest.raises(AuthenticationError):
        _assistant(client, tmp_path).run("Hi")

    assert len(client.calls) == 1
    assert sleeps == []


def test_shrink_result_truncates_large_content():
    result = {"ok": True, "content": "x" * (MAX_TOOL_RESULT_CHARS + 25)}

    shrunk = _shrink_result(result)

    assert shrunk["truncated"] is True
    assert shrunk["content"].endswith(
        "[truncated 25 characters by the assistant]"
    )
    assert result["content"] == "x" * (MAX_TOOL_RESULT_CHARS + 25)


def test_shrink_result_leaves_small_content_unchanged():
    result = {"ok": True, "content": "short"}

    assert _shrink_result(result) is result