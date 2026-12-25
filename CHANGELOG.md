# Changelog

## 0.1.27 — 2026-12-25

- No temperature is sent: each model keeps its own default settings (mistral-5-nano refused every request).
- Mistral: mistral-5-nano is the default model (was mistral-large-4).
- Chat rules found too strict with mistral-5-nano: colours put back, requests in several parts, answers kept beside the journal verdict.
- Less room under the conversation: the message box is one line high and grows with the text (up to eight lines); the status, the warnings and how full the context is (a small bar and "73k / 328k", every detail in its tooltip) share one smaller line, the warnings moving to a line of their own only when the panel is too narrow for them; the two warnings have one sign, one line, and a shorter default online wording.

## 0.1.26 — 2026-12-16

- Nothing the model read is cut without a word: a tool result goes whole while the context holds it; cut only when it cannot (at most a quarter of a small context kept), and the chat says so. Older results are shortened, and the local model's conversation summarized, only once the context is 90% full (it was always, and from 60%), with a message in the chat.
- A stopped reply (step or output limit) speaks of the application's own changes: "in the figure (Undo...)" only in PyFigures.

- Compose inbox (`python -m qtpy_ai_sidecar.compose`): another program, e.g. a coding agent reminding the user of their last question, puts text in the chat's message box; not sent, a note says where it came from (`compose.py`, README *Compose inbox*). `--send` sends it, only while the user has ticked Tools > **Let outside programs send messages** (off at every start unless kept); `--watch` follows the conversation as it happens (messages, replies, tool calls and results, errors). Takeover: `--call TOOL --args JSON` / `--reply FILE` run the application's tools as if the model had, only while Tools > **Let outside programs run tools (this session)** is ticked and no reply runs; the model's conversation gets the calls and results.
- Tools > **Coding agent copilot (copy its prompt)**: one click sets what a coding agent may do (watch only; watch and send; watch, send and take over) and copies the prompt to paste into it, with this application's commands; a message in the chat says so, with a button to copy it again.
- A local model server that stops computing is restarted and the request sent once more (a reply timed out and a one-token check got nothing in 30 s); a shared server busy with other applications' replies is left alone (`/slots` moving on); journalled as `server_restart`. A server process that does not end still lets go of its log file and job.
- Developer relay (`python -m qtpy_ai_sidecar.relay`, `QTPY_AI_SIDECAR_RELAY=1`): the chat's "model" is a person or a coding agent answering by hand, for debugging an application's tools; every request and answer kept.
- Right-click on a link in an answer: **Open link in your browser** (http/https only).
- Compact chat layout (`chat_layout: "compact"`, `QTPY_AI_SIDECAR_CHAT_LAYOUT`): two letters beside each message (yours left, the model's right), a small indent; bubbles stay the default.
- Standalone window: `batoolset.window_fixes` when `batoolset-gui` is installed (taskbar icon, title bar colours, scale after a screen change).

## 0.1.25 — 2026-12-11

- One local model server shared by all applications (Windows): 4 slots, one memory pool of at least 64k tokens; a named job object ends it with the last application, even after a crash (Bonsai, two apps: 13 GB instead of 24 GB). `runtime["share"] = False` turns it off.
- Bonsai: its image reader (`...-mmproj-...`) is no longer taken for the model, and is loaded; its 1-bit file runs with PrismML's llama.cpp when that build is already here (never downloaded).

## 0.1.24 — 2026-12-11

- Bonsai 2.5 27B (ternary, Q2_0 file, 7 GB) is the local model for 12 to 19 GB NVIDIA cards (49/50 on the PyFigures file-MCP suite, 37 s per request); never the `-mtp` files; not suggested on Apple Silicon.

## 0.1.23 — 2026-12-11

- Closing the chat frees the GPU (`free_model`: the local model stops, a load in progress too); showing the panel loads it again.
- The chat panel follows the host application's palette.
- A clicked word or suggested answer goes in at the cursor, never over what was typed.
- A local model found other than the recommended one: the user chooses to use it or to download the recommended one. Qwen3.8 27B stays the 20 GB model.
- Shouted MUST / NEVER / IMPORTANT sent in normal case to Claude and OpenAI models (`QTPY_AI_SIDECAR_SOFTEN=0` turns it off).
- Whole documents in a long local context: sent in full and kept, q8_0 KV cache past 131k tokens.
- DudeMail adapter (the chat in DudeMail's window): window state, priority lists, delete needs confirmation. Redo stays under the answer that was undone.

## 0.1.22 — 2026-12-04

- Qwen4 35B-A3B suggested from 20 GB of graphics memory with 32 GB of system memory.
- CUDA llama.cpp downloaded on NVIDIA cards (Vulkan if it does not start); official builds found again (all marked pre-releases); a llama.cpp too old for the model is skipped and a newer one offered; llama.cpp fits a model larger than the graphics card itself (`--fit`).
- The local model loads when the chat is shown, not at the first message.

## 0.1.21 — 2026-11-24

- A copy icon on every chat bubble; copying shows it (the text blinks, "Copied").
- After **Another AI app**, a **Close the chat** button.

## 0.1.20 — 2026-11-23

- One **Model** button: on this computer (set up automatically from LM Studio, Ollama or the Hugging Face cache, else downloaded after asking), LM Studio's or Ollama's server, online, or another AI app through MCP; the model line says what runs now.
- The local model server never outlives the application (a job object on Windows); a local model gets its own context size; the chat's context guard applies to local models only, compressing on its own when full.

## 0.1.19 — 2026-11-23

- The model library offers Qwen3.8 27B, 9B and 4B and starts on the largest the graphics (or Apple unified) memory runs; Q4_K_M preselected.

## 0.1.18 — 2026-11-23

- PyFigures adapter: "edit it manually" opens the panel the chat just edited, on that edit's tab; the editor reply names the panel by its letter.

## 0.1.17 — 2026-11-21

- The parked "Preview edits before applying" mode removed; PyFigures adapter letter-colour fixes.

## 0.1.16 — 2026-11-20

- Prompt cache for every provider: each request starts exactly as the one before it.
- Loop stop: one tool failing 6 times in a row stops the loop.

## 0.1.15 — 2026-11-19

- Closing-answer time limit 60 s (a setting); a turn that keeps looking without acting is told to act or ask (4 looks) and stopped with a question (8); a turn going in circles gets one last chance to act.

## 0.1.14 — 2026-11-18

- Procedures > **Make a demo video from a chat…** when the application's adapter can film one.

## 0.1.13 — 2026-11-17

- Before the first message the user accepts responsibility for what they ask and what the chat sends on their behalf; asked again for an online provider.
- One eye and one brain button beside the model; the key icon changes, adds or deletes the API key.

## 0.1.12 — 2026-11-17

- Model vision choice in the chat (real images, text descriptions or none); listed options as follow-up buttons can be turned off; the mouse wheel never changes the model; a repeated refusal stops the turn.

## 0.1.11 — 2026-11-16

- PyFigures adapter: the default matplotlib LUT is viridis; ambiguous default LUTs ask with clickable choices; stopped turns offer Continue again. Undo is a small red button under the answer.

## 0.1.10 — 2026-11-16

- A timed-out closing reply still explains; local models see images; a tool call written as text gets a plain answer; a reply cut by a full server context is no longer called the output limit.

## 0.1.9 — 2026-11-13

- Chat replay: setup turns (`"setup": true` on the user event, `Turn.setup`) run their recorded calls without the model, in the live mode too: a chat of every request ever made rebuilds the document each old chat started from before its requests.
- Replay a chat in the chat panel, turn by turn (Procedures > Replay a chat…): the request, the edits made then run again, each call's result then and now, and the model's answer then; `procedures.load_turns`. Live mode (*Ask the model again*): each recorded request sent to the model in use, its edits compared with the recorded ones per turn (`procedures.compare`), report saved in `chats/replays/` (Markdown + JSON). The replay does not freeze the window (the application's state and the server start no longer wait on its GUI thread).
- Procedures (any application): the chat panel's **Procedures** button saves this chat's edits as a procedure (not its reads, failed calls or undone edits), runs a procedure through the application's MCP servers without the model, and steps through a chat log, debug zip or procedure one call at a time (Then / Now, editable arguments). Module `qtpy_ai_sidecar.procedures`; adapter hooks `procedure_role` and `describe_call` (PyFigures adapter implements both).
- PyFigures adapter: one instruction done by one batch whose every item was applied and read back by the figure ("rotate all images by 25 degrees") is answered at once from that readback (it was done in 2 s, then an inspect of the whole figure and a re-read of each rotation kept the prompt busy 45 s). A request asking for more (and, then, commas…) goes back to the model.
- PyFigures adapter: the open figure's file (path, name, folder) is in the state sent with each message: "export it with the same name as the pyf" searched nine times for it and gave up.
- PyFigures adapter: a `use_pyfigures_tool` call with `batch=[...]` (the same operation on many items in one call) has every item checked by the same guards as a single call, each merged with the shared arguments.
- PyFigures adapter: "again i made a mistake", "oops I pressed cancel" right after the chat opened a panel editor, or "open it again" / "reopen it" at any time, open that editor again at once (the reply had asked what the mistake was, then "I said open it again" went through a tool search). With other words in the message (undo, make it red…) the request goes to the model as before.
- PyFigures adapter: "uncrop it", "remove the crop of e": when the host's readback says every side is 0, the reply is written from it, without another figure read and model call (the crop came off in 1.4 s, the answer took 34 s more).
- PyFigures adapter: a crop chosen from what the image shows ("crop #5 so that the burnt in scale bar gets hidden", "crop g to the nuclei") is refused until the model has looked at that panel with `preview_panel` (its whole source with pixel rulers) in the same request; it had looked at the whole figure and cut 320 px blind. Crops with the user's numbers, "the same crop as d" and uncrops are not affected.
- PyFigures adapter: "move the inset in b by 100 px to the right" is answered at once: an inset sits in a corner of its panel and has no free position; the reply offers another corner, moving the ROI it shows, resizing it or the panel editor (twice the model searched eight times for an offset and stopped). A corner, the ROI or a bare direction still go to the model.
- PyFigures adapter: `remove_rois` (every ROI of a panel at once) only for a request that asks to remove, clear or replace them ("I would prefer triangular ROIs" had removed 26 ellipses one call at a time).
- Using all the tool steps of one request no longer ends on "Tool-step limit reached": the reply asks "Should I go on?" with Continue / Stop here, like the output limit ("segment nuclei in d": 32 steps of ellipses placed by eye).
- PyFigures adapter: "have me edit the position manually" opens the editor of the panel named last (it went through the model, 35 s).
- PyFigures adapter: an ROI or arrow placed on cells / nuclei / embryos / objects is refused until the model has used `detect_objects` (every object at once) or looked at the panel with `preview_panel` in the same request ("draw ROIs over every cell in e": two boxes placed by eye from the whole figure, both off target).
- A step whose reply needs more than the output limit (long reasoning on a long task) no longer ends the turn on an error: the reply says what is already done and asks "Should I go on?" with **Continue** / **Stop here**. The buttons never block: any other message is a new request, as if Stop here was pressed; "continue" (or "yes, go on") resumes, and the model is told to keep its reasoning short and act ("draw ROIs over every cell in e" stopped after two ROIs on a 8192-token reasoning step).

## 0.1.8 — 2026-11-13

- PyFigures adapter: "I want to edit / adjust X" with no value given, "let me edit it", "myself", "by hand", "so I can edit it" change nothing: the model is told to open the editor for the user ("i wanna edit smallest ROI inset in b" made a second inset).
- PyFigures adapter: such a request naming its panel ("…in b"), or with one panel selected, or after a turn that named one, opens that panel's editor at once (on the crop / colours / texts tab when named), without the model; with no panel known, the reply asks which, offering to open each panel's editor or to make the change.
- PyFigures adapter: "open the dialog / editor for me" (typos too) opens the panel editor at once; "consistent / the same letters" is checked against the letters (font, size, bold, italic, underline, box; not the automatic colour), and letters still differing are said with the choices to settle it; each panel's insets are passed to the model.

## 0.1.7 — 2026-11-12

- PyFigures adapter: "how many / how much / how big…" asks for a number, not for steps: "how many channels does this image have" was answered with the channel-split guide.

## 0.1.6 — 2026-11-12

- After a turn's edits succeeded, re-reading what each tool already read back is cut short: after two reads in a row the model is told to answer, after four its tools are switched off and it answers from the results (asked to say which part of the request is not done yet, never to call it done). The status line says "Changes applied; checking them (Stop keeps them)" and the Stop tooltip says that the changes already made stay.
- The host-verification recovery note and the stop note are sent as user messages: Mistral refused a conversation ending on a system message after the model's reply (HTTP 400).
- PyFigures adapter:
  - Plain reads (`get_image_property`, `list_luts`, `preview_figure`…) count as reads, not edits.
  - "Colours look unnatural / back to normal / the default colours" may use the image file's own colours (NONE), and the colour question offers them; "restore it as it was" may go back to the LUT the last reply named.
  - Several requests in one sentence each name their panel; "#3" / "number 3" names the panel shown with that number; a journal column must not become a row layout; "publication ready" with no journal or size allows checks only.
  - Short words after "image" or "panel" ("each image bg") are not panel names.
  - `edit_panel_letters` takes bold/italic/underline for some panels; "every rotated panel" is not checked as "every letter".

## 0.1.4 — 2026-11-06

- When the turn is stopped (search loop, repeated refusals) and the model still answers the text-only request with a tool call, it is asked once more for plain text, then given a short fallback reply, instead of ending the turn on an error.

## 0.1.3 — 2026-11-05

- PyFigures adapter: an answer that explains how to do something in the GUI ends with two buttons, **highlight where to click** (outlines every route) and **open it for me** (opens the menus or the panel editor, never does the edit); a list of GUI choices gets **Show me where to click**. Added by the adapter, not left to the model.
- Choice buttons after a list of steps come from the closing question, not from the steps.
- PyFigures adapter: "swap channels 1 and 2" may reuse the colours the channels already show (their LUT, else the file's own colour) without naming them; channels cannot be reordered, so a swap moves the colours.

## 0.1.2 — 2026-11-05

- Bold words in an answer can be clicked: they go into the message box, like the suggested-answer buttons. Links in answers open in the browser instead of blanking the message.
- With an online provider, a second notice line says explicitly that messages, the content the chat reads and images are sent outside the computer to that provider (`Config.remote_notice` lets hosts word it). Never shown for a model on this computer, including a custom server on a loopback address.
- Eight tool searches in a row without a successful application call stop the turn with an explanation of what blocked it, instead of using every remaining step.
- PyFigures adapter: "remove / reset / clear the LUTs" may use NONE (the image file's own LUT) and is steered there instead of ending on a question; the same LUT on several channels of one image (GRAY on all) needs the user's own words ("all channels"); uneven rows (row_counts); every multiple-choice answer also offers to set up the GUI (the panel editor on the right tab, or the right-click menu with the right selection level).

## 0.1.1 — 2026-11-05

- Debug exports include the pictures the chat showed (canvas snapshots, before/after previews) and a screenshot of the window, linked from `conversation.md`; snapshots are kept next to the local log.
- Up to 24 tools are passed to the model directly (was 12); `QTPY_AI_SIDECAR_MAX_DIRECT_TOOLS` changes it.
- litsearch adapter: 23 tools, one per task (reviews, checks, notes, downloads, saved reviews, sharing data between computers).

## 0.1.0 — 2026-10-23

- Independent QtPy package, standalone launcher and embedding API.
- Managed llama.cpp, explicit CPU-only mode, model/runtime library, verified downloads, portable runtime selection.
- Optional OpenAI, native Claude, OpenRouter and custom API endpoints.
- OS-vault-only credential storage, no plaintext fallback; credential redaction in debugging exports.
- MCP stdio/streamable HTTP, small direct surfaces and paginated discovery for large registries.
- Conversation compression, current-choice buttons, progress/context indicators and debug ZIP export.
- Optional host action adapter and PyFigures prototype integration, without original application source changes.

Initial developer release. See README for validation boundaries and remaining integration work.

- Added PyFigures row-swap guidance/verified completion and validated canvas click context (prototype bridge required).
- litsearch adapter (`adapters/litsearch.py`): live state, read-only classification of its tools, docking in its window; docking shared with PyFigures (`adapters/docking.py`); `Config.from_dict` for hosts that build their configuration in code; the standalone launcher accepts `"type": "litsearch"`.
- Optional embeddings (`embeddings.py`, tools menu > Embeddings…): off by default; the Mistral API with the stored Mistral key, or a local OpenAI-compatible server; `Embedder.model_id` for hosts to record what built their vectors.
- Optional image descriptions for image search (PyFigures): `Embedder.describe()` and `vision_id`, the Embeddings… dialog's Image descriptions field (Mistral: `mistral-small-latest` by default; local: only a named vision model); `search_images` is a read-only PyFigures call.
- litsearch adapter: `manage_watch` (save / run / delete) replaces `save_watch` and `run_watch`; new `export_results`; instructions for date filters, fetching by identifier and checking a summary's claims.
- litsearch adapter: `library` (list / index / remove / download open-access PDFs / open pages) replaces `index_folder`; its "list" action is read-only.
