# szsdlc-ui-win95

A browser viewer for [szsdlc](https://github.com/stephen-zhao/szsdlc) projects,
styled like a 1995 desktop and built around one rule: **it names no entity
type.** Every window is assembled from what a project's types can *do* (their
capability flags, fields, workflow and relations), so a project that renames or
replaces all of its types still gets a full viewer.

It reads every project through szsdlc itself: backend resolution, the merged
config, the entity store, the relation graph and the derived attributes. There
is no second loader to drift from the real one.

## Install and run

On Windows there is a [setup program](#on-windows-without-python) that needs no
Python. Everywhere else, or for the command, Python 3.12+:

```sh
pip install zhaostephen-szsdlc-ui-win95     # or: uv tool install zhaostephen-szsdlc-ui-win95

cd my-project && szsdlc-ui-win95 --open      # this project, and every project sdlc store szsdlc has recorded
```

It serves `http://localhost:8095/`, on loopback only. It changes a project only
when you edit it, and only through szsdlc's own operations (`--read-only` turns
editing off).

**What opens by default:** every project sdlc store szsdlc has recorded (git
clones and `dir` directories), plus the project you are standing in, if any.
Projects named on the command line open beside them. `--no-registered` opens
only the projects named, or the current directory. A plain folder opened with
File → Open project… is still forgotten on restart unless you use
`--projects-file`. `--export` never adds recorded stores: a snapshot holds only
what the command line names.

Other ways to run it:

```sh
szsdlc-ui-win95 ~/code/app ~/code/lab                 # several projects in one viewer
szsdlc-ui-win95 https://github.com/org/tracker.git    # a project kept in a git repository
szsdlc-ui-win95 ~/sdlc-store::~/code/app              # ~/code/app is the project asset root, for its documents
szsdlc-ui-win95 --no-registered                       # only the current project, not the recorded stores
szsdlc-ui-win95 --projects-file ~/.config/szsdlc/viewer.yml   # remembered projects
szsdlc-ui-win95 ~/code/app --export app.html          # one self-contained HTML snapshot
szsdlc-ui-win95 --port 0                              # any free port
szsdlc-ui-win95 --read-only                           # look, never edit
szsdlc-ui-win95 --agent                               # with agentic actions (✦), see below
szsdlc-ui-win95 --agent-config ~/.config/szsdlc/agents.toml   # the same, run on another computer over SSH
```

A project can be opened from **any location, whatever backend keeps it**: on
the command line, in the projects file, or with File → Open project…:

- **a folder on this computer**: a project, or any folder inside one. When a
  repository's settings select a `git` or `dir` sdlc backend, the project sdlc
  store dir it names is used (created or cloned if needed), and the repository
  becomes the **project asset root**, where documents outside the project sdlc
  root are found;
- **a repository URL** holding the project (`https://host/org/repo.git`,
  `git@host:org/repo.git`, optionally `#branch`). It is cloned the first time,
  exactly as szsdlc's git backend clones it.

**Asset roots are filled in for you.** szsdlc records every project asset
root that has used a project, so a project opened by URL, or from its project
sdlc store dir, finds its asset roots without being told. A project can have
several (one tracker shared by two repositories): About and My Projects list
them all, one that no longer exists is shown as missing, and a document
outside the project sdlc root is found in whichever asset root holds it (the
first, for a path several hold). `LOCATION::ASSET_ROOT` and the Open project
field still name one szsdlc has not seen yet; it is searched first, and it is
the only one `--projects-file` saves. Opening the viewer from inside an asset
root szsdlc has linked opens its project, even with no `.szsdlc/` above it.

A document is labelled by the root it comes from: **SDLC** (the project sdlc
root, with the records) or **Assets** (a project asset root). These are the
words of szsdlc's glossary.

Opening a project it already has brings a clone up to date, but only when that
clone has nothing unsent; otherwise the clone is shown as it is. Viewing never
writes to a project.

