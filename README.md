# QtPy AI Sidecar

An independent, local-first assistant panel for desktop applications with MCP servers. Run it as a separate companion window or embed it in a QtPy application. This is the initial 0.1 developer version, extracted conceptually from the PyFigures experiment without importing or changing PyFigures source.

## Install and start

Requires Python 3.10+ and a supported Qt binding. The simplest installation selects PyQt6:

```sh
python -m pip install -e ".[qt]"
python -m qtpy_ai_sidecar
```

If your host already uses PySide6/PyQt, install without the `qt` extra and use its binding. Do not mix Qt bindings in one process. Installing Python dependencies may require network access; no model/runtime is downloaded merely by importing or launching the package.

In the standalone window:

- **Model button** (and the model line under the title, which says what runs now, e.g. "Model: On this computer · Qwen3.8-27B-Q4_K_M" or "Model: Online · Mistral AI API · mistral-large-4"): asks first where the assistant runs, then opens only that choice's window: **On this computer** (the local model window below), **LM Studio's or Ollama's server** when one runs on this computer (found on ports 1234 and 11434, listed with its loaded model; fills in a compatible connection), **Online service** (the provider window below, without the local entry) or, when the application offers it (PyFigures), **Another AI app**: its MCP server window, to let Mistral Vibe, Hermes Agent, Claude Desktop, LM Studio, Codex... use the application; the chat then posts a prompt to paste into that app (also copied, with a **Copy the prompt** button, and a **Close the chat** button: the other app does not need the panel, the window stays shared) and the model line gets a second line, "🔌 Ready for another AI app", then "🔌 Another AI app is using this figure through MCP (… min ago)" while it works. Switching between local and online keeps each side's context and output settings. A local model's conversation is compressed by itself at 60% of its context; online models are not limited by the chat. The llama-server the sidecar starts stops with the application (on Windows even when it is killed).
- **Copy a message:** every bubble has a small copy icon at its top right; copying (the icon, or **Copy the prompt**) shows a check mark / "✓ Copied" for a moment and makes the copied text blink (`widgets.copy_with_feedback`).
- **Local model window:** **Set up automatically** finds a model and a llama-server already on this computer and uses them, else downloads the recommended model (Q4_K_M, with its vision projector; on a 12 to 19 GB NVIDIA card Bonsai 2.5 27B, a ternary model whose tested Q2_0 file is 7 GB) and the official llama.cpp build: CUDA on an NVIDIA card (Windows and Linux x64, about 800 MB with its CUDA libraries; Qwen4 35B-A3B read a 29k-token prompt 29% faster than with Vulkan and loaded in half the time), falling back to Vulkan (about 40 MB) if it does not start; Vulkan for other cards; Metal on a Mac. The build list in **Advanced options** offers vulkan, cuda and cpu. It looks in the sidecar's downloads, LM Studio (`~/.lmstudio/models`, `~/.cache/lm-studio/models` and the folder set in LM Studio's settings), Ollama (`OLLAMA_MODELS`, `~/.ollama/models`, and `/usr/share/ollama/.ollama/models` on Linux) and the Hugging Face cache (`HF_HUB_CACHE`, `HF_HOME`, `~/.cache/huggingface/hub`), on Windows, macOS and Linux. llama-server is taken from LM Studio's backends, PATH, Homebrew or `/usr/bin`, preferring CUDA on an NVIDIA card, then Vulkan, Metal on a Mac, and the newest build. A build too old for the model (one that does not know its architecture or tokenizer, read from the GGUF header and looked up in the build's llama library) is skipped, and a newer official build is offered for download instead; a model that stops loading for that reason says so. The recommended model follows the graphics memory (nvidia-smi) and system memory or, on Apple Silicon, the unified memory: Qwen4 35B-A3B from about 20 GB of graphics memory with 32 GB of system memory (42 GB of unified memory on a Mac; 37 GB download, 48 of 50 in the PyFigures file-MCP benchmark like the 27B, faster per request), Qwen3.8 27B from about 20 GB, both run with a 64k context, Qwen3.5 9B from 8 GB, else Qwen3.5 4B. The local model starts loading when the chat panel is shown (and when a local model is chosen), not at the first message: a large model takes about a minute to load (Qwen4 35B-A3B: 40–75 s), done while the request is typed; a message sent before it is ready waits for that same load. A model larger than the graphics memory is fitted by llama.cpp itself (`--fit`, used when the build has it: `-ngl` is then left out), which keeps part of it in the system memory. **Or use a model already on this computer** lists every model found (size, where) with a **Use** button. The first message sent in local mode with nothing set up does the same: it uses what it finds, else offers to download it once or to choose an online service. **Advanced options** keep the manual tools: search Hugging Face, list GGUF sizes, download a chosen single-file quantization, choose existing files, check official llama.cpp builds and optionally install one.
- **One model for all applications (Windows):** the first application that needs the local model starts llama-server with 4 slots and one shared memory pool; another application with the same model and settings uses that server instead of loading a second copy (Bonsai 2.5 27B, two apps: 13 GB instead of 24 GB, both conversations kept in memory, answering together in 1.9 s instead of 3.3 s). More than 4 requests at once wait for a free slot. The server stops when the last application using it closes its chat or quits, even after a crash. The pool is at least 64k tokens whatever the first application asks, so the opening order does not matter; an application with a larger context uses the pool (its conversation is compressed sooner) rather than loading a second copy. Different model or llama.cpp settings get their own server as before; `runtime["share"] = False` turns sharing off.
- **Online service window:** choose OpenAI, Claude, OpenRouter, Groq, or a custom compatible API. An LM Studio endpoint belongs in the custom API mode; the sidecar does not control its hardware. **OpenRouter** fills in `openrouter/free`: OpenRouter's free-models router, which sends each request to a free model that can handle it (images and tool calls included; 200k context). A fixed free model also works, such as `nvidia/nemotron-3.5-super-vl:free` (1M-token context, reads images; raise **Context tokens** in the gear dialog to use it). Some free models, such as `thinkingmachines/inkling:free`, are refused to apps not on OpenRouter's approved list; the chat says so. With **Model vision** on Automatic, OpenRouter's model list decides whether a model gets the previews. Free models are limited in requests per minute and per day (each chat message makes one request per tool step); credit on the account raises the daily quota. Free tiers that fit a chat with an application's tools (from the Free-LLM directory, November 2026; free offers change): **IteraCompute** (`qwen/qwen3.8-27b`, 30M tokens a month; slow in our tests, 30–120 s per step, so `openrouter/free` is the recommended free choice) and **NVIDIA NIM** (`nvidia/nemotron-3.5-super-vl-120b-a12b`, reads images). Each fills in its address and a model; **List models…** asks the provider which models your key can use. **Groq** (`qwen/qwen3.8-27b` filled in, 131k context, reads images) needs its paid tier: the free tier allows 7,000 input tokens per minute, less than one message with an application's tools. **Mistral AI API** fills in `mistral-large-4` (Mistral Large 4: 1M-token context, reads images; paid, with your own or your employer's key; `mistral-large-latest` still meant Large 3 in November 2026). The same key also reaches the Z.ai GLM models Mistral serves (`zai-glm-latest`, text only; `zai-glm-5-3-flash` reads images): **List models…** shows the chat models that call tools and marks those that read images. With **Model vision** on Automatic, Mistral's model list decides whether the model gets the previews. **Model vision** (eye button in the message box, or the gear dialog) has four choices: *Automatic* (real images for a model that reads them, else text), *Real images* (preview pixels go to the model, and to its provider when online), *Text descriptions only* (no image is ever sent; the tools' measured descriptions still are) and *Off* (previews are shown to the human only; their descriptions are withheld too, and the application's MCP server is told through `QTPY_AI_SIDECAR_VISION=none`). A saved `"vision": "off"` from earlier versions reads as *Text descriptions only*, which is what it did. Keys are pasted once and kept in the OS vault. With every provider, Claude included, a connection that cannot be opened and a brief server outage (HTTP 500, 502, 503, 504, Claude's 529 "overloaded") are retried after 2, 4, 8, 16 and 30 s. A short rate limit (HTTP 429) is waited out and retried up to three times; an account quota (tokens per minute, requests per day) is explained in plain words instead.
- **Your own providers:** in the plug dialog, **Add provider…** adds any other OpenAI-compatible API (a name, its address, the model to fill in, its thinking capability and, optionally, how its keys begin, so a key pasted under the wrong provider is refused). It is offered next time in every application using the sidecar (`providers.json` in the sidecar's user data folder); **Edit…** and **Remove** change it. Its key goes in the OS vault like the others. The dialog also remembers the last model used with each provider.
- **Model picker** (in the message box, beside the eye and brain buttons): switch between the models of the current connection, e.g. from `mistral-large-4` to `zai-glm-latest` on the same Mistral key. The provider's list is fetched in the background once the key is known, one entry per model (aliases merged); in the open list an eye marks the models that read images, a brain those that think before answering, and each entry's tooltip gives its context window. The closed picker shows the name only: the **eye button** beside it shows what the current model gets (an eye: real images; a page: text descriptions; a crossed eye: nothing visual) and its menu holds the four **Model vision** choices; the **brain button** is purple when the model thinks (grey when it does not, or thinking is off) and its menu holds **Thinking** (Default, On, Off) and **Strength** (Default, Low, Medium, High). Their tooltips say what the model does and what is chosen. The conversation goes on with the new model. Below the message box, **Context** is the estimated use (characters ÷ 3) of the **Context tokens** setting in the gear dialog, not a figure from the provider; when the provider gives the model's own window (Mistral, OpenRouter) it is shown beside it, with a warning when it is smaller than the setting. A green key means the connection's API key is stored; a red key and "(no API key)" mean it must be added first. Clicking the key changes it (**Change API key…**, or **Add API key…**; the key goes to the OS vault, and a key that plainly belongs to another provider is refused) or deletes the stored one, without opening the plug dialog. A key read from an environment variable (`api_key_env`) is changed there instead. Hidden for sidecar-managed local models (chosen in the Model Library).
- **Model line** (under the title): what runs now; click it to open the Model window.
- **Prompt cache:** each request starts exactly as the one before it (the host's per-turn notes go after what was already sent, never into the system prompt), so the provider reads the earlier conversation from its cache instead of again: much faster with a local model (llama.cpp), and cheaper with paid APIs (cached input costs about a tenth). Mistral and OpenAI also get a `prompt_cache_key` (a hash of the conversation's first messages, nothing of its text); Claude, directly or through OpenRouter, and Gemini through OpenRouter get the cache marks they need. "last reply: … tokens sent (… from the cache)" below the message box shows it working. For Claude and OpenAI models, rules shouted in an application's instructions (MUST, NEVER, IMPORTANT) are sent in normal case, which these models follow better; all-capitals headings stay whole, Mistral and local models get the prompt unchanged, and `QTPY_AI_SIDECAR_SOFTEN=0` turns it off.
- **Tools icon:** import an application's MCP JSON configuration, or export the one in use as a standard `{"mcpServers": …}` file for another MCP client or computer. Credential fields must use environment references rather than secret literals, so an exported file holds no secret.
- **Gear icon:** context and output limits, supported thinking settings, CPU threads, GPU layers and **Force CPU**. Hardware settings apply only to the managed local runtime. **Maximum time for a closing answer** (60 s by default): when a turn stalls, the model is asked for a short text answer saying what was done; reasoning models need 30–60 s for it. A turn that keeps looking (previews, reads) without changing anything is told after 4 looks to act on its best estimate or ask one question, and after 8 it answers with what it found and that question; a stopped turn's message says why it stopped (no answer in time, an empty answer…).
- **Compress:** summarize older dialogue while retaining the latest ten dialogue messages exactly. The complete local log remains. `/compact` works too.
- **Your responsibility (asked once):** before the first message the user accepts that they are responsible for what they ask and for everything the chat does and sends on their behalf, even without typing it themselves (tool results, descriptions and previews), that models make mistakes and results must be checked, and that the software comes "as is", its authors accepting no liability. The first message to an online provider asks again, saying what leaves the computer and that sharing it must be allowed by the provider's terms and the user's institution. Declined, nothing is sent and the text stays in the box. The acceptance is kept per application in `accepted_terms.json` (local, online).
- **Chat layout:** speech bubbles by default. `"chat_layout": "compact"` in the application's configuration (or `QTPY_AI_SIDECAR_CHAT_LAYOUT=compact`, which wins over it) shows denser messages: no header line, two letters beside each message instead (**Me** on the left for yours, the application's first two letters on the right for the model's), a small indent telling questions from answers, the copy icon on the other side.
- **Links in answers:** a click opens an http(s) link in the default browser; a right-click offers **Open link in your browser** above Qt's own copy entries. Other links (`file:`, programs) are never opened.
- **Colours:** the panel follows the host application's palette (light or dark, `batoolset.theme` in the author's applications) and changes with it. The standalone window uses `batoolset.window_fixes` when `batoolset-gui` is installed (its own taskbar icon, a title bar in the theme's colours, the right scale after moving to a screen with other scaling).
- **Closing the chat frees the graphics memory:** `dock.free_model()` (called by the host when the chat is closed) stops the local model (a load in progress too); showing the panel loads it again, and the conversation stays.
- **Text from outside (compose inbox):** another program, such as a coding agent reminding you of your last question, can put text in the message box (see *Compose inbox* below). It is not sent: a note above the box says where it came from, and you press Send, unless you let outside programs send messages for this session (Tools menu); `--watch` then follows the conversation.
- **Export icon:** save readable Markdown and structured events together as a ZIP, with the pictures the chat showed (canvas snapshots, before/after previews) in `images/` and a screenshot of the window in `screenshots/`, linked from the Markdown. Attach it to bug reports.

Enter sends; Shift+Enter inserts a newline. Current numbered/bulleted clarification choices can be clicked into the composer. A host whose answers are lists of findings rather than options turns that off with `list_choices: false` (litsearch does); the user can change it in the gear dialog (**Turn listed options into follow-up buttons**), and options written inside the question itself (`**this** or **that**?`) stay clickable either way. **Bold** words in an answer can be clicked too: they go into the composer, ready to send or edit. Under the composer, a notice reminds that models make mistakes (hosts word it with `notice`); with an online provider a second line says explicitly that the messages, the content the chat reads and any images are sent outside this computer, to that provider (hosts word it with `remote_notice`, `{provider}` and `{host}` filled in). It is never shown for a model on this computer. Status, elapsed time, generation activity and context usage are below the composer. Context estimates are explicitly marked approximate; server-reported usage is shown when available. Loading/compression use an indeterminate progress bar; downloads display byte progress when size is known.

## Connect an application's MCP server

Supply a JSON configuration with `--config path/to/application.json`. Both stdio and streamable HTTP are supported; configured stdio commands are launched as child processes. Configure only servers you trust.

```json
{
  "application": "My application",
  "context_tokens": 16384,
  "output_tokens": 4096,
  "mcpServers": {
    "application": {
      "command": "python",
      "args": ["/absolute/path/to/application_mcp.py"]
    }
  }
}
```

An HTTP server uses `{"url":"http://127.0.0.1:8765/mcp"}` instead. MCP header/env values can reference environment variables (`${NAME}`; Windows also accepts `%NAME%`). Do not put secret literals in an application config. The model API key is handled separately by the vault UI.

`examples/demo.json` connects a small persistent demo document, independent of PyFigures. Run from the repository root, or replace its command/argument paths with absolute paths. A model capable of structured tool calling is required. Small MCP surfaces (at most 24 tools; `QTPY_AI_SIDECAR_MAX_DIRECT_TOOLS` changes the limit) are passed directly; large surfaces use paginated discovery, keeping all schemas out of the prompt until needed. Existing category-based servers therefore keep their efficient small surface.

## Embed in a Qt host

```python
from qtpy.QtCore import Qt
from qtpy_ai_sidecar import create_dock
from qtpy_ai_sidecar.config import Config

dock = create_dock(main_window, Config.load("application.json"))
main_window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
app.aboutToQuit.connect(dock.shutdown)
```

The host owns QApplication. Call `shutdown()` during application shutdown. Host-adapter methods run in the worker and must marshal native GUI work to the application's Qt thread. MCP normally performs that dispatch on the application side.

## Host features and PyFigures

The generic core does not pretend that arbitrary applications support transactions. An optional `HostAdapter` supplies fresh selection/state, per-message checkpoints, preview isolation and action controls. Only controls actually returned by the adapter are shown. The included `PyFiguresAdapter` connects to the existing prototype's authenticated loopback bridge without importing PyFigures. It supplies guarded message Undo/Redo, draft Apply/Discard, and a before/after slider where the host provides images.

For PyFigures, run the existing prototype GUI and connect this config (fill paths for your computer):

```json
{
  "application": "PyFigures",
  "adapter": {"type":"pyfigures", "descriptor":"/path/to/chatGPT_validation/live_mcp_gui/runtime/connection.json"},
  "mcpServers": {"pyfigures": {
    "command":"python",
    "args":["-B", "/path/to/chatGPT_validation/live_mcp_gui/live_mcp.py"],
    "env":{"PYFIGURES_MCP_SURFACE":"categories"}
  }}
}
```

The PyFigures prototype must be restarted to pick up its recent redo fixes. Use only one assistant to edit that document at a time. Original application source is unaffected. The adapter relies on the prototype bridge API; it is not yet an integration with a released PyFigures API.

Readability checks and PyFigures-specific editing policies remain in the original prototype/server for now; they are not universal features silently imposed on other applications. Interrupted tool transport marks the outcome uncertain and blocks subsequent requests until the human inspects and acknowledges. The core does not automatically replay work or promise arbitrary selective undo. Tool-step and output limits stop further submission and report completed edits may remain.

## Procedures: a chat's edits, saved and run again

The **Procedures** button of the chat panel (list icon) works for any connected application:

- **Replay a chat (turn by turn)…** plays a chat log or debug zip back in the chat panel: *Next turn* shows the request, runs the edits the model made then (*Apply the edits*; reads, failed calls and undone replies are not run), lists every call with what it gave then and now, and shows the model's answer then. *Play all* plays the rest. The model is not called. With **Ask the model again (live)** each recorded request is instead sent to the model in use (API calls; start from the same document): after each reply the edits it made are compared with the recorded ones (*same edits*, *same operations, other arguments*, *different edits*, *no edit now*), with the calls, the time and the answer then; a Markdown + JSON report lands in `chats/replays/`. Run it after changing an application's MCP tools or documentation, or with another model, to see whether the answers improve and stay consistent. A **setup turn** (a `user` event with `"setup": true`, shown with ⚙) puts the document in a known state: its recorded calls always run, in the live mode too, and the model is not asked. A chat assembled from many chats uses one before each of them, to rebuild the document that chat started from.
- **Save this chat as a procedure…** keeps the MCP calls that changed the application, in order, as a JSON file (next to the document when the application's state names one). Left out: reads and searches, failed calls, a reply undone with its Undo button, an edit the chat undid itself (a redo puts it back).
- **Run a procedure…** runs every step on the application as it is now, through its MCP servers, without the model; it stops at the first failed step.
- **Make a demo video from a chat…** (when the application can film a chat: its adapter's `make_demo_video(dock, chat)`, PyFigures does) makes an MP4 / GIF of part of a past chat without calling the model: choose the first and last request, the pacing and the format; the application films its window off-screen with the requests typed in the chat panel, the recorded edits run again one by one and the recorded answers shown as they appeared. In PyFigures: `python -m pyfigures.assistant.chat_video`.
- **Step through a chat or procedure…** lists the calls of a chat log, a debug-export zip or a procedure, with what each gave in the chat (*Then*) and now (*Now*); edit a call's arguments before running it, run up to a step, or save the steps as a procedure. A tool for debugging an application's MCP tools.

An application adapter may implement `procedure_role(name, arguments)` (edit, read, undo, redo or skip) and `describe_call(name, arguments)`; without them, names starting with get_/list_/inspect_/find_… read. Paths under the document's folder become `{folder}` / `{name}`, filled with the document a procedure runs on. Module: `qtpy_ai_sidecar.procedures` (no Qt). The file format:

```json
{"procedure": 1, "application": "PyFigures",
 "steps": [{"request": "rotate all by 25", "call": "use_pyfigures_tool", "arguments": {}}]}
```

## litsearch

[litsearch](https://github.com/baigouy/litsearch) (literature search over a local PDF index, PubMed, bioRxiv and arXiv) docks this panel in its own window: install both packages in one environment (`pip install -e path/to/qtpy_ai_sidecar -e "path/to/litsearch[gui,sidecar]"`), run `python -m litsearch.gui` and choose **View > Chat assistant** (Ctrl+Shift+A, or the button beside the tabs). The entry is absent when this package is not installed.

It follows the PyFigures pattern: the GUI serves an authenticated loopback bridge (a fresh token in a descriptor file readable by the user only, removed on exit), litsearch's MCP server (`python -m litsearch.sidecar.mcp_server`) forwards each tool call to it, and `LitsearchAdapter` (`adapters/litsearch.py`) reads the window's current state before every message, so "what did I find?" is answered without a tool step. `adapters/docking.py` docks the panel as for PyFigures. The tools act on the live window, whose labels they share: L1, L2… for local hits, P1, P2… for external articles.

| Tool | Changes |
|---|---|
| `inspect_litsearch`, `read_paper`, `show_figure`, `get_evidence`, `list_watches` | nothing (read-only) |
| `search_local`, `search_external`, `show_paper`, `set_summary` | what the window shows (results, selection, summary) |
| `manage_watch` (save / run / delete), `export_results`, `library` (list / index / remove / download / open) | files: a watch's settings, its state and report; an HTML report or BibTeX/RIS bibliography; the PDF index and downloaded PDFs (`library` with `action="list"` is read-only) |

Twenty-two tools, one per task, passed to the model directly (up to 24 are; more go behind a search step). litsearch has no undo, so no Undo/Redo controls are shown; `manage_watch` runs and `library` indexing start background jobs that the state reports when they finish. The provider and model are this panel's own connection settings for "litsearch" (first-run preset: Mistral AI API, `mistral-large-4`); keys stay in the OS vault, and litsearch's NCBI key stays in litsearch's own settings, never in the chat. The standalone window can also connect to a running litsearch with `{"adapter": {"type": "litsearch", "descriptor": "~/.litsearch/sidecar/connection.json"}}` and the same MCP server in its config.

## DudeMail

DudeMail (a desktop mail client) docks this panel the same way: with both packages and `mcp` installed in one environment, **View > Chat assistant** (Ctrl+Shift+A) appears; without them the entry is absent and DudeMail works as before. Mail is private, so the first-run preset is the model **on this computer** (Qwen4 35B-A3B Q4_K_M through a CUDA llama.cpp build, 64k context; no online preset). An online provider can still be chosen in the panel, which then says that mail content leaves the computer.

DudeMail's existing MCP server runs in `--live` mode (`python -m dudemail.mcp_server --live`): it reads mail in its own process and forwards what changes the window, or needs the user's click, to DudeMail's authenticated loopback bridge (`~/.dudemail/sidecar/connection.json`). `DudeMailAdapter` (`adapters/dudemail.py`) gives the model the window's state before each message: the time and the send-later presets already resolved, the accounts, the view, and the open mail's text marked as data from its sender, so "summarize this mail" needs no tool call.

| Tool | Changes |
|---|---|
| `list_accounts`, `list_folders`, `list_messages`, `search_messages`, `read_message`, `list_events`, `list_priority`, `list_outbox` | nothing (read-only) |
| `add_to_priority`, `remove_from_priority`, `create_event`, `edit_event`, `unschedule_mail` | the mailbox / agenda; **Undo / Redo** under the answer |
| `mark_read`, `create_draft`, `save_attachment`, `sync` | read state, a draft, a file, new mail (as before) |
| `send_mail`, `delete_messages`, `reply_to_invitation`, `send_invitation`, `delete_event`, `suggest_event` | only after the user's click in DudeMail's window (Send / Edit / Cancel; Move to Trash, with every mail listed, never a permanent delete; Send answer; Delete; Save) |

Twenty-one tools, all passed directly. A confirmation not answered within about 165 s is reported to the model as pending; the user's later decision comes with their next message.

## Optional embeddings

**Tools icon > Embeddings (optional)…** chooses a text-embeddings source for the applications that need one (litsearch indexes and searches PDFs with it; PyFigures searches folders of images with it). Off by default; the chat never uses it, and it adds no dependency (`embeddings.py`, `embeddings_dialog.py`, loaded only when used). The choice is shared by every application using the sidecar (`embeddings.json` beside `providers.json`):

- **Mistral AI API** (`mistral-embed`): uses the key already stored for the Mistral chat provider, nothing more to set up. It sends the texts to Mistral (for litsearch, the full text of the PDFs you index); check that your agreement covers unpublished material. With this source, litsearch's automatic OCR also reads scanned pages with Mistral OCR (same key).
- **Local server**: any OpenAI-compatible `/v1/embeddings` server on this computer, e.g. `llama-server -m nomic-embed-text-v1.5.Q8_0.gguf --embedding --port 8081`, Ollama or LM Studio. Nothing leaves the computer.

**Image descriptions** (the dialog's last field) is the vision model that describes pictures in words for image search, since the embedding models read text only: `mistral-small-latest` by default with the Mistral source (`pixtral-large-latest` describes better and costs more), none with a local server unless you name a vision model it serves. It is used only when a host indexes images (PyFigures' `index_image_folder`), and then sends a small thumbnail of each image to that model.

**Test** embeds one sentence with the settings shown. An index built with one model can only be searched with that model, so a host should record `Embedder.model_id` beside its vectors (litsearch does, and refuses a mismatch with a clear message). For a host: `from qtpy_ai_sidecar import embeddings; e = embeddings.configured()` gives `None` when off, else `e.embed(texts)` (synchronous, batched, retried on HTTP 429/5xx); `e.describe(jpeg_bytes, prompt)` returns the vision model's text, `e.vision_id` names that model (`''` when there is none).

## Developer relay

For debugging an application's tools, the chat's "model" can be a person or a coding agent: no API call, no key. Set `QTPY_AI_SIDECAR_RELAY=1` to list **Developer relay (answered by Claude Code)** among the providers, and raise the generation timeout under Performance. The panel serves an OpenAI-compatible endpoint on `127.0.0.1:8765`; each request is written to `relay/inbox` in the application's sidecar folder and waits for an answer. The panel says the conversation leaves the application, since whoever answers reads it, tool results included.

```
python -m qtpy_ai_sidecar.relay wait  FOLDER          # the waiting (or next) request
python -m qtpy_ai_sidecar.relay show  FOLDER [N]      # a request again
python -m qtpy_ai_sidecar.relay reply FOLDER N FILE   # FILE: {"content": "...", "tool_calls": [{"name": "...", "arguments": {}}]}
python -m qtpy_ai_sidecar.relay serve FOLDER [PORT]   # a standalone server, which the panel then uses
```

The server takes only `application/json` requests addressed to this computer, so a web page cannot put a request in front of whoever answers. Other programs on the computer can.

## Compose inbox

The reverse of the relay: another program writes text for the *user's* message box, e.g. a coding agent that read the chat log and reminds you what you last asked. The text lands in the input box of the chat panel within a second, after anything already typed, with a note saying it came from outside; **it is not sent**, you read it and press Send. So nothing written there reaches the model in your name, unless you allow it (below).

```
python -m qtpy_ai_sidecar.compose "text"                  # the open panel used most recently
python -m qtpy_ai_sidecar.compose --app PyFigures "text"  # a given application (waits up to an hour if it is closed)
python -m qtpy_ai_sidecar.compose --file message.txt      # UTF-8 file, or - for standard input
python -m qtpy_ai_sidecar.compose --list                  # the panels, open or closed
```

**Talking to the model from outside, while following what it does** (a coding agent testing an application's chat, or analysing a third-party model as it works): `--send` asks the panel to send the text itself. The panel does so only while **Tools > Let outside programs send messages** is ticked: off at every start, since another program then talks to the model in your name, unless you also tick **…and keep allowing it after restarts** (unticking either revokes it; running tools is never kept). Otherwise the text only fills the box, as above. A text to send waits while a reply is running; what you were typing is put back after it is sent; the chat log marks it (`outside_message`). `--watch` prints the conversation as it happens, from the panel's chat log: your messages, the model's replies, tool calls and results (cut at 400 characters), errors, loop stops and server restarts (`--all`: every logged event).

```
python -m qtpy_ai_sidecar.compose --send "text"           # sent, if the panel allows it
python -m qtpy_ai_sidecar.compose --watch                 # follow from now on (--from-start: the whole chat; --seconds S)
python -m qtpy_ai_sidecar.compose --send --watch "text"   # send, then follow the reply
```

**Taking over from the model:** when the model gets something wrong and the outside program knows better, it can run the application's tools itself, as if the model had made the calls. `--call TOOL --args JSON` runs one tool; `--reply FILE` runs a whole answer in the relay's format (`{"content": "...", "tool_calls": [{"name": "...", "arguments": {}}]}`, `-` for standard input). The panel runs them through the application's MCP servers only while **Tools > Let outside programs run tools (this session)** is ticked (a separate permission, off at every start, never saved: these calls change the document directly), and never while a reply is running (the request waits). The chat shows what was run and whether it worked; the log marks it (`outside_tool_call`, `outside_reply`, then each `tool_result`); the model's conversation gets a note with the calls and their results, so its next reply builds on that state instead of redoing it. The command prints the results (`--wait`, 300 s by default) and exits 1 if one failed or the panel refused. The chat's own guards for the model's calls (look at a panel before cropping it…) do not apply; the application's checks do.

```
python -m qtpy_ai_sidecar.compose --call edit_panel_letters --args "{\"bold\": true}"
python -m qtpy_ai_sidecar.compose --reply answer.json
```

Each panel watches `compose/next.txt`, `compose/send.txt` and `compose/tools.json` (results in `compose/tools-<id>.result.json`) in its sidecar folder (per-user data folder, by application; `state_dir` when set) and notes in `compose/panel.json` that it runs and when it was last used. Control characters are removed and the text is cut at 20,000 characters; a text older than an hour is dropped. A panel with its own `state_dir` is reached by writing `next.txt` there. `QTPY_AI_SIDECAR_COMPOSE=0` turns the inbox off. From Python: `compose.write(text, application=None)`.

### For coding agents: watching and taking over

**One click:** Tools > **Coding agent copilot (copy its prompt)** > *Watch only*, *Watch and send messages* or *Watch, send and take over tools* sets the two permissions above to that level (running tools: this session only; sending: until unticked, or kept if you ticked that) and copies a prompt for the agent (this application's name, the Python to run, the commands it may use); a message in the chat says so, with a **Copy the prompt** button. Paste it into Claude Code or another coding agent; it then follows the procedure below. From Python: `compose.agent_prompt(application, level)`.

A procedure for a coding agent with a shell on the user's computer (Claude Code, Codex, Gemini CLI…), helping the user while a chat panel's model works. A chat-only assistant without a shell cannot do this. All commands are `python -m qtpy_ai_sidecar.compose …`, run with the Python environment the application uses.

1. **Find the panel.** `--list` prints one line per application: name, `open`/`closed`, folder. Use the name with `--app` in every later command; without it the open panel used most recently is taken.
2. **Follow the conversation.** Start `--watch --app NAME` as a long-running background command and read its output as it comes (`--from-start` to read the current chat first). Lines: `YOU:` the user's messages, `MODEL:` replies, `->` the model's tool calls with arguments, `<-` their results, `=> OUTSIDE` calls run from outside, `[kind]` errors, loop stops, server restarts.
3. **Ask the user before acting.** Each message sent is a model request (paid with an online provider) and each tool call changes the user's document. Send or run only what the user asked for, in their words when they gave them. The user must also tick the matching entry in the panel's **Tools** menu (**Let outside programs send messages**, **Let outside programs run tools**); off at every application start, except sending when the user chose to keep it. When it is off, a sent text only fills the box, and a tool request comes back with `"refused"`: tell the user where to tick, do not retry in a loop.
4. **Send a message** with `--send --app NAME "text"` (or `--file F` for text with quotes or non-ASCII characters). It waits while a reply is running.
5. **Take over** when the model went wrong: take the tool names and argument shapes from the model's own `->` lines (or the application's MCP documentation), read the current state first with a read tool, since the chat's guards for the model do not apply to outside calls, then run `--call TOOL --args JSON` or, for several calls with an explanation, `--reply FILE` holding `{"content": "what was wrong and what was done", "tool_calls": [{"name": "...", "arguments": {}}]}`. The `content` is shown in the chat and told to the model.
6. **Check the result.** The command prints `{"ran": [{"name", "ok", "result" or "error"}]}` or `{"refused": "..."}`. Exit code 0: every call worked; 1: one failed, the panel refused, or the request was malformed; 2: no answer within `--wait` seconds (panel closed, or a reply still running; the request waits up to an hour). Confirm in the `--watch` output, then tell the user what changed.
7. **Stop** the background `--watch` when done.

Never put keys or other secrets in a message or a tool call: everything sent is written to the chat log, and messages go to the model's provider.

## Local runtime and modest hardware

The sidecar owns only the llama-server process it starts. It never stops other servers or changes system GPU drivers. Downloads and updates are explicit. The managed installer selects compatible official Windows ZIPs or macOS/Linux tarballs for x64/ARM64. macOS uses Metal or CPU; Windows/Linux offer Vulkan or CPU. Official Linux binaries require compatible Ubuntu/glibc libraries; users of other distributions can choose a locally built executable.

**A server that stops computing** is restarted: when a reply times out, the server is asked for one token (its `/health` page answers even when the model is stuck, so it cannot tell). No token within 30 s: the server is ended (a shared one too, since the other applications cannot use it either; their next message starts or joins a new one), started again, and the request sent once more with the whole conversation, which the sidecar keeps (the server only loses its prompt cache, so the retried reply starts slower). The event is kept in the chat log (`server_restart`). A shared server whose slots are all busy with other applications' replies is left alone: its `/slots` page, read twice 3 s apart, shows them moving on.

**Bonsai 1-bit:** Bonsai's 1-bit file needs PrismML's own llama.cpp build; it is used only when that build is already on this computer (never downloaded), else the Q2_0 file runs with the official build.

**Force CPU** sets `-ngl 0`, `--device none`, `--no-op-offload` and `--no-kv-offload`. Changing runtime settings stops the owned model; the next request reloads it. Use a CPU build for environments where loading accelerator libraries is undesirable. No hardware controls are offered for API connections, including separately managed local servers.

Smaller context limits reduce KV-cache memory; smaller quantizations/models reduce weight memory. Output limit and context size are separate. Thinking can be default/enabled/disabled, with low/medium/high effort where supported. Effort is model/template dependent, not a universal guarantee. A thinking token budget is available for compatible managed llama.cpp builds and Claude's legacy manual-thinking mode. Newer Claude models require the adaptive capability instead; choose the capability appropriate to the model. Unsupported backends keep thinking overrides disabled. Older llama.cpp builds may reject newer reasoning/CPU flags; use the update manager or a compatible build.

## API credentials and privacy

The default is local; there is no automatic fallback to a paid provider. API mode is an explicit connection selection. It sends conversation and MCP tool results to the chosen endpoint and may incur charges. ChatGPT/Claude subscriptions and API billing are separate.

Saved API keys use native OS vaults via `keyring`: Windows Credential Manager, macOS Keychain, or supported Linux Secret Service/libsecret/KWallet backends. Plaintext, null and third-party file backends are rejected. If no secure vault is available, saving fails clearly; there is no plaintext fallback. Native secure backends inside a keyring chain can be selected. Keys can be removed in the connection dialog. Advanced deployments can supply `api_key_env`; the application never persists that environment value.

Keys exist briefly in process memory and HTTP headers while used. Known keys and common credential fields are redacted from event logs. Exported logs still contain user conversation/document content, file paths, the pictures shown in the chat and a screenshot of the window; review them before sharing. Configs, raw credentials, model files and figure files are not bundled into debug exports. Remote credentialed requests require HTTPS; HTTP is allowed only for local loopback endpoints. TLS verification remains enabled.

Settings/logs/downloads live in per-user platform data folders, grouped by application name. `state_dir` can override that for a fully self-contained deployment or isolated tests. No personal paths, models or credentials belong in Git.

## Validation and current status

Run `python -m pytest` with the test extra installed. On headless systems set `QT_QPA_PLATFORM=offscreen`; if the environment has unrelated pytest plugins use `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`. CI exercises Windows/macOS/Linux with PyQt6. Windows has been tested locally; other OS execution awaits CI/native machines. Runtime asset mappings and Unix archive extraction are covered by portable unit tests.

Tests use actual local MCP subprocesses and controlled streaming HTTP servers. Paid providers are tested for request/stream/tool formats without spending credits. No real cloud credential or large model download is required. This package is a reusable foundation, not a claim that every provider/model combination has production validation. It is published on PyPI as `qtpy-ai-sidecar`; changes are listed in [CHANGELOG.md](CHANGELOG.md).

Implementation references: [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server), [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [Claude streaming](https://platform.claude.com/docs/en/build-with-claude/streaming), [OpenRouter](https://openrouter.ai/docs/quickstart).


### Follow-up editing safeguards
Tool IDs are stable across reconnects. Completed tool calls/results and discovered schemas remain in working context until explicit compression or the context budget is reached; a new message no longer discards them.
For simple PyFigures letter-color edits, the host can finish immediately from exact verified target/color readback, without another model generation. Compound requests remain with the model.
Model responses have an adjustable time cap (120 seconds by default, under Performance settings). This is separate from context and output-token limits; no context reduction is implied. An incomplete response is never executed as a tool call. A text-only recovery, when needed, has no tools and does not replay edits.

## Licence

BSD 2-Clause (see [LICENSE](LICENSE)). Copyright (c) 2026, Benoit Aigouy.
