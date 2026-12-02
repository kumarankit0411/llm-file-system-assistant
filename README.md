# LLM File-System Assistant

An OpenAI-compatible LLM assistant that can inspect, search, read, and write
files inside a sandboxed project folder.

The project has two layers:

- **Tool layer:** four filesystem tools in `fs_tools.py`
- **Agent layer:** an LLM loop in `llm_file_assistant.py` that calls those tools
  across multiple turns

---

## Demo

> **Demo video:** https://www.loom.com/share/73d189fb39a846ec9c6414aaf3707316

---

## Features

- Reads **PDF, DOCX, TXT, MD, CSV, JSON, and log** files
- Lists directories with optional extension filtering and recursion
- Writes UTF-8 files atomically and creates missing parent directories
- Searches case-insensitively with line numbers and context snippets
- Lets the model chain multiple tool calls until it can answer
- Blocks paths that resolve outside the workspace
- Retries transient `429` and `5xx` failures with exponential backoff
- Sends tool errors back to the model instead of crashing
- Truncates oversized tool results before they reach the context window
- Includes an offline test suite with a scripted fake LLM client

---

## How it works

```text
User question
     |
     v
FileAssistant.run()
     |
     v
+--------------------------+
| Send full transcript     |<---------------------------+
| to the LLM               |                            |
+--------------------------+                            |
     |                                                  |
     v                                                  |
LLM returns an assistant message                        |
     |                                                  |
     v                                                  |
Does it contain tool_calls?                             |
     |                                                  |
     +---- no ---> final natural-language answer        |
     |                                                  |
     +---- yes                                           |
            |                                           |
            v                                           |
Append the assistant message with tool_calls            |
            |                                           |
            v                                           |
For each call: execute_tool()                           |
            |                                           |
            v                                           |
        fs_tools.py                                     |
            |                                           |
            v                                           |
Append one tool message per call                        |
with the matching tool_call_id                          |
            |                                           |
            +-------------------------------------------+
```

The assistant keeps the full conversation transcript. For every tool call it:

1. Appends the assistant message containing `tool_calls`
2. Executes each requested tool
3. Appends one `tool` message per call with the matching `tool_call_id`
4. Sends the transcript back to the model
5. Repeats until the model returns a final answer or `max_steps` is reached

That ordering is required by OpenAI-compatible APIs.

---

## Project structure

```text
llm-file-system-assistant/
├── fs_tools.py                    # The four filesystem tools
├── llm_file_assistant.py          # Sandbox, schemas, agent loop, CLI
├── requirements.txt               # Runtime dependencies
├── requirements-dev.txt           # Adds pytest and reportlab
├── scripts/
│   └── generate_resumes.py        # Creates the sample resumes
├── sample_data/
│   ├── resumes/                   # Six PDF/DOCX/TXT sample resumes
│   └── summaries/                 # Generated summaries
├── tests/
│   ├── test_fs_tools.py           # Offline tool tests
│   └── test_agent_loop.py         # Offline agent-loop tests
├── .env.example
├── .gitignore
└── README.md
```

---

## Requirements

- Python **3.10+** (3.12 recommended)
- An API key for one supported provider
- No paid OpenAI key is required if you use OpenRouter credits

Runtime dependencies:

- `openai`
- `pypdf`
- `python-docx`
- `python-dotenv`

Development dependencies add:

- `pytest`
- `reportlab` (only needed to regenerate the PDF resumes)

---

## Setup

### 1. Create a virtual environment

macOS / Linux:

```bash
cd llm-file-system-assistant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Windows PowerShell:

```powershell
cd llm-file-system-assistant
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

### 2. Install dependencies

For normal use:

```bash
pip install -r requirements.txt
```

For tests and regenerating the sample resumes:

```bash
pip install -r requirements-dev.txt
```

### 3. Configure the provider

```bash
cp .env.example .env
```

