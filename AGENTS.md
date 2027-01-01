# Working in szsdlc-ui-win95

## Where the work is tracked

Work is tracked with szsdlc, in
[szsdlc-szsdlc](https://github.com/stephen-zhao/szsdlc-szsdlc), which also holds
szsdlc's own SDLC. `.claude/settings.json` points szsdlc's `git` backend there,
so `szsdlc` commands run in this repository act on that store. The design is
SPK-0005; follow-up work is under EPIC-0011.

**Tracking changes go to szsdlc-szsdlc's `main` directly, never to a branch.**
szsdlc allocates an id by scanning for the highest existing number, so two
branches of the store each claim the next id independently, and merging them
produces two entities with the same id. Rebase onto `main`, run
`szsdlc validate`, and push to `main`.

Follow the rules in szsdlc's own
AGENTS.md: change status through the CLI, author a relation on one side only,
and capture rather than discuss and forget.

## The rules of this codebase

1. **Name no entity type.** Neither the frontend nor the server may compare
   against `work_item`, `epic`, `WI` or any other type name or prefix. Behaviour
   follows the schema descriptor: capability flags, fields, workflow,
   `parent_relation`, `dependency_relation`. A check for this is in the tests.
2. **Never re-implement szsdlc.** Loading, layouts, the graph, inverses,
   derived attributes and backend resolution come from the library. If the
   viewer needs a fact szsdlc does not expose, the fix belongs in szsdlc, not in a
   second parser here.
3. **Edits go through szsdlc's operations only; a project sdlc store dir is created only when a person opens a project.**
   - **Writes:** every edit is one operation of szsdlc's operation layer
     (`szsdlc.ops`), called in-process from `edits.py`, never a file write, so
     every gate and refusal is the CLI's. Each entity write passes the content
     hash the page was drawn from as `expect`, so a change made since is
     refused rather than overwritten. Edits stay local until File → Send
     changes runs `sync` once, except assignments and reviews, which szsdlc
     itself sends at once. `--read-only` refuses every edit.
   - **Opening:** any location (a folder here, or a repository URL holding the
     project) goes through `locations.py`, which drives szsdlc's own backends:
     `resolve`/`from_settings`, then `ensure`, which may clone. Nothing else
     may create a project sdlc store dir, and viewing never writes to a
     project.
   - **Updating:** a clone is updated on open only when it has no unsent
     changes. Refresh replaces unsent state only after the person confirms,
     and only through szsdlc's own `refresh`.
7. **Speak szsdlc's glossary.** The words are szsdlc's (its docs/reference.md,
   "Backends → Glossary"): the **project sdlc root** (`.szsdlc/` and the
   records; document root id `sdlc`), a **project asset root** (the code and
   assets it describes; root id `assets`), the **project sdlc store dir**,
   **unsent changes**. Not "store" on its own, "code root", "in tree" or
   "where the project is kept"; older spellings are accepted on input only.
6. **The backend is an implementation detail.** No UI names a backend or asks
   for one, and no code here interprets a location: szsdlc's backends do
   (`szsdlc.backend.from_location`), so `locations.py` parses no URL, names no
   backend type and redacts nothing itself. A test holds that.
4. **The look is a skin; the UX decides.** Windows 95 chrome (title bars,
   raised frames) is for windows. Inside a window, use plain dividers and the
   window face.
5. **No build step.** The frontend stays plain HTML, CSS and JS. Third-party
   code is vendored with its licence, never fetched at runtime.
8. **Agentic work is an optional layer that only proposes, and ✦ marks it.**
   - **✦ (U+2726)** starts the label of every action an agent does part of, and
     its window's title. Nothing else uses it, and no label, title or message
     of ours names an agent, a model or a harness. The one exception is a
     failure's text from the gateway, since the person has to fix that program
     on that computer.
   - **An action is its contract:** a `Feature` (`services/assist.py`), listed
     in `FEATURES`. It says what the agent is told, the one tool it proposes
     through, and how a reviewed draft becomes operations. The routes, the
     turns and applying are shared, so a new action adds none of them;
     `tests/test_assist_features.py` holds that. The page's window is its own.
   - **The page may name a target, never a host or a program.** Where an
     action runs is in the file `--agent-config` names, or in the desktop
     app's `agents.toml`, which its tray opens and no request reads or writes.
     Its window says which computer will answer, and sends that name along: when
     another one would answer by then, nothing is sent.
   - **It proposes; a person applies.** A turn writes nothing. What the person
     reviewed becomes szsdlc operations on the server, under rule 3.
   - **What it may propose comes from the schema descriptor** (rule 1), as the
     JSON Schema of its proposal tool, so a wrong type, field or parent is
     answered back to it within its turn.
   - **Nothing of a project's goes on a command line,** where others on that
     computer can read it. A feature's instructions are fixed; what it works
     from is its `context`, sent with the message.
   - **Everything else works without it.** It is off unless `--agent` or
     `--agent-config` is given, or the desktop app's `agents.toml` lists a
     computer, and it needs the `agent` extra; ✦ is hidden when `/api/meta`
     says `agentic` is false.
   - **Never handle credentials, and never require an API key.** Claude Code
     uses the login or key its own computer already has, as the person set it
     up. Do not ask for, read, store or pass on either, and add no sign-in of
     our own: Anthropic's
     [terms](https://code.claude.com/docs/en/legal-and-compliance) do not allow
     a tool like this to offer one.

## Pull requests that touch the UI show it

- **A PR that changes the UI shows before and after screenshots** of each
  change: the same screen, window size and data on `main` and on the branch,
  side by side or one above the other.
- **A PR that adds something to the UI shows screenshots of what it adds:**
  each new window, dialog, control, menu or state (empty, error, refused) a
  person can reach.
- **How:** take them with Playwright (preinstalled in cloud sessions) against a
  throwaway project, never a real store, at `deviceScaleFactor: 2` and a
  stated viewport (1366×860 unless the change is about size). Commit the PNGs
  to the PR branch under `.github/pr-screenshots/<branch>/`, then delete the
  folder in the PR's last commit so `main` never carries them.
- **Name each image for what it shows,** in letters, digits, `.`, `_` and `-`.
  `tray-menu-before.png` and `tray-menu-after.png` are shown side by side.
- **The Screenshots comment shows them.** CI posts it on the PR and keeps it up
  to date, also after the folder is deleted. In the PR description, name each
  image and say in words what it shows.
- **An agent in a cloud session cannot embed images** in what it posts to
  GitHub: they are removed on the way out, on purpose. Do not look for a way
  around that; the comment is the way to show them.
- A PR with no visible change (server only, tests, refactors that render the
  same) says so in its description instead.

## Layers and naming (standard practice)

These apply to new code now, and existing code moves to them gradually.

**Layers.** The first split is by layer, the second by domain.
- **Onion order, inside out:**
  1. **The core:** the model and services, with no IO-framework dependencies. Today the model is `errors`, `documents`, `locations`, `project`, `edits` and `registry` (they read and write projects through szsdlc), and the services are `services/`: what the viewer does, as plain Python.
  2. **The interfaces:** IO-touching code and interface types: `web/` (FastAPI, and its request and response types) and `export.py`.
  3. **The composition root,** which wires the layers together: `server.py` (with `cli.py`, the command, and `desktop.py`, the app without a console, on top), `agent.py`, which wires in the agent gateway, and `agent_setup.py`, which turns it on in the app while it runs.
- **The agent gateway is a package of its own,** `src/agent_gateway`, meant to be shared with other tools and to leave this repository (WI-0089). It imports neither `szsdlc` nor `szsdlc_ui_win95`, and only the composition root imports it. The services define the assistant they need (`Assistant` in `services/assist.py`). `agent.py` loads it only when an agent is asked for, so a viewer without the `agent` extra runs, and a page never waits for the Agent SDK to load. The Windows app is bundled with the extra but never with Claude Code's own program (`windows/licences.py` stops such a build).
- **A strict DAG between layers:** a layer imports only layers inside it.
- **Inside a layer,** files are split by domain and may import one another.
- **The check:** `tests/test_layers.py` holds these rules, and fails if anything outside `web/` imports FastAPI, Starlette, uvicorn or pydantic. `tests/test_agent_gateway_boundary.py` holds the gateway's side.

**Dependency injection is framework-agnostic.**
- **Constructor injection:** dependencies arrive through constructors (for example, `ViewerService(registry, allow_open=…)`), and the composition root builds them.
- **Framework injection stays at the edge:** a framework's own injection may be used only inside that framework's layer. FastAPI's `Depends` lives in `web/` and never reaches the services or the core.

**Middleware.** Avoid Starlette's `BaseHTTPMiddleware`.
- **First choice:** a `Depends` dependency.
- **Otherwise,** where a dependency can't do it or would be awkward, write raw ASGI middleware. For example, `web/asgi.py` hardens every response, which must include 404s and the API description.

**Names.** An interface's request and response types are its **wire model**, kept in a `wire_model` module (`web/wire_model.py`), not "DTOs"; translating between it and the service lives in `map_requests` and `map_responses`, so the routes stay routes. Operation `Foo` takes a `FooRequest` and returns a `FooResponse` (`OpenProjectRequest`, `RefreshResponse`, `ListProjectsResponse`). A type nested inside them is named for what it is (`ProjectSummary`).

## Layout

| Path | Role |
|---|---|
| `src/szsdlc_ui_win95/project.py` | One project through szsdlc; the schema descriptor and every payload |
| `src/szsdlc_ui_win95/locations.py` | Any location to a materialized backend, through szsdlc |
| `src/szsdlc_ui_win95/documents.py` | Document references, root containment, reading |
| `src/szsdlc_ui_win95/registry.py` | The projects one viewer serves |
| `src/szsdlc_ui_win95/edits.py` | One project's writes through `szsdlc.ops`: one writer at a time, the `expect` precondition, the edit log, unsent changes and findings |
| `src/szsdlc_ui_win95/services/` | The viewer's operations, framework-free: `ViewerService` and its typed refusals; `AssistService` (`assist.py`), which has things drafted by an injected `Assistant` and applies what was reviewed; and each agentic action's contract (`refine.py`) |
| `src/szsdlc_ui_win95/web/` | HTTP: the FastAPI routes (`app.py`), the wire model (`wire_model.py`), the mappers between HTTP and the service (`map_requests.py` in: the write guard, validation, service arguments; `map_responses.py` out: JSON and problems), the hardening middleware (`asgi.py`) and the uvicorn server (`server.py`) |
| `src/szsdlc_ui_win95/server.py` | The composition root: the service, the web app and the server, wired together |
| `src/szsdlc_ui_win95/agent.py` | `--agent`, `--agent-config` and `--agent-check`: joins the agent gateway to the services' `Assistant` |
| `src/agent_gateway/` | Runs one turn of a locked-down Claude Code session, through the Agent SDK, that can only call proposal tools (`assistant.py`): through a program (`process.py`) on this computer (`runners.py`) or another over the system's `ssh` (`ssh.py`), as a config file lists them (`targets.py`). `checks.py` tries each for real |
| `src/szsdlc_ui_win95/export.py` | The static snapshot |
| `src/szsdlc_ui_win95/cli.py` | The `szsdlc-ui-win95` command |
| `src/szsdlc_ui_win95/desktop.py` | The viewer as a desktop app: no console, one copy at a time |
| `src/szsdlc_ui_win95/tray.py` | The desktop app's tray icon: Open, ✦ Agentic actions, About, Quit |
| `src/szsdlc_ui_win95/agent_setup.py` | Agentic actions in the desktop app: the settings file and its template, and the check that turns them on |
| `windows/` | What builds the Windows app: the PyInstaller spec (one folder: Python, szsdlc, the viewer, every licence) and the Inno Setup script that wraps it. Each says at its top how to run it |
| `src/szsdlc_ui_win95/static/` | The frontend |
| `tests/` | Fixture projects are built with szsdlc's own CLI, so they are always valid. `stub_claude.py` stands in for `claude`, so no test needs a model or a key |
