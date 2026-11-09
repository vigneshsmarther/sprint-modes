# Sprint Modes Kit: /autosprint and /autopixel

Two no-approval sprint modes for Claude Code, built for the Eatspot project (`D:\tablebooking`), November 2026.
Each mode is a Python driver that runs a whole micro-sprint (plan, build, review, fix, merge, rating) with
several AI models, and stops only when a gate fails.

| Mode | Use for | Driver | Guide |
|---|---|---|---|
| /autosprint | Track A: Laravel API + admin (backend sprints S / W) | `kit\tools\autosprint.py` | [guides\autosprint.md](guides/autosprint.md) |
| /autopixel | Track B / C: HTML design -> Flutter screens on sample data | `kit\tools\autopixel.py` | [guides\autopixel.md](guides/autopixel.md) |

New laptop or new project: [guides\setup.md](guides/setup.md), then [guides\opencode-setup.md](guides/opencode-setup.md)
(providers, model ids, agents, the Deep AI Code bridge).

## How the framework fits together
```
You (PowerShell or a Claude Code session)
  └─ python tools\<mode>.py run <ids>          the driver: one process per run, prints one line per step
       ├─ claude -p  (Sonnet / Opus / Haiku)   main account ($200) or claude2 ($20) via CLAUDE_CONFIG_DIR
       ├─ opencode run --agent cc-worker -m provider/model#variant
       │     ├─ opencode-go  (Beam Free, DeepSeek, Muse Spark)
       │     └─ deepai       (GPT 6 Luna)  ->  local bridge 127.0.0.1:8799  ->  DeepAI Code app
       ├─ tools\sprint_runner.py               one worker session per task, VERIFY, after-checks, retries
       ├─ tools\pixel_review.py / ultrasprint   review, fix, gates
       └─ git                                   sprint branch, commits by name, local merge (never push main)
Rules the models read: AGENTS.md, docs\sprints\README.md, the lessons files, the progress file, the SKILL.md.
```

## What is in this folder
| Path | What |
|---|---|
| `README.md` | This file |
| `guides\autosprint.md` | Full autosprint guide: steps, models, accounts, commands, gates, outputs |
| `guides\autopixel.md` | Full autopixel guide: steps, models, accounts, commands, gates, outputs |
| `guides\setup.md` | Install, accounts, paths to change, smoke tests |
| `guides\opencode-setup.md` | OpenCode providers (OpenCode Go, Deep AI Code), the bridge, model ids and variants, agents, known pitfalls |
| `kit\opencode\` | `opencode.template.json` (provider config without keys) and `deepai-bridge\deepai_bridge.py` |
| `kit\tools\` | The drivers, their helpers and their tests (no model calls in tests) |
| `kit\.claude\skills\` | The Claude Code skills (`/autosprint`, `/autopixel`, and the ones they build on: `/ultrasprint`, `/run-pixel-sprint`, `/plan-sprint`, `/run-sprint-oc`) |
| `kit\.claude\agents\` | Claude Code subagents the drivers start (draft-checker, drafter, reviewer, tester, design-reader) |
| `kit\opencode-agents\` | OpenCode agents (cc-worker, cc-drafter, cc-reviewer); copy to `~\.config\opencode\agents\` |
| `kit\AGENTS.md` | The project's main agent rules (golden rules, sprint method, git rules) |
| `kit\docs\sprints\` | Sprint rules (`README.md`), Track A worker lessons (`worker-lessons.md`), drafter rules (`drafter-backend.md`, `drafter-app.md`), app visual review rules, autosprint ratings |
| `kit\docs\quality\testing.md` | Test rules the workers and the tester follow |
| `kit\docs\research\` | The autosprint research paper (md + pdf) |
| `kit\docs\autosprint-local\` | Autosprint's local logs: per-run mode ratings and the flow gaps list (`GAPS.md`) |
| `kit\track-docs\customer\`, `restaurant\` | Per track: app worker lessons, app visual lessons, autopixel ratings, and the progress file (its loop rules) |
| `kit\VERSION.txt` | The project commit the kit was copied from |
| `refresh.ps1` | Copies the newest files from the project into `kit\` (the guides are not touched) |

## Keep it up to date
```powershell
powershell -ExecutionPolicy Bypass -File D:\sprint-modes\refresh.ps1          # copy only
powershell -ExecutionPolicy Bypass -File D:\sprint-modes\refresh.ps1 -Push    # copy, commit and push to GitHub
```
GitHub (private): https://github.com/vigneshsmarther/sprint-modes
Then check the model tables in the two guides against `kit\.claude\skills\*\SKILL.md` (the SKILL files are always the newest truth).

## Sharing
No keys, passwords or tokens are in this folder: OpenCode keys stay in `~\.local\share\opencode\auth.json` and
Claude logins in `~\.claude` / `~\.claude-account2`; the config template has placeholders only. The drivers name the owner's paths (`D:\tablebooking`,
`~\.claude-account2`, `C:\src\flutter-3.44.1`); `guides\setup.md` lists every one to change.
