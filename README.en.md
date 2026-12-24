<div align="center">

![episteme: Agentic Memory & Knowledge Vault. Persistent Knowledge Engine for AI Workflows.](https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/banner-episteme.jpg)

<a href="https://github.com/Bajmein/episteme-cli/tags"><img alt="Version" src="https://img.shields.io/badge/version-v0.43.12-8B5CF6?style=for-the-badge"></a>
<a href="https://www.python.org/"><img alt="Python" src="https://img.shields.io/badge/python-3.14+-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54"></a>
<a href="https://github.com/Bajmein/episteme-cli/blob/main/LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-yellow?style=for-the-badge"></a>
<a href="https://github.com/Bajmein/episteme-cli/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Bajmein/episteme-cli/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=CI"></a>
<a href="https://codecov.io/gh/Bajmein/episteme"><img alt="Coverage" src="https://img.shields.io/codecov/c/github/Bajmein/episteme/main?style=for-the-badge&logo=codecov&logoColor=white&label=coverage"></a>

# episteme

**One curated project memory for all your agents.**

<a href="https://github.com/Bajmein/episteme-cli/blob/main/README.md">Español</a> · <b>English</b>

</div>

---

> [!NOTE]
> This is the English translation of the [README in Spanish](https://github.com/Bajmein/episteme-cli/blob/main/README.md). The documents in `docs/` are in Spanish.

## What it is

An AI agent is like a brilliant colleague who arrives every morning remembering nothing about yesterday. **episteme gives it a memory that lasts**: a folder of Markdown notes (the *vault*) with the decisions, lessons and documentation of your projects. Claude Code, agy (Google Antigravity, with Gemini) and GitHub Copilot CLI share the same memories.

| | What it does for you |
| :-- | :-- |
| **Remembers** | Decisions, lessons, errors and preferences, by project |
| **Finds** | Searches the whole vault, ignoring case and accents |
| **Warns in time** | Shows a file's rules before it is edited |
| **Picks up** | Brings back what you were doing after compacting or `/clear` |
| **Saves your plans** | Copies every plan you approve |
| **Keeps things tidy** | Detects duplicates and expired memories; refuses passwords |

**Your notes are your own Markdown files and never leave your machine** (open them with [Obsidian](https://obsidian.md/) or any editor). It only uses the network to install, to check for a new version and with `/episteme-docs:docs`, if you use it.

> [!NOTE]
> **Current version: v0.43.12.** Works on Linux, macOS and Windows. What is new, in the [CHANGELOG](https://github.com/Bajmein/episteme-cli/blob/main/.github/CHANGELOG.md) (in Spanish).

### How it works

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/arquitectura.png" alt="Claude Code (the agent and its hooks) and, if you enable them, agy and Copilot CLI call the episteme servers, which read and write the vault's Markdown notes (memories, documentation, sessions and plans) and keep a search index; Obsidian can open the same vault. The text inside the diagram is in Spanish." width="880">
</p>

episteme is a small program that runs on your machine and is the only door to the vault: it validates what is saved and indexes it for fast search. Agents use it through its tools; in Claude Code, *hooks* also call it automatically at fixed moments, and in agy and Copilot CLI at start and on each message.

| | Claude Code | agy | Copilot CLI | Other MCP client |
| :-- | :-: | :-: | :-: | :-: |
| Tools (search, read, save) | Yes | Yes | Yes | Yes |
| Automations (hooks) | Yes | Partial: welcome and per-message context | Partial: welcome and per-message context | No |

<details>
<summary><b>Quick glossary</b></summary>

| Term | What it means |
| :-- | :-- |
| **Vault** | The folder with all the notes: memories, documentation, sessions and plans |
| **Memory** | A short note with something worth remembering |
| **Tool** | An action Claude asks episteme for: search, read, save |
| **Hook** | An automation of the agent (Claude Code, agy or Copilot CLI) that calls a tool without anyone asking |
| **MCP** | The protocol agents use to connect to programs like episteme |

</details>

## Installation

First you install the `episteme` CLI, once per machine. Then, in each project, you choose the components you want.

| Component | What it adds |
| :-- | :-- |
| `memory` | Memories, session state and plans |
| `docs` | Third-party documentation inside the vault |
| `messages` | Messages between agents |
| `agentic` | Skills and agents for working with several agents and shaping the project |
| `python` | Skills for writing Python |
| `rust` | Skills for writing Rust |
| `git` | Skills for commits, PRs and publishing |
| `channel` | A skill to turn on or off the Discord notices of `episteme-channel`, which is installed separately |

**You need** [uv](https://docs.astral.sh/uv/) (it gets Python if it is missing) and Git.

> [!IMPORTANT]
> The component repos are still private: you need access. `episteme add` downloads them over SSH, with a key registered on GitHub; a credential helper for HTTPS is not enough. You can also install the CLI over SSH, with `git+ssh://git@github.com/Bajmein/episteme-cli@v0.43.12`.

```bash
uv tool install 'git+https://github.com/Bajmein/episteme-cli@v0.43.12'
```

At the root of your project:

```bash
episteme init          # creates the vault and links the project
episteme add memory    # and docs, messages, agentic, python, rust, git or channel, if you want them
```

`add` registers the server, the hooks and the permissions in Claude Code, agy and Copilot CLI, and installs the plugin. Then restart your agent. On Windows it does not install the component: it shows you the command to run.

| To | Command |
| :-- | :-- |
| See the state of the project | `episteme status` |
| Remove a component | `episteme remove <component>` |
| Bring everything up to date | `episteme update` |

Options and special cases are in the [installation guide](https://github.com/Bajmein/episteme-cli/blob/main/docs/instalacion.md#añadir-y-quitar-componentes) (in Spanish). Coming from 0.42, follow [these steps](https://github.com/Bajmein/episteme-cli/blob/main/docs/instalacion.md#pasar-de-la-042-a-la-043-y-volver) (in Spanish).

## Daily use

There are no commands to learn: you use it by talking to Claude.

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/ciclo-memoria.png" alt="Life cycle of a memory in episteme, around the vault: save with remember, find with search and read, warn in time with context, correct with revise and tidy up with /episteme-memory:mantencion. The text inside the diagram is in Spanish." width="720">
</p>

| You | episteme |
| :-- | :-- |
| Start a session | Delivers the rules, the reminders and the key memories |
| Write a message | Suggests the memories that are relevant, also from the sibling projects you declare and from what Claude named in its last reply |
| Say «remember that…» | Saves a memory, unless an almost identical one exists |
| Ask «what did we decide about…?» | Claude searches the vault before answering |
| Claude is about to edit a file | Shows it that file's rules |
| Approve a plan | Saves a copy and says where it is after clearing the context |
| Compact or use `/clear` | Recovers the work state |

For some tasks there are shortcuts:

| Shortcut | What for |
| :-- | :-- |
| `/episteme-memory:sesion` | Save where you are (`guardar`) and pick it up (`retomar`) |
| `/episteme-memory:mantencion` | Review duplicates, contradictions and expired memories with you |
| `/episteme-memory:reminder <text>` | Leave a reminder for a date or, without one, for the next session |
| `/episteme-docs:docs [suite]` | Update the third-party documentation |
| `/episteme-messages:messages` | Write to another session and read what arrived |
| `/episteme-agentic:agentic-scaffold` | Create or review `README.md`, `CLAUDE.md`, `CHANGELOG.md`, `.github/`, the rules and `.gitignore` |
| `/episteme-agentic:git-convenciones` | Write commits, PRs and issues in a common format |

Each shortcut comes with its component. agy and Copilot CLI get the welcome and per-message context, without the other automations.

When a session opens in agy or Copilot CLI, episteme tells you if a component is missing or a new version is out (in Claude Code that notice does not appear yet); `episteme update` installs it and resyncs your projects.

If you enable `[messages]` in `episteme.toml`, Claude Code agents can receive messages from other agents even while idle: a waiting hook wakes them when one arrives ([messages between agents](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md#mensajes-entre-agentes-messages), in Spanish). agy gets them at the start of each model call and at the end of the turn; waiting for them while idle is optional (`agy_wait_seconds`, see [messages in agy](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md#mensajes-en-agy), in Spanish). Copilot CLI gets them with each of your messages and after each tool, but not while idle ([messages in Copilot CLI](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md#mensajes-en-copilot-cli), in Spanish). When disabled, it does nothing.

Under the hood, each component brings its tools: `memory`, those to search, read, save, correct, review, get context, and handle plans and sessions; `docs`, those for the documentation; and `messages`, the one for messages between agents. Each memory has a type (decision, rule, lesson…) and a priority from 1 to 5; priority-5 memories are the rules Claude sees at the start. Detail in [Tools and memories](https://github.com/Bajmein/episteme-cli/blob/main/docs/tools.md#memorias) (in Spanish).

<details>
<summary><b>What the hooks do in each session</b></summary>

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/hooks-sesion.png" alt="Sequence of the day-to-day: with each message, before and after using a file and when approving a plan, a Claude Code hook calls an episteme tool, which answers with the welcome, memories or rules, or saves a copy of the plan in the vault. The text inside the diagram is in Spanish." width="880">
</p>

Hooks never block Claude or decide for it: they only bring it context. With `[messages]` on there are two exceptions, which make the agent go on and never stop it: agy's `Stop` returns `decision: "continue"` so that it reads a new message or an unanswered urgent one, and Copilot CLI's `agentStop` returns `decision: "block"` so that it attends to an urgent one before stopping. Configuration in [Hooks](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md) (in Spanish).

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/compactar-clear.png" alt="Sequence showing how the work state survives /compact and /clear: when compacting, the summary writes the state up to date and episteme saves it; it brings it back with the welcome when starting again, and after /clear the extractor agent updates it in the background. The text inside the diagram is in Spanish." width="880">
</p>

When compacting, episteme saves the work state; in a new session you pick it up with `/episteme-memory:sesion retomar`. Detail in [Session state](https://github.com/Bajmein/episteme-cli/blob/main/docs/sesion.md) (in Spanish).

</details>

## Limits

- **It searches by words, not by meaning.** «marketing» does not find «mkt»: that is why each memory carries `keywords` with synonyms. With bge-m3 and 147 real queries, only 3 found anything new ([measurement](https://github.com/Bajmein/episteme-cli/blob/main/docs/desarrollo.md#medir-si-los-embeddings-aportan), in Spanish).
- **It warns, it does not force.** The rules arrive in time, but Claude can ignore them.
- **It does not tidy itself.** Merging and resolving contradictions is for you to approve, with `/episteme-memory:mantencion` ([Maintenance](https://github.com/Bajmein/episteme-cli/blob/main/docs/mantencion.md), in Spanish).
- **The password filter is not perfect.** It knows the usual formats: do not dictate secrets. What is treated as data and what is an accepted limit is in [Security](https://github.com/Bajmein/episteme-cli/blob/main/docs/seguridad.md) (in Spanish).

## Documentation

All in Spanish.

| Document | Contents |
| :-- | :-- |
| [Installation](https://github.com/Bajmein/episteme-cli/blob/main/docs/instalacion.md) | The CLI, the components, agy and Copilot CLI |
| [Configuration](https://github.com/Bajmein/episteme-cli/blob/main/docs/configuracion.md) | Arguments, variables, `episteme.toml`, and the `episteme init` (vault and project), `status` and `config` commands |
| [Tools and memories](https://github.com/Bajmein/episteme-cli/blob/main/docs/tools.md) | The tools, the memories and the errors |
| [Session state](https://github.com/Bajmein/episteme-cli/blob/main/docs/sesion.md) | Picking up the work after compacting or `/clear` |
| [Plans](https://github.com/Bajmein/episteme-cli/blob/main/docs/planes.md) | The copy of each plan |
| [Documentation suites](https://github.com/Bajmein/episteme-cli/blob/main/docs/documentacion.md) | Third-party documentation in the vault |
| [Hooks](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md) | Configuration and permissions |
| [Security](https://github.com/Bajmein/episteme-cli/blob/main/docs/seguridad.md) | What is data and what is an order, defences and accepted limits |
| [Maintenance](https://github.com/Bajmein/episteme-cli/blob/main/docs/mantencion.md) | Archiving, backup and review |
| [OMEGA migration](https://github.com/Bajmein/episteme-cli/blob/main/docs/migracion-omega.md) | Bringing over the OMEGA memories |
| [Development](https://github.com/Bajmein/episteme-cli/blob/main/docs/desarrollo.md) | Tests, lint, CI and release |
| [CHANGELOG](https://github.com/Bajmein/episteme-cli/blob/main/.github/CHANGELOG.md) | Changes in each version |

## License

[MIT](https://github.com/Bajmein/episteme-cli/blob/main/LICENSE), © 2026 Kenno ([benjamincriado.dev](https://benjamincriado.dev/episteme/)).