Edit `.env` and add your own key:

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=your_key_here
LLM_MODEL=openai/gpt-4o-mini
```

Do **not** commit `.env`.

### 4. Optional: regenerate the sample resumes

The six resumes are already included, so this is optional:

```bash
python scripts/generate_resumes.py
```

### 5. Run the tests

```bash
python -m pytest -q
```

Expected result:

```text
35 passed
```

The tests are offline. They use `tmp_path` and a fake chat client, so no API
key or network access is required.

---

## Configuration

| Variable | Required | Description |
|---|---|---|
| `LLM_PROVIDER` | Yes | `openrouter`, `openai`, `groq`, or `gemini` |
| `OPENROUTER_API_KEY` | For OpenRouter | OpenRouter key |
| `OPENAI_API_KEY` | For OpenAI | OpenAI key |
| `GROQ_API_KEY` | For Groq | Groq key |
| `GEMINI_API_KEY` | For Gemini | Google AI Studio key |
| `LLM_MODEL` | Recommended | Exact model ID, e.g. `openai/gpt-4o-mini` |
| `LLM_BASE_URL` | No | Overrides the provider preset endpoint |
| `LLM_API_KEY` | No | One key variable that wins over provider-specific keys |
| `WORKSPACE_ROOT` | No | Default workspace directory; defaults to this project |

Show the built-in presets:

```bash
python llm_file_assistant.py --list-providers
```

The exact model slug matters:

- OpenRouter: `openai/gpt-4o-mini`
- OpenAI direct: `gpt-4o-mini`

Using the wrong combination returns a `404`.

---

## Usage

### Read every resume

```bash
python llm_file_assistant.py "Read all resumes in sample_data/resumes and give me a one-line summary of each."
```

The assistant first calls `list_files` without an extension filter. It should
find all six files across PDF, DOCX, and TXT.

### Find resumes mentioning a skill

```bash
python llm_file_assistant.py "Find resumes mentioning Python experience"
```

The assistant calls `list_files`, then `search_in_file` for each resume, and
answers based on the matches.

### Create a summary file

```bash
python llm_file_assistant.py "Create a summary file for sample_data/resumes/resume_john_doe.pdf"
```

Verify the output:

```bash
cat sample_data/summaries/resume_john_doe_summary.md
```

### Multi-turn interactive mode

```bash
python llm_file_assistant.py --interactive
```

Example session:

```text
you> Which resumes mention AWS?
assistant> John Doe, Marcus Lee, and Sofia Ivanova mention AWS.

you> Which of those also mention Kubernetes?
assistant> John Doe and Sofia Ivanova mention Kubernetes.
```

Commands inside interactive mode:

- `/reset` clears conversation history
- `/exit` or `quit` leaves the session

### Hide the tool trace

```bash
python llm_file_assistant.py --quiet "Which resumes mention Python?"
```

### Available CLI options

```text
--provider NAME       Choose openrouter, openai, groq, or gemini
--model NAME          Override LLM_MODEL
--root PATH           Set the workspace directory
--interactive         Start a multi-turn chat
--max-steps N         Maximum model turns per question (default 12)
--temperature F       Sampling temperature (default 0)
--quiet               Hide the tool-call trace
--list-providers      Show provider presets and exit
```

---

## Tool API

### `read_file(filepath: str) -> dict`

Extracts text from PDF, DOCX, TXT, MD, CSV, JSON, or log files.

```python
from fs_tools import read_file

result = read_file("sample_data/resumes/resume_john_doe.pdf")
print(result["ok"])
print(result["content"][:200])
print(result["metadata"]["word_count"])
```

Success envelope:

```json
{
  "ok": true,
  "tool": "read_file",
  "filepath": "...",
  "content": "...",
  "metadata": {
    "format": "pdf",
    "pages": 1,
    "word_count": 120
  }
}
```

Failure envelope:

```json
{
  "ok": false,
  "tool": "read_file",
  "error": {
    "code": "file_not_found",
    "message": "No file at '...'"
  }
}
```

### `list_files(directory: str, extension: str = None, *, recursive: bool = False) -> list`

Returns a list of file metadata dictionaries. A missing directory produces
`[]`.

```python
from fs_tools import list_files

files = list_files("sample_data/resumes", extension="pdf")
for item in files:
    print(item["name"], item["size_bytes"])
```

The LLM wrapper validates the directory and converts a missing directory into a
`directory_not_found` error envelope.

### `write_file(filepath: str, content: str) -> dict`

Writes UTF-8 text, creates missing parent directories, and replaces existing
files atomically.

```python
from fs_tools import write_file

result = write_file(
    "sample_data/summaries/example.md",
    "# Example\n\nCreated by the assistant.\n",
)
print(result["bytes_written"])
```

### `search_in_file(filepath: str, keyword: str, *, context_chars: int = 80, max_matches: int = 20) -> dict`

Case-insensitive literal search. Returns line numbers, columns, and context.

```python
from fs_tools import search_in_file

