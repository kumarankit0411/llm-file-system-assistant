#!/usr/bin/env python3
"""CLI and tool-calling agent for the filesystem tools."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

import fs_tools

PROJECT_ROOT = Path(__file__).resolve().parent

# Load .env; existing environment variables take precedence.
load_dotenv(PROJECT_ROOT / ".env")


# ---------------------------------------------------------------------------
# Workspace sandbox
# ---------------------------------------------------------------------------


class ToolError(Exception):
    """An invalid or unsafe tool argument."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

class Workspace:
    """Resolve paths and reject anything outside the workspace root."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()

    def resolve(self, filepath: str) -> Path:
        if not isinstance(filepath, str) or not filepath.strip():
            raise ToolError("invalid_path", "filepath must be a non-empty string")
        if "\x00" in filepath:
            raise ToolError("invalid_path", "filepath contains a NUL byte")

        candidate = Path(filepath).expanduser()
        if not candidate.is_absolute():
            candidate = self.root / candidate

        resolved = candidate.resolve(strict=False)

        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise ToolError(
                "path_outside_workspace",
                f"Path {filepath!r} resolves outside the workspace "
                f"({self.root}). Use a path relative to the workspace.",
            ) from exc

        return resolved

    def display(self, path: str | Path) -> str:
        """Absolute path -> short workspace-relative path for the model."""
        resolved = Path(path).resolve(strict=False)
        try:
            relative = resolved.relative_to(self.root)
        except ValueError:
            return str(resolved)
        return "." if str(relative) == "." else str(relative)


def _tool_error(tool: str, code: str, message: str, **details: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "ok": False,
        "tool": tool,
        "error": {"code": code, "message": message},
    }
    if details:
        result["error"].update(details)
    return result


# ---------------------------------------------------------------------------
# Tool wrappers
# ---------------------------------------------------------------------------


def tool_read_file(workspace: Workspace, arguments: dict[str, Any]) -> dict[str, Any]:
    result = fs_tools.read_file(str(workspace.resolve(arguments.get("filepath"))))
    if result.get("ok"):
        result["filepath"] = workspace.display(result["filepath"])
    return result

def tool_list_files(workspace: Workspace, arguments: dict[str, Any]) -> dict[str, Any]:
    directory = workspace.resolve(arguments.get("directory") or ".")

    if not directory.exists():
        return _tool_error(
            "list_files",
            "directory_not_found",
            f"No directory at {workspace.display(directory)}",
            directory=workspace.display(directory),
        )
    if not directory.is_dir():
        return _tool_error(
            "list_files",
            "not_a_directory",
            f"{workspace.display(directory)} is a file, not a directory",
            directory=workspace.display(directory),
        )

    extension = arguments.get("extension")
    if extension is not None and not isinstance(extension, str):
        return _tool_error(
            "list_files",
            "invalid_extension",
            "extension must be a string such as '.pdf'",
        )

    files = fs_tools.list_files(
        str(directory),
        extension=extension,
        recursive=arguments.get("recursive", False) is True,
    )
    for item in files:
        item["path"] = workspace.display(item["path"])

    return {
        "ok": True,
        "tool": "list_files",
        "directory": workspace.display(directory),
        "count": len(files),
        "files": files,
    }


def tool_write_file(workspace: Workspace, arguments: dict[str, Any]) -> dict[str, Any]:
    content = arguments.get("content")
    if not isinstance(content, str):
        return _tool_error(
            "write_file",
            "invalid_content",
            "content must be a string",
        )

    result = fs_tools.write_file(
        str(workspace.resolve(arguments.get("filepath"))),
        content,
    )
    if result.get("ok"):
        result["filepath"] = workspace.display(result["filepath"])
    return result


def tool_search_in_file(workspace: Workspace, arguments: dict[str, Any]) -> dict[str, Any]:
    keyword = arguments.get("keyword")
    if not isinstance(keyword, str) or not keyword.strip():
        return _tool_error(
            "search_in_file",
            "invalid_keyword",
            "keyword must be a non-empty string",
        )

    try:
        context_chars = max(20, min(int(arguments.get("context_chars", 80)), 500))
        max_matches = max(1, min(int(arguments.get("max_matches", 20)), 100))
    except (TypeError, ValueError):
        return _tool_error(
            "search_in_file",
            "invalid_arguments",
            "context_chars and max_matches must be integers",
        )

    result = fs_tools.search_in_file(
        str(workspace.resolve(arguments.get("filepath"))),
        keyword,
        context_chars=context_chars,
        max_matches=max_matches,
    )
    if result.get("ok"):
        result["filepath"] = workspace.display(result["filepath"])
    return result


TOOL_FUNCTIONS: dict[str, Callable[[Workspace, dict[str, Any]], dict[str, Any]]] = {
    "read_file": tool_read_file,
    "list_files": tool_list_files,
    "write_file": tool_write_file,
    "search_in_file": tool_search_in_file,
}

def execute_tool(
    name: str,
    arguments: dict[str, Any],
    workspace: Workspace,
) -> dict[str, Any]:
    """Run one tool and guarantee a JSON-serialisable result."""
    function = TOOL_FUNCTIONS.get(name)
    if function is None:
        return _tool_error(name, "unknown_tool", f"Unknown tool {name!r}")

    if not isinstance(arguments, dict):
        return _tool_error(name, "invalid_arguments", "Tool arguments must be a JSON object")

    try:
        return function(workspace, arguments)
    except ToolError as exc:
        return _tool_error(name, exc.code, exc.message)
    except Exception as exc:  # noqa: BLE001 - tool boundary
        return _tool_error(name, "tool_failed", f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
# Tool schemas
# ---------------------------------------------------------------------------

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "Read a resume or text document (PDF, DOCX, TXT, MD, CSV, JSON) "
                "and return its extracted text plus metadata. Use this when you "
                "need the actual contents to answer or summarise."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Path to the file, relative to the workspace root.",
                    }
                },
                "required": ["filepath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": (
                "List files in a directory with size and modified date. "
                "Resumes may be .pdf, .docx, or .txt. Do NOT set extension unless "
                "the user explicitly asks for a specific format. Omit extension to "
                "list every format. Use this first when the user refers to a folder."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {
                        "type": "string",
                        "description": (
                            "Directory to list, relative to the workspace root. "
                            "Use '.' for the root."
                        ),
                    },
                    "extension": {
                        "type": "string",
                        "description": (
                            "Optional format filter. Only set this when the user asks for a "
                            "specific type, e.g. 'PDFs only'. Omit it to list all formats."
                        ),
                    },
                    "recursive": {
                        "type": "boolean",
                        "description": "Include nested subdirectories. Default false.",
                    },
                },
                "required": ["directory"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Write UTF-8 text to a file, creating parent directories if needed. "
                "Use this to save summaries or reports. Overwrites an existing file."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Destination path, relative to the workspace root.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Full text content to write.",
                    },
                },
                "required": ["filepath", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_in_file",
            "description": (
                "Case-insensitive keyword search inside one file. Returns match "
                "count, line numbers and a short context snippet. Prefer this "
                "over reading every file when the user asks which documents "
                "mention a skill or phrase."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "File to search, relative to the workspace root.",
                    },
                    "keyword": {
                        "type": "string",
                        "description": "Literal text to find, e.g. 'Python' or 'Kubernetes'.",
                    },
                    "context_chars": {
                        "type": "integer",
                        "description": "Characters of context on each side (20-500). Default 80.",
                    },
                    "max_matches": {
                        "type": "integer",
                        "description": "Maximum detailed matches to return (1-100). Default 20.",
                    },
                },
                "required": ["filepath", "keyword"],
            },
        },
    },
]

SYSTEM_PROMPT = """You are a careful file-system assistant working inside a sandboxed project folder.