**Editing** is always on, where the data is shown, on an item's page:

- **Status:** the status button lists the moves the workflow allows from
  here, each with its gate ("needs plan.md"). Other… picks any declared
  status, and asks for a reason, because the move skips the workflow. Where a
  workflow's steps have phases, statuses are shown by szsdlc's label ("To
  design"), with the stored value (`design.queued`) in the tooltip, and the
  moves are in words: "Assign for designing…" and "Start designing…" ask who
  takes the item, and "Finish designing" ends the step.
- **Assignment and Review:** the item's page shows who holds the item, and who
  is reviewing it, their verdicts and the commits these cover. **Assign…** and
  **Let go…** change the holder; **Review it…**, **Verdict…**, **New
  commits…** and **Leave…** take an item through a review. szsdlc decides who
  may, and moves the item when the last verdict is in. It sends each of these
  at once, together with any unsent changes, so that others see it.
  **Waiting for the owner**, in the tree, holds the items in a step whose
  `holder` is the owner, such as a merge.
- **Tags:** × removes a tag, and + Tag adds one, suggesting the project's
  tags.
- **Fields:** the pencil beside a declared field opens an editor of its kind:
  a date, a number, a choice, yes/no or text. A list or nested value is
  edited by hand.
- **Capture:** Alt+I, **New…** on the Inbox toolbar (and on an intake type's
  folder), Capture… in the Start menu and the taskbar's project menu, or
  New… on the right-click menu of those folders and the desktop. Each opens a
  plain-text editor: the first line is the summary, the rest its detail. It
  captures into the type the project marks `intake` (asking which when there
  are several), keeps a draft per tab across a reload, and asks before
  discarding text.
- **Refine:** **Refine…** on an idea's page, or on its right-click menu,
  turns it into work: pick the type, edit the title, and optionally choose a
  parent. szsdlc makes the new item, marks the idea refined, and links the
  parent. If it refuses the link, the new item stays and the refusal says
  how to fix it. A dropped idea offers no Refine….
- **Drop:** **Drop…** on an item's page, or on its right-click menu,
  abandons it with a reason, for any item whose workflow has an abandoned
  status. The dialog names the status it moves to and stays disabled until
  there is a reason. szsdlc makes the move through the same checks as a status
  change, takes a scheduled item off the roadmap, and keeps the reason with
  the item.

- **Schedule:** an item its project requires on a roadmap, and that is on
  none, offers **Schedule…**: pick the horizon and the position (and the
  roadmap, when there are several).

**An edit is never blocked for what it leaves to finish.** The status menu says
when a move will leave an item to be scheduled ("needs a roadmap slot"), or is
refused until it is ("schedule it first"), and
the item's page lists its `szsdlc validate` findings under the header, the ones
the last change left first, each with a button for its next step or szsdlc's
own fix. Send changes names the project's errors before sending, and still
sends them.

Every edit is one of szsdlc's own operations, so a gate refuses exactly as the
CLI would, with its remedy, and nothing is written. Each edit names the version
of the item it was made on. If the item changed since (an agent, the CLI, a
refresh), the viewer says **This item changed on disk. Reload?** and overwrites
nothing. After each edit the tray shows `szsdlc validate`'s count, and the
**Findings** window lists each finding with its fix.

Edits are written to the copy on this computer at once. For a project kept in
git they are **unsent changes**: a tray icon and a `*` in the title show them,
and clicking the icon lists them. **File → Send changes** (or the tray's menu)
runs `szsdlc sync` once, so all of them become one record. A failed send keeps
them, and leaving the page with changes unsent asks first. A project kept in a
folder here has nothing to send: the folder is the project.

**Text typed and not saved yet** (a new idea, a reason, a field, a tag, a
Refine…) counts as unsaved work too, as a **draft**. The tray lists the drafts
of the project on screen, Shut down names every one, and leaving the page asks
first. Switching project says when it hides a draft, and the project switcher
marks the projects that hold one.

A field or a tag being typed on an item's page **stays there** while the page is
drawn again, by another edit, a refresh, or a save that was refused, and when
its window goes to another item and back. If the field was changed elsewhere
meanwhile, the page says to what: OK saves yours over it, Cancel takes theirs.
If the field or the item is gone, the page shows the text, to copy or discard.

**Refresh** (View → Refresh, F5, or the taskbar's project menu) takes the sdlc
backend's latest, through szsdlc's own `refresh`. It sends nothing
and merges nothing, and every open window redraws in place. A project kept in a
folder here is simply read again. If the copy has unsent changes, Refresh asks
before replacing them, and szsdlc keeps what it replaces.

The project on screen also **refreshes itself in the background**, every minute
by default. The ▾ beside the Refresh button sets how often (Off, 30 seconds, 1
minute or 5 minutes, per browser, the same in every window) and shows it, `1m`,
while it is on. It only runs while the tab is visible, and a project
you switch to is refreshed once on arrival. A background refresh never replaces
unsent changes: it skips the project and says so in the status bar. It redraws
only when something arrived, and never in the middle of a drag, an open menu or
typing. It also backs off, up to 15 minutes, while it cannot reach where the
project is kept.

## Agentic actions (✦)

Off unless you turn them on. **✦ marks every action that an agent does part
of**; everything without it is plain szsdlc.

**✦ Refine…**, beside Refine… on an idea's page and right-click menu, has an
agent draft the work an idea should become:

1. Say what you want from it, or nothing, and press **✦ Draft**. A draft can
   take a minute; the window can be moved aside or minimised meanwhile.
2. Review the items it proposes: one, or several when the idea holds separate
   pieces of work. Change the type, title, parent, tags, drafted fields or text
   yourself, remove an item, or ask for a change with **✦ Reply**, which sends
   your edits along.
3. Press **Apply**. szsdlc makes the items, each recorded as refined from the
   idea, and they are unsent changes like any other edit.

**The agent only proposes.** Nothing is written before Apply, and it has no
tools of its own: no shell, no files, none of your Claude Code settings,
plugins or hooks. **Stop**, or closing the window, ends its turn.

**Your draft is kept until it is made.** If the idea changed since the draft
was made, Apply makes nothing and says so. If szsdlc refuses a step part way,
the window says what was made and keeps the rest, for you to correct and apply
again. After the viewer restarts, a reply goes on from the draft as you edited
it.

### Turning them on

They need the `agent` extra, which brings the
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) and its
own `claude` program (over 300 MB), and Claude Code set up on the computer the
viewer runs on, or on [another one](#claude-code-on-another-computer) it can
reach over SSH. **If you already use Claude Code there, that is enough: no API
key is needed.**

```sh
pip install 'zhaostephen-szsdlc-ui-win95[agent]'     # or: uv tool install 'zhaostephen-szsdlc-ui-win95[agent]'

szsdlc-ui-win95 --agent                # Claude Code on this computer
szsdlc-ui-win95 --agent --agent-check  # try it for real first: what works, and how to fix what does not
```

- **It runs Claude Code as you have it set up:** your own login, or an API key
  or cloud provider set in
  [environment variables](https://code.claude.com/docs/en/authentication), and
  a draft counts as your own use of it. Its settings files are not read.
- **`--agent CLAUDE`** runs a `claude` program you name instead. Put projects
  before it, or `--` between them: `szsdlc-ui-win95 ~/code/app --agent`.
- **Credentials are Claude Code's business.** The viewer never asks for, reads
  or stores any: Claude Code uses what it finds on the computer it runs on. If
  it finds none, the window says so, and where to log in.
- **Use your own, for yourself.** Anyone who can reach the viewer drafts with
  that login, so do not combine an agent with a `--host`
  others can reach. Anthropic's
  [terms](https://code.claude.com/docs/en/legal-and-compliance) also do not
  allow running other people's requests on your Claude plan.
- **What is sent to the model:** the idea (title, text and tags), what you
  write and the draft as you edited it, the project's types, the tags in use,
  and the ID and title of each open item that could be a parent. No other
  item's text. Claude Code keeps its own transcript on that computer, as for
  any session.
- **In the Windows app** they are [set up from its icon](#agentic-actions-in-the-windows-app)
  instead, and need nothing more installed for SSH.
- **Not with `--read-only`.**

### Claude Code on another computer

The viewer can run on one computer and Claude Code on another, over your own
`ssh`. The other computer needs only Claude Code and a login to it: no szsdlc,
no viewer and no API key. It can be Linux, a Mac or WSL, with sh, bash, zsh or
fish as your shell. The viewer's own can also be Windows, whose OpenSSH client
is enough.

1. **Make SSH work without asking anything.** From the viewer's computer, in a
   terminal:

   ```sh
   ssh buildbox
   ```

   Accept its host key the first time. If it asks for a password, set up a key
   (`ssh-keygen`, then `ssh-copy-id buildbox`). A key with a passphrase has to
   be in your SSH agent (`ssh-add`), since the viewer cannot ask for it. The
   viewer always makes its own connection, never one shared by `ControlMaster`.
2. **Log in to Claude Code there, in that same SSH session:** run `claude`,
   then `/login`, and open the link it shows in any browser. On a Mac, do this
   even if you use Claude Code at its own screen: that login is in the
   Keychain, which can be locked for SSH.
3. **List it in a file** on the viewer's computer, for example
   `~/.config/szsdlc/agents.toml`:

   ```toml
   [targets."build box"]     # the name you will see in the viewer
   kind = "ssh"
   host = "buildbox"         # as you give it to ssh: a name from ~/.ssh/config, or user@host
   ```

4. **Check it.** This connects, runs two short turns, and says for the first
   step that fails how to fix it. It leaves out host names, addresses, paths
   and your name, so you can pass the output on; look it over first.

   ```sh
   szsdlc-ui-win95 --agent-config ~/.config/szsdlc/agents.toml --agent-check
   ```

5. **Start the viewer** with the same option, without `--agent-check`. The ✦
   window's status bar names the computer that will answer.

The file can hold more:

```toml
default = "build box"        # where agentic actions run; the first target when left out

[targets."build box"]
kind = "ssh"
host = "buildbox"
claude = "~/bin/claude"      # its program, if a login shell there does not find it
directory = "~/work"         # where it starts; the home directory when left out

[targets."this computer"]
kind = "local"               # claude and directory can be set here too

[features]
refine = "this computer"     # one action elsewhere than the default
```

- **Nothing is chosen by a request.** The browser learns a target's name, never
  its host, and cannot name another host or program.
- **It ends with your work.** Stop, or closing the window, ends Claude Code
  there too, within seconds. So does a lost connection once that computer
  notices, and a turn there never runs longer than six minutes.
- **Your drafts travel over that SSH connection,** and Claude Code keeps its
  transcript on the computer it runs on.

## On Windows, without Python

For 64-bit Windows 10 or 11. It installs for you alone, so it asks for no
administrator rights.

1. Download `szsdlc-ui-win95-setup-X.Y.Z.exe` from the newest of the
   [releases](https://github.com/stephen-zhao/szsdlc-ui-win95/releases).
2. Run it. The program is not signed yet, so Windows may say **Windows
   protected your PC**: choose **More info**, then **Run anyway**.
3. Start **szsdlc Viewer** from the Start menu. It opens in your browser, and
   an icon beside the clock shows it is running: click it to open the viewer
   again, or right-click it for **About** and **Quit**. Closing the browser tab
   does not stop it.

It opens every project szsdlc has recorded on this computer. For any other, use
File → Open project…. **A project kept in a git repository needs
[Git for Windows](https://git-scm.com/downloads/win)**; My Projects lists
whatever could not be opened, with the reason and the fix.

To check the download, compare it with the `.sha256` file beside it. In
PowerShell, in the download folder, this prints `True` when it arrived intact:

```powershell
$f = "szsdlc-ui-win95-setup-X.Y.Z.exe"; (Get-FileHash $f).Hash -eq (Get-Content "$f.sha256").Split()[0]
```

- **Upgrade:** run the newer setup program. It stops the running copy first.
- **Uninstall:** Settings → Apps. Your projects and szsdlc's records stay.
- **Its own szsdlc:** the app carries one, and tells you once if the `szsdlc`
  command on your computer is a different version.
- **If it does not start:** the log is
  `%LOCALAPPDATA%\szsdlc-ui-win95\viewer.log`.

### Agentic actions in the Windows app

[Agentic actions (✦)](#agentic-actions-) are off until you set them up. The app
runs the Claude Code you already use, on another computer over SSH or on this
one, with no API key. It does not bring Claude Code with it.

1. **Get Claude Code ready where it will run:**
   - **On another computer:** in a Command Prompt here, run `ssh buildbox` with
     that computer's name. Accept its host key the first time. In that same
     window, run `claude`, then `/login`. SSH has to connect without asking for
     anything. If your key has a passphrase, start the **OpenSSH Authentication
     Agent** service (it is off by default) and run `ssh-add` once.
   - **On this computer:** install Claude Code's
     [native program](https://code.claude.com/docs/en/setup). The one npm
     installs is a script the app cannot use. Then run `claude`, and `/login`.
2. **Say where:** right-click the viewer's icon beside the clock, and choose
   **✦ Agentic actions → Settings…**. A file opens in Notepad with an example
   for each case. Remove the `#` before the lines of one, change the names, and
   save.
3. **Choose ✦ Agentic actions → Check and turn on…**. It tries them for real,
   with two short turns, then shows what worked, and how to fix what did not. If
   everything worked, ✦ is on, and the viewer opens again to show it.

They stay on after a restart or an upgrade. To change them, edit the settings
and check again; a check that fails leaves them as they were. To turn them off,
put the `#` back and check. The file is
`%LOCALAPPDATA%\szsdlc-ui-win95\agents.toml`, and can hold
[everything `--agent-config` can](#claude-code-on-another-computer).

## What it does

- **Editing through szsdlc:** status, tags and fields on an item's page, with
  gates, forced moves and stale writes refused as the CLI refuses them; unsent
  changes are listed in the tray and sent with File → Send changes.
- **Agentic actions,** when turned on: ✦ Refine… has an agent draft what an idea
  should become, for you to edit and apply. See
  [Agentic actions](#agentic-actions-).
- **One viewer, many projects.** A project button on the taskbar switches
  between them. Each project keeps its own windows, and File → Open project…
  adds one at runtime (`--no-open` turns that off).
- **Explorer windows, as many as you like.** Each has a tree, Back, Forward
  and Up, and an address bar that is a breadcrumb or, when clicked, a typed path
  (`szsdlc:\Epics\EPIC-0007`, or just `wi-29`). The tree nests items under the
  configured parent relation and gives each tag a folder; its pane is resizable.
- **Items are pages.** Their tabs follow traits: Children for a parent,
  Overview (the description beside details, derived attributes and
  connections), a checklist view of the progress artifact, one tab per Markdown
  artifact, a node-and-edge relations graph, and documents in tree, out of tree
  and on the web.
- **Every collection has three views,** Details, Board and Graph. The board
  groups by status, type, parent, roadmap horizon, tag or any declared field;
  the roadmap is a board grouped by horizon, with dependency arrows. By status
  it has a column per workflow step, with the step's phases as groups inside;
  where there are phases, all three views can be narrowed to a step, a phase or
  both.
- **Hide closed,** everywhere in a window: every item in a status declared
  `terminal` (done, dropped and the like).
- **Markdown, properly.** GitHub-flavoured Markdown, sanitised, with heading
  anchors, ID auto-linking, a Rendered/Source toggle and Copy raw on every
  document.
- **Context menus,** as in Windows 95: right-click, Shift+F10, the Menu key or
  a long press on an item, folder, document, relation, tab, breadcrumb, window
  title or the desktop. Menus offer Open in new window, Copy ID, Copy link and
  Properties, and Alt+Space opens a window's own menu. Text fields and document
  text keep the browser's menu. A copied link opens what it names:
  `#<project>--WI-0029`, `#<project>--type:EPIC`, `#<project>--doc:store:<path>`.

## API

The server is a thin JSON API over szsdlc, served by FastAPI on uvicorn; see
the docstring of [`server.py`](src/szsdlc_ui_win95/server.py) for the routes,
or `/api/openapi.json` on a running viewer for the API described. The centrepiece is
`/api/p/<project>/schema`, the **schema descriptor**: each type's flags, fields,
workflow (states with `terminal`, `abandoned` and gates), artifacts, derived
attributes and relations, as szsdlc resolved them.

Edits are `POST /api/p/<project>/entities/<ref>/set`, `…/tag`, `…/untag` and
`…/schedule`, each
with the item's `hash` as `expect`, and `POST /api/p/<project>/send`. They need
the launch token in the page, like every write. A refusal is
`application/problem+json` with szsdlc's own refusal as data under `refusal`:
409 for a stale write, 422 for a gate, 400 for bad input, 404 for an unknown
item.

`agentic` in `/api/meta` says whether agentic actions can be used, and
`agents` names, for each one, the computer that answers. They are
`POST …/entities/<ref>/assist/<action>` (a draft; `refine` is the one there is)
and `POST /api/p/<project>/assist/<session>/reply` (a change to it), which write
nothing, and `POST …/entities/<ref>/assist/<action>/apply`, which does what the
reviewed `draft` says. A turn answers when it ends, a client that goes away ends
it, and 502 means the agent did not answer. When a step is refused part way,
`left` in the answer to apply is what to correct and send again.

## Develop

```sh
uv sync --all-extras --dev
make test            # pytest: API, security, export and frontend checks
make test-coverage
make serve           # run against the project above the current directory
```

The frontend is plain HTML, CSS and JS in
[`src/szsdlc_ui_win95/static/`](src/szsdlc_ui_win95/static/), with no build step;
`marked` and `DOMPurify` are vendored with their licences.

## Releasing

The same scheme as the other stephen-zhao Python repositories:

- Every push to `main` runs **Bump Version**. It bumps the part named by the
  merged pull request's label (`bumpversion=major|minor|patch|none`; no label
  means patch), commits `Bump version: X → Y` and tags `vY`.
- That run triggers **Publish to PyPI**, which builds the one new tag, checks
  that the tag, the tree's `current_version` and every artifact agree, publishes
  through PyPI trusted publishing, and creates a GitHub pre-release.
- It also builds the Windows setup program from the same tag, installs,
  upgrades and uninstalls it on a real Windows (`windows/smoke.py`), and
  attaches it to the release with its SHA-256, naming the szsdlc it bundles in
  the release notes. If that part fails, the package is still published; re-run
  the failed jobs to attach it.
- To publish an existing tag by hand, run Publish with `workflow_dispatch` and
  name the exact tag.

## Where the work is tracked

This repository's SDLC lives in
[szsdlc-szsdlc](https://github.com/stephen-zhao/szsdlc-szsdlc), alongside
szsdlc's own: [`.claude/settings.json`](.claude/settings.json) points szsdlc's
`git` backend at it. The design and its rationale are **SPK-0005** there.

## Licence

MIT. See [LICENSE](LICENSE).