result = search_in_file(
    "sample_data/resumes/resume_john_doe.pdf",
    "Python",
    context_chars=60,
)
print(result["match_count"])
for match in result["matches"]:
    print(match["line"], match["context"])
```

Special characters are escaped, so searching for `C++` does not behave like a
regular expression.

---

## Safety design

- **Workspace sandbox:** every model-supplied path is resolved and checked with
  `Path.relative_to()`. Symlinks are followed before the check.
- **Read limit:** files larger than 15 MB are rejected.
- **Atomic writes:** content goes to a temporary file in the same directory,
  is flushed and fsynced, then moved over the destination with `os.replace()`.
- **Error envelopes:** tools return `{"ok": false, "error": {...}}` instead of
  raising into the agent loop.
- **Context protection:** tool results larger than 12,000 characters are
  truncated and marked with `"truncated": true`.
- **No shell execution:** the assistant can read, list, search, and write only.
  It cannot delete or rename files.
- **Retry policy:** `429`, `5xx`, and connection failures are retried. `401`,
  `402`, and `404` are not retried because waiting will not fix them.

---

## Testing

Run:

```bash
python -m pytest -q
```

The suite covers:

- TXT, PDF, and DOCX extraction
- Missing files, directories, and unsupported formats
- Extension normalization and recursive listing
- Parent-directory creation and overwrite behavior
- Case-insensitive literal search and match truncation
- Tool-call transcript ordering
- Multiple tool calls in one turn
- Invalid JSON arguments
- Sandbox escape attempts
- `max_steps` loop protection
- Retry behavior for `429`
- No retry for `401`
- Large tool-result truncation

The agent-loop tests use a fake client, so they never call a real provider.

---

## Google Colab

Colab credits are compute credits, not LLM API credits. You still need a
provider key. Store it in **Colab Secrets**, not in a notebook cell.

```python
from google.colab import userdata
import os

os.environ["LLM_PROVIDER"] = "openrouter"
os.environ["OPENROUTER_API_KEY"] = userdata.get("OPENROUTER_API_KEY")
os.environ["LLM_MODEL"] = "openai/gpt-4o-mini"

%cd /content/llm-file-system-assistant
!pip install -q -r requirements-dev.txt
!python -m pytest -q
!python llm_file_assistant.py "Find resumes mentioning Python experience"
```

`load_dotenv()` does not overwrite existing environment variables, so values
set in the notebook take precedence over `.env`.

Colab resets its filesystem when the runtime disconnects. Keep the project in
Google Drive or re-clone it for each new session.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `404 model not found` | Wrong model slug | OpenRouter uses `openai/gpt-4o-mini`; OpenAI direct uses `gpt-4o-mini` |
| `401 Unauthorized` | Missing or invalid key | Check the key in `.env` and the selected provider |
| `402 Insufficient credits` | Empty provider balance | Add credits or switch providers |
| `429 Rate limited` | Provider throttling | Wait and retry; the client backs off automatically |
| Only PDFs are read | Model added an `extension` filter | The system prompt discourages this; try a stronger model if it persists |
| `No API key found` | `.env` missing or not filled in | Run `cp .env.example .env` and add a key |
| `ModuleNotFoundError` | Virtualenv not activated | Activate `.venv` and reinstall dependencies |
| Empty final answer | Model returned no content | Re-run with a narrower question or a stronger model |
| Summary file missing | Model saved a different path | Check the tool trace for the actual `write_file` path |

---

## Limitations

- Scanned/image-only PDFs need OCR; `pypdf` extracts selectable text only.
- `write_file` writes UTF-8 text, not binary documents.
- The assistant does not delete or rename files.
- Model quality varies by provider. Tool-calling behavior can differ, especially
  with small free models.
- Provider model IDs change over time. Update `LLM_MODEL` if a preset disappears.

---

## Deliverables checklist

- [x] `fs_tools.py` with all four required functions
- [x] `llm_file_assistant.py` with tool calling and a sandbox
- [x] Six sample resumes in PDF, DOCX, and TXT
- [x] `requirements.txt`
- [x] Offline tests
- [x] `README.md`
- [x] `.env.example`
- [x] `.gitignore`
- [ ] Record and link the 2–3 minute demo video
