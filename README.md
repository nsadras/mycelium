<p align="center">
  <img src="banner.svg" alt="Mycelium Banner" width="100%" />
</p>

# Mycelium

**Persistent memory for people and AI agents.**

Mycelium turns conversations and meeting transcripts into memory you can browse,
review, and bring into future conversations. It includes a local chat assistant,
an organized Markdown wiki, and a Python library for adding memory to your own agents.

The same memory serves two purposes: readable pages help you follow people,
projects, preferences, and decisions over time; relevant statements and source
passages give an agent context for its next response. You can inspect where a
memory came from and correct it as your understanding changes.

## What you can do

- **Carry context across conversations.** Bring past preferences, decisions, and
  ongoing work into a new chat without manually assembling the conversation history.
- **Browse an organized view of your memory.** Build linked pages about the
  subjects discussed in your conversations. Related information can appear on
  more than one page, and retained details remain searchable even without a page.
- **Inspect the assistant's context.** See the memory evidence supplied to a
  response and follow retained statements back to the original conversation.
- **Keep memory useful as things change.** Correct statements, adjust their
  organization, merge duplicate subjects, and review proposed updates when newer
  information appears to change or conflict with earlier memory.
- **Bring meetings into the same memory.** Upload audio, review the transcript and
  speaker names, then build that discussion into your wiki and future chat context.
- **Run locally.** The supplied configuration uses Ollama for chat
  and memory processing, local models for speech, and storage on your machine.
  The Python API lets other agents use the same memory without the web app.

### What to expect

Mycelium is an early-stage project intended for personal use. Memory is selective:
it can omit useful details, confuse identities, or choose awkward organization.
Retrieval and answers can also miss or misinterpret relevant context. Original
sources and review tools help you check and correct the result.

Builds and audio processing take time, especially for longer conversations.
Speed and memory use depend on your hardware, models, and context settings.

## Install and run

### Requirements

- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Node.js 24 and npm
- [Ollama](https://ollama.com/) installed and running
- For meeting audio: FFmpeg on your `PATH` and access to the speaker-detection
  model described [below](#meeting-audio)

Use a Bash shell for the commands below; on Windows, use WSL.

### 1. Install the application

```bash
git clone https://github.com/nsadras/mycelium.git
cd mycelium
uv sync
cd ui
npm ci
cd ..
```

`uv sync` installs all Python dependencies, including the meeting features.
Speech models download when first used; FFmpeg is a separate system dependency.

### 2. Download the configured models

The supplied [mycelium.toml](mycelium.toml) uses
[Gemma 4 12B](https://ollama.com/library/gemma4:12b) for language tasks and
[EmbeddingGemma](https://ollama.com/library/embeddinggemma) for memory search:

```bash
ollama pull gemma4:12b
ollama pull embeddinggemma
```

You can change the models and context settings in `mycelium.toml` to suit your
machine. Model choice affects memory quality as well as speed.

### 3. Start Mycelium

With Ollama running, launch the app from the project root:

```bash
./start.sh
```

Open [localhost:5173](http://localhost:5173). The launcher starts the web UI and
backend together; stop them with Ctrl+C in that terminal.

The default memory directory is `./mycelium_store`. If an older installation
reports a legacy or unsupported store, choose a fresh directory:

```bash
MYCELIUM_STORE=./mycelium_store_fresh ./start.sh
```

Older stores are not migrated automatically. Keep the old directory if you need
its contents; see [storage and exports](DESIGN.md#storage-layout) for details.

## Use the app

1. **Chat normally.** Completed turns are saved automatically.
2. **Click Build Memory.** Mycelium selects useful statements from pending
   conversations and organizes them into wiki pages.
3. **Browse and review.** Open **Wiki** for the organized pages, **Memory** for
   source evidence and proposed changes, or **Logs** for captured conversations.
4. **Start another chat.** The assistant retrieves built memories relevant to the
   conversation and can search further or inspect their source passages.

**Build controls recall across sessions.** Saving a conversation keeps its source;
Build Memory makes selected information searchable. Your current chat also uses
its recent conversation context. Build status shows unfinished work; a later
Build resumes it.

For something you deliberately want retained, open **Memory → Remember this**.
The exact statement is saved with you as its author and is immediately eligible
for memory search. You can select an existing subject; Build Memory organizes
the saved statement into wiki views later. Saving does not assert that the
statement is objectively true or replace conflicting memories.

To keep a statement in context, open it under **Memory → Claims** and choose
**Pin memory** for **All chats** or an existing session. **Pinned memories** lists
the pins and lets you remove them. Each scope allows eight pins. Pins follow
approved corrections and stop including withdrawn memories; pending reviews
remain visible. If the required statements cannot fit, Mycelium asks for a larger
budget or fewer pins instead of silently dropping them.

Use the application's review and editing controls to change memory. The Markdown
wiki is also readable outside the app, but its files are generated views and
external edits are not imported. Corrections involving relative dates show the
interpreted dates for review before saving.

### Text and voice notes

Open **Engram → Notes** to **Write**, **Record**, or **Upload** a note. Titles are
optional. Written text is preserved exactly and queued for the next memory build.
Upload UTF-8 text/Markdown or supported audio files. Audio is saved before local
background transcription, so you can leave after **Save note** succeeds.

Voice notes include timestamp playback and **Correct transcript**. Edits replace
prior evidence; deleting a note also withdraws its contribution to memory while
preserving memories supported by other sources. Failed operations show a retry
control. Notes skip meeting speaker detection and summarization.

Direct recording supports desktop Chrome and targets Android Chrome over HTTPS.
Unsaved drafts survive switching tabs inside Mycelium, but not a page reload.
See the [Notes API and recording guide](docs/engram-notes-api.md) for format
limits, recovery details, secure mobile access, and the future Verso integration.

### Meeting audio

The **Engram → Meetings** area handles uploaded meeting recordings. For speaker detection, accept the
conditions for [pyannote's speaker-diarization-community-1 model](https://huggingface.co/pyannote/speaker-diarization-community-1)
and set a Hugging Face token in the project-root `.env` file before starting the app:

```dotenv
HF_TOKEN=your_hugging_face_token
```

Install FFmpeg through your system package manager if needed; `ffmpeg -version`
should work in the shell that launches Mycelium.

1. Upload a recording in **Engram → Meetings** and click **Process**.
2. Review the transcript and assign speaker names. Correct mistakes before saving.
3. Click **Finalize** to save the reviewed transcript as a memory source and
   generate a meeting summary.
4. Click **Build Memory** to make the meeting's retained information searchable
   and organize it into the wiki.

Transcript and speaker edits lock when finalization starts. Speaker detection and
summaries can fail independently; the UI shows warnings and retry controls.
Deleting an Engram recording does not withdraw memory already saved from it—use
source retraction in **Memory** for that.

See [meeting processing configuration](DESIGN.md#engram-meeting-pipeline) for
CPU/GPU settings, model options, and recovery details.

### Myco: conversation and scheduled routines

Open **Myco** for one persistent conversation with your personal assistant.
Ordinary chats remain under **Chat**. Myco can use recent updates from all your
conversations, relevant built memory, and current Google information. Its
suggested priorities are conversational lists that you can correct by replying.

Under **Routines & Google**, choose **Daily brief**, select a time and timezone,
and save. The preset is a normal routine: you can edit its instruction, pause it,
delete it, or use **Run now**. You can also ask Myco to schedule a routine in chat,
providing the time and timezone. No schedules are installed automatically.
Schedules support a one-time timestamp or selected weekdays at a local time.
Every routine posts into the same Myco conversation.

Each routine declares which sources to refresh. The daily-brief preset selects
Gmail and Google Calendar. Before generation, the harness searches the last two
days of mail for starred or important messages using
`newer_than:2d {is:starred is:important}`. It reads the newest message from up to
three matching threads, including replies, and reads
the first page of upcoming events from each selected calendar. Myco can inspect
additional results with tools. Other routines can use conversation and memory
alone, or select either Google source.

The backend must be running for routines to execute. After downtime, Myco runs
the latest missed occurrence instead of replaying each missed day. Interrupted
or failed attempts are shown in the conversation/run history and require an
explicit rerun. Chat takes priority over queued routines; active model work and
manual memory builds finish before the next operation starts.

#### Connect Gmail and Google Calendar

1. In the [Google Cloud console](https://console.cloud.google.com/), create a
   personal project, enable the Gmail and Google Calendar APIs, and configure
   the OAuth consent screen. Add your account as a test user when using testing
   mode.
2. Create an OAuth client of type **Desktop app** and download its JSON file.
   Keep this file outside the repository and memory export directories.
3. Set its absolute path in the project-root `.env`:

   ```dotenv
   MYCO_GOOGLE_CLIENT_FILE=/absolute/path/to/google-desktop-client.json
   ```

4. Restart the backend, open **Myco → Routines & Google → Connect Google**, and
   grant the read-only access. The browser returns to
   `http://127.0.0.1:8000/api/myco/google/callback`; complete this setup on the
   machine running the backend, or with its loopback port forwarded locally.
5. Use **Choose calendars** to select the calendars Myco may read. The primary
   calendar is selected initially.

Myco supports one Google account per memory store. It requests Gmail read access,
calendar event read access, and calendar-list read access. It does not send mail
or edit events. OAuth refresh tokens are stored with restricted file permissions
under `$XDG_CONFIG_HOME/myco/<store-hash>/google.json` (default:
`~/.config/myco/<store-hash>/google.json`), outside memory snapshots. If Google
expires or revokes access, use **Reconnect Google**. Google authorization and
verification requirements apply when distributing an application to other users;
see [desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app).

Google data is fetched for a routine's declared inputs and whenever Myco reads it;
there is no background mailbox mirror.
Consulted message excerpts and calendar records are captured with their original
source references. **Build Memory remains manual.** Fresh tool results and recent
conversations can inform a brief before consolidation. Disconnect removes local
credentials and attempts to revoke access; already captured evidence stays in
memory until you retract it using the memory controls.

Myco reads email text and calendar records, with pagination for larger results;
thread reads start with the newest reply and can inspect earlier messages.
Attachments are not read. Calendar descriptions may be shortened, with truncation
marked in the tool result. A brief can miss relevant information or make an
incorrect inference. Inspect its sources and correct it in the conversation.
Coverage gaps and failed reads are shown rather than treated as an empty inbox
or calendar.

### Optional web search

To enable the assistant's Ollama web search and fetch tools, add an API key to
`.env` before starting the app:

```dotenv
OLLAMA_API_KEY=your_ollama_api_key
```

Web searches and page fetches contact external services. Their tool calls and
results are visible in chat.

## Use with your own agent

The Python library exposes capture, Build Memory, and retrieval independently.
This example saves a preference, builds memory, and retrieves context for a later
question:

```python
import asyncio

from mycelium import Mycelium, RetrievalRequest, SourceInput


async def main():
    with Mycelium("./agent_memory", config_path="mycelium.toml") as memory:
        await memory.ingest_source(SourceInput(
            transcript="USER: I prefer written project updates before meetings.",
            session_id="preferences",
            idempotency_key="preferences:1",
        ))

        build = await memory.consolidate()
        print(build.report)

        context = await memory.retrieve_context(RetrievalRequest(
            query="How do I prefer to receive project updates?",
        ))
        print(context.rendered_context)


asyncio.run(main())
```

Run it from the project root with the configured Ollama models available. In an
agent loop, retrieve context before generating a response and capture the completed
exchange afterward. Supply `rendered_context` alongside the user request as
evidence; run `consolidate()` when you want to build the newly captured sources.

A store has one writer process at a time. Give a separate agent process its own
store, as in this example. API contracts and the session helper are described in
[DESIGN.md](DESIGN.md#web-sessions-and-direct-library-sessions).

## Settings and access

### Context for external agents

With the app running, use its HTTP-backed CLI to share the same memory store:

```bash
uv run mycelium remember "I prefer written updates before meetings." --key update-preference
uv run mycelium pin CLAIM_ID
uv run mycelium prime "Prepare for my project meeting" --budget 6000
uv run mycelium pin ANOTHER_CLAIM_ID --session planning
uv run mycelium prime --session planning
uv run mycelium pins
uv run mycelium unpin PIN_ID
uv run mycelium search "project decisions" --json
uv run mycelium sources CLAIM_ID
```

`python -m mycelium` exposes the same commands. `prime` prints bounded cited
evidence, pending Build status and review counts; it adds no summary generation.
Without a query, it returns startup status and applicable pins without semantic
search. `--session` includes that session's pins alongside global pins. Add `--json`
for structured results. In the UI, **Memory → Agent context** previews and copies
the same output, with a session selector. Context is evidence, not authorization
for an agent to act. Pin scope controls guaranteed inclusion; it does not hide
other memories from ordinary search.

The client connects to `http://127.0.0.1:8000`; set `MYCELIUM_API_URL` or put
`--api-url URL` before the command to select another running backend. It never
starts services or opens the app's database. For agent-authored notes, supply
`--author NAME --role assistant`; `remember -` reads exact text from standard
input. Reuse `--key` when retrying a save with the same inputs. Failed commands
exit nonzero and saves are never automatically retried.

### Application configuration

Edit [mycelium.toml](mycelium.toml) for language, embedding, and speech models,
context limits, and meeting storage. The app reads it on startup. `MYCELIUM_STORE`
selects the main memory directory; Engram's recording storage is configured
separately under `[engram]`.

The app has no sign-in. Use it on your own machine or a trusted private network.
See [private Wi-Fi, Tailscale, and WSL setup](DESIGN.md#remote-access-and-wsl) for
access from another device.

For architecture, storage formats, development checks, and benchmarks, see
[DESIGN.md](DESIGN.md). Evaluation commands are in the
[benchmark guide](benchmarks/README.md).

## License

[MIT](LICENSE).
