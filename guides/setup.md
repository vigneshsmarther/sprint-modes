# Setup on a new laptop or a new project

## 1. Install
| Tool | Used for | Check |
|---|---|---|
| Git for Windows (+ Git Bash) | branches, worktrees, merges | `git --version` |
| Python 3.11+ with `numpy` and `Pillow` | the drivers; `visual_diff.py` needs numpy + Pillow | `python -c "import numpy, PIL"` |
| Claude Code CLI | Sonnet / Opus / Haiku calls (`claude -p`) | `claude --version` |
| OpenCode CLI (v2.2+) | Beam, GPT 6 Luna, DeepSeek, Muse sessions | `opencode --version`, `opencode models` |
| Flutter 3.44.1 | autopixel builds and golden tests | `C:\src\flutter-3.44.1\bin\flutter --version` |
| GitHub CLI `gh` | autosprint starts CI | `gh auth status` |
| PHP / Composer / MySQL | autosprint (Laravel tests) only | see the project's docs |

## 2. Accounts
- **claude** (main, $200 plan): `claude` logged in normally (`~\.claude`).
- **claude2** ($20 plan): a second config folder `~\.claude-account2`. Log in once with
  `$env:CLAUDE_CONFIG_DIR="$HOME\.claude-account2"; claude` and then `/login`.
- **OpenCode providers**: `opencode-go` (Beam Free, DeepSeek, Muse Spark) and `deepai` (Deep AI Code: GPT 6 Luna,
  through a local bridge). Full steps: [opencode-setup.md](opencode-setup.md).
  Check the ids exist: `opencode models | Select-String "beam-free|gpt-6-luna|deepseek-v4.1-flash|muse-spark"`.
- **Deep AI Code**: the DeepAI Code desktop app open and signed in, and the bridge running, after every reboot.
- **GitHub CLI**: `gh auth login` (autosprint pushes sprint branches and starts CI).

## 3. Copy the kit into the project
| From `kit\` | To |
|---|---|
| `tools\*.py` | `<project>\tools\` |
| `.claude\skills\*` | `<project>\.claude\skills\` |
| `.claude\agents\*` | `<project>\.claude\agents\` |
| `opencode-agents\*.md` | `%USERPROFILE%\.config\opencode\agents\` |
| `opencode\opencode.template.json` | merge into `%USERPROFILE%\.config\opencode\opencode.json` |
| `opencode\deepai-bridge\deepai_bridge.py` | `%USERPROFILE%\.config\opencode\deepai-bridge\` |
| `docs\sprints\README.md` | `<project>\docs\sprints\` (the sprint rules the prompts name) |

The prompts also name project files: `AGENTS.md`, `docs/plan/progress*.md`, `docs/sprints/*-lessons.md`,
`design/<app>/screens/*.html`. A new project needs the same structure (see the Eatspot repo).

## 4. Paths to change for another machine or project
| File | Setting | Now |
|---|---|---|
| `tools\autopixel.py` | `TRACKS` folders, branches, apps, progress files | `D:/tablebooking-customer` (B), `D:/tablebooking-restaurant` (C) |
| `tools\autopixel.py`, `sprint_runner.py` | `FLUTTER_BIN` | `C:/src/flutter-3.44.1/bin` |
| `tools\sprint_runner.py` | `ACCOUNT2` (claude2 folder), `CLAUDE` (claude.exe), `QODER` | `~/.claude-account2`, `~/.local/bin/claude.exe` |
| `tools\sprint_runner.py` | `WORKERS` (model id per worker name) | `luna` = `deepai/gpt-6-luna#high`, `beam`, `muse`, `haiku2xhigh`, ... |
| `tools\pixel_review.py` | `CLAUDE`, `TRACK_BRANCH`, `FIX_MODEL` | `deepai/gpt-6-luna#high` |
| `tools\review_shots.py` | `APP`, `DESIGN_NAME` (set per track by the sprint letter) | `customer_app` / `restaurant_app` |
| `tools\ultrasprint.py`, `ds_draft.py` | `DRAFTS` folder | `D:/sprint-drafts/sadath` |
| `tools\autosprint.py` | `CHECK_TOOLS` repo path | `D:/tablebooking` |
| `opencode-agents\cc-worker.md` | default model | `opencode-go/deepseek-v4.1-flash` (the drivers pass `-m`) |

The track folders are git worktrees of the main repo:
`git worktree add D:\tablebooking-customer track/customer-ui`.

## 5. Smoke tests (no model calls)
```powershell
cd <project>
python tools\test_autopixel.py      # 34 tests
python tools\test_sprint_runner.py
python tools\test_autosprint.py
python tools\test_ultrasprint.py
python tools\autopixel.py preflight <next id>
```
Live model check (one short call): run `opencode run --agent cc-worker -m deepai/gpt-6-luna#high "Reply OK"`
from the track folder and confirm the reply.