Rules:
- Use the provided tools for every fact about files. Never invent file names or contents.
- Resumes in this workspace may be PDF, DOCX, or TXT. When the user says
  "all resumes", call list_files with only the directory and NO extension
  filter. Only set `extension` when the user explicitly asks for one format,
  such as "PDFs only" or "Word documents only".
- Paths are relative to the workspace root, for example
  `sample_data/resumes/resume_john_doe.pdf`.
- To find which documents mention something, call list_files first, then call
  search_in_file for each relevant file. Do not read every file if search suffices.
- To summarise a resume, call read_file, then call write_file with a Markdown
  summary. Unless the user gives a path, save it to
  `sample_data/summaries/<original_stem>_summary.md`.
- If a tool returns `"ok": false`, read the error code, adapt if possible, and
  tell the user plainly if you cannot complete the request.
- Finish with a concise answer that names the files you used.

Example:
  User: "Read all resumes in sample_data/resumes"
  Correct first call: list_files({"directory": "sample_data/resumes"})
  Wrong first call:   list_files({"directory": "sample_data/resumes", "extension": ".pdf"})
"""


# ---------------------------------------------------------------------------
# Provider configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProviderPreset:
    base_url: str
    model: str
    key_env: tuple[str, ...]
    signup_url: str


PRESETS: dict[str, ProviderPreset] = {
    "groq": ProviderPreset(
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.3-70b-versatile",
        key_env=("GROQ_API_KEY",),
        signup_url="https://console.groq.com/keys",
    ),
    "openrouter": ProviderPreset(
        base_url="https://openrouter.ai/api/v1",
        model="openai/gpt-4o-mini",
        key_env=("OPENROUTER_API_KEY",),
        signup_url="https://openrouter.ai/keys",
    ),
    "gemini": ProviderPreset(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        model="gemini-2.5-flash",
        key_env=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        signup_url="https://aistudio.google.com/apikey",
    ),
    "openai": ProviderPreset(
        base_url="https://api.openai.com/v1",
        model="gpt-4.1-mini",
        key_env=("OPENAI_API_KEY",),
        signup_url="https://platform.openai.com/api-keys",
    ),
}

class ConfigurationError(Exception):
    """Missing key, bad provider name, or missing SDK."""


@dataclass
class LLMConfig:
    provider: str
    base_url: str
    model: str
    api_key: str

def resolve_config(provider: str | None = None, model: str | None = None) -> LLMConfig:
    """Resolve a provider preset plus environment overrides."""
    name = (provider or os.getenv("LLM_PROVIDER") or "").strip().lower()

    # Pick the first provider with a configured key.
    if not name:
        for candidate in ("groq", "openrouter", "gemini", "openai"):
            if any(os.getenv(env) for env in PRESETS[candidate].key_env):
                name = candidate
                break
        name = name or "groq"

    if name not in PRESETS:
        raise ConfigurationError(
            f"Unknown provider {name!r}. Choose one of: {', '.join(PRESETS)}"
        )

    preset = PRESETS[name]
    api_key = os.getenv("LLM_API_KEY") or next(
        (os.getenv(env) for env in preset.key_env if os.getenv(env)),
        "",
    )

    if not api_key:
        raise ConfigurationError(
            f"No API key found for provider {name!r}.\n"
            f"  Get a free key: {preset.signup_url}\n"
            f"  Then set {preset.key_env[0]} in .env"
        )

    return LLMConfig(
        provider=name,
        base_url=os.getenv("LLM_BASE_URL") or preset.base_url,
        model=(
            model
            or os.getenv("LLM_MODEL")
            or os.getenv(f"{name.upper()}_MODEL")
            or preset.model
        ),
        api_key=api_key,
    )

def build_client(config: LLMConfig):
    """Create an OpenAI SDK client for the chosen compatible endpoint."""
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ConfigurationError(
            "The openai package is missing. Run: pip install -r requirements.txt"
        ) from exc

    kwargs: dict[str, Any] = {
        "base_url": config.base_url,
        "api_key": config.api_key,
    }
    if config.provider == "openrouter":
        # OpenRouter attribution headers.
        kwargs["default_headers"] = {
            "HTTP-Referer": "https://localhost/llm-file-assistant",
            "X-Title": "LLM File Assistant",
        }

    return OpenAI(**kwargs)


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

MAX_TOOL_RESULT_CHARS = 12_000

def _shrink_result(result: dict[str, Any]) -> dict[str, Any]:
    """Truncate oversized content before sending it to the model."""
    content = result.get("content")
    if not isinstance(content, str) or len(content) <= MAX_TOOL_RESULT_CHARS:
        return result

    clone = dict(result)
    extra = len(content) - MAX_TOOL_RESULT_CHARS
    clone["content"] = (
        content[:MAX_TOOL_RESULT_CHARS]
        + f"\n\n[truncated {extra} characters by the assistant]"
    )
    clone["truncated"] = True
    return clone

def _result_preview(name: str, result: dict[str, Any]) -> str:
    """Short tool result summary for the terminal."""
    if not result.get("ok"):
        error = result.get("error", {})
        return f"ERROR {error.get('code', 'unknown')}: {error.get('message', '')}"

    if name == "read_file":
        meta = result.get("metadata", {})
        return f"read {meta.get('word_count', '?')} words from {result.get('filepath')}"

    if name == "list_files":
        names = [item.get("name", "?") for item in result.get("files", [])]
        shown = ", ".join(names[:6]) + ("…" if len(names) > 6 else "")
        return f"{result.get('count', 0)} file(s): {shown or '(none)'}"

    if name == "search_in_file":
        return f"{result.get('match_count', 0)} match(es) for {result.get('keyword')!r}"

    if name == "write_file":
        return f"wrote {result.get('bytes_written', 0)} bytes to {result.get('filepath')}"

    return "ok"


class FileAssistant:
    """Holds conversation state and runs the tool loop."""

    def __init__(
        self,
        client: Any,
        model: str,
        workspace: Workspace,
        *,
        max_steps: int = 12,
        temperature: float = 0.0,
        verbose: bool = True,
    ) -> None:
        self.client = client
        self.model = model
        self.workspace = workspace
        self.max_steps = max_steps
        self.temperature = temperature
        self.verbose = verbose

        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    def reset(self) -> None:
        """Clear history except the system prompt."""
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def _chat(self, messages: list[dict[str, Any]]):
        """Call the model and retry transient failures."""
        delay = 2.0
        last_error: Exception | None = None

        for attempt in range(1, 5):
            try:
                return self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=TOOL_SPECS,
                    tool_choice="auto",
                    temperature=self.temperature,
                )
            except Exception as exc:  # noqa: BLE001 - classify then re-raise
                last_error = exc
                status = getattr(exc, "status_code", None)
                name = type(exc).__name__

                retryable = (
                    name
                    in {
                        "RateLimitError",
                        "APIConnectionError",
                        "APITimeoutError",
                        "InternalServerError",
                    }
                    or status == 429
                    or (isinstance(status, int) and status >= 500)
                )

                if not retryable or attempt == 4:
                    raise

                print(
                    f"[retry {attempt}/4] {name}: {exc}. "
                    f"Waiting {delay:.0f}s…",
                    file=sys.stderr,
                )
                time.sleep(delay)
                delay *= 2

        if last_error is not None:
            raise last_error
        raise RuntimeError("LLM request failed without an exception")

    def run(self, query: str) -> str:
        """Run one query until the model returns a final answer."""
        self.messages.append({"role": "user", "content": query})

        for step in range(1, self.max_steps + 1):
            response = self._chat(self.messages)
            message = response.choices[0].message
            tool_calls = getattr(message, "tool_calls", None)

            # Final answer.
            if not tool_calls:
                answer = (message.content or "").strip()
                if not answer:
                    answer = "(The model returned an empty response.)"
                self.messages.append({"role": "assistant", "content": answer})
                return answer

            # Normalise IDs before appending the calls and their results.
            normalised: list[tuple[str, str, str]] = []
            for index, call in enumerate(tool_calls):
                raw_arguments = call.function.arguments or "{}"
                if isinstance(raw_arguments, dict):
                    raw_arguments = json.dumps(raw_arguments)
                call_id = call.id or f"call_{step}_{index}"
                normalised.append((call_id, call.function.name, raw_arguments))

            # Echo the tool request before its results.
            self.messages.append(
                {
                    "role": "assistant",
                    "content": message.content,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": raw_arguments,
                            },
                        }
                        for call_id, name, raw_arguments in normalised
                    ],
                }
            )

            for call_id, name, raw_arguments in normalised:
                try:
                    arguments = json.loads(raw_arguments)
                    parse_error: Exception | None = None
                except (json.JSONDecodeError, TypeError) as exc:
                    arguments = {}
                    parse_error = exc

                if self.verbose:
                    print(f"\n[tool {step}] {name}({raw_arguments})")

                if parse_error is not None:
                    # Return the parse failure as a tool result.
                    result = _tool_error(
                        name,
                        "invalid_json_arguments",
                        f"Could not parse tool arguments: {parse_error}",
                    )
                else:
                    result = execute_tool(name, arguments, self.workspace)

                if self.verbose:
                    print(f"         -> {_result_preview(name, result)}")

                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(
                            _shrink_result(result),
                            ensure_ascii=False,
                        ),
                    }
                )

        note = (
            f"I stopped after {self.max_steps} tool steps without a final "
            "answer. Try a narrower question, or raise --max-steps."
        )
        self.messages.append({"role": "assistant", "content": note})
        return note


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print_providers() -> None:
    print("Available provider presets:\n")
    for name, preset in PRESETS.items():
        key = "/".join(preset.key_env)
        print(f"  {name:<12} model={preset.model}")
        print(f"  {'':<12} key={key}  {preset.signup_url}\n")

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ask an LLM questions about files in this workspace.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            '  python llm_file_assistant.py "Read all resumes in sample_data/resumes"\n'
            '  python llm_file_assistant.py "Find resumes mentioning Python experience"\n'
            '  python llm_file_assistant.py "Create a summary file for '
            'sample_data/resumes/resume_john_doe.pdf"\n'
            "  python llm_file_assistant.py --interactive\n"
        ),
    )
    parser.add_argument("query", nargs="*", help="Question to ask (quote it).")
    parser.add_argument(
        "--provider",
        choices=sorted(PRESETS),
        help="LLM provider preset.",
    )
    parser.add_argument("--model", help="Override the model name.")
    parser.add_argument(
        "--root",
        default=os.getenv("WORKSPACE_ROOT") or str(PROJECT_ROOT),
        help="Workspace directory (default: project root).",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Start a multi-turn chat.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=12,
        help="Maximum model turns per question.",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.0,
        help="Sampling temperature (default 0).",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Hide the tool-call trace.",
    )
    parser.add_argument(
        "--list-providers",
        action="store_true",
        help="Show provider presets and exit.",
    )
    return parser

def _interactive_loop(ask: Callable[[str], str], reset: Callable[[], None]) -> None:
    print("Type a question, /reset to clear history, or /exit to quit.")
    while True:
        try:
            line = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if not line:
            continue

        if line.lower() in {"/exit", "exit", "quit"}:
            return

        if line.lower() == "/reset":
            reset()
            print("History cleared.")
            continue

        try:
            answer = ask(line)
        except Exception as exc:  # noqa: BLE001 - keep the session alive
            print(
                f"\nRequest failed: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            status = getattr(exc, "status_code", None)
            if status in (401, 403):
                print("Check your API key and provider settings.", file=sys.stderr)
            elif status == 402:
                print("Check your provider credit balance.", file=sys.stderr)
            elif status == 429:
                print("Rate limited. Wait a moment and try again.", file=sys.stderr)
            continue

        print(f"\nassistant> {answer}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_providers:
        _print_providers()
        return 0

    root_path = Path(args.root).expanduser()
    if not root_path.is_absolute():
        root_path = PROJECT_ROOT / root_path
    workspace = Workspace(root_path)

    if not workspace.root.exists():
        print(f"Workspace does not exist: {workspace.root}", file=sys.stderr)
        return 2
    if not workspace.root.is_dir():
        print(f"Workspace is not a directory: {workspace.root}", file=sys.stderr)
        return 2

    query = " ".join(args.query).strip()
    if not query and not args.interactive:
        parser.print_help()
        return 1

    try:
        config = resolve_config(args.provider, args.model)
        client = build_client(config)
    except ConfigurationError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    assistant = FileAssistant(
        client,
        config.model,
        workspace,
        max_steps=args.max_steps,
        temperature=args.temperature,
        verbose=not args.quiet,
    )

    print(
        f"provider={config.provider} model={config.model} "
        f"workspace={workspace.root}",
        file=sys.stderr,
    )

    if args.interactive:
        _interactive_loop(assistant.run, assistant.reset)
        return 0

    try:
        answer = assistant.run(query)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(
            f"\nLLM request failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        status = getattr(exc, "status_code", None)
        if status in (401, 403):
            print("Check that your API key is valid and loaded.", file=sys.stderr)
        elif status == 402:
            print("Your provider credit balance may be empty.", file=sys.stderr)
        elif status == 429:
            print("Rate limited. Wait a moment or switch providers.", file=sys.stderr)
        return 1

    print(f"\n=== Answer ===\n{answer}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())