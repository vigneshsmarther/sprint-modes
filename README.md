# Sprint Modes Kit: /autosprint and /autopixel

Two no-approval sprint modes for Claude Code, built for the Eatspot project (`D:\tablebooking`), November 2026.
Each mode is a Python driver that runs a whole micro-sprint (plan, build, review, fix, merge, rating) with
several AI models, and stops only when a gate fails.

| Mode | Use for | Driver | Guide |
|---|---|---|---|
| /autosprint | Track A: Laravel API + admin (backend sprints S / W) | `kit\tools\autosprint.py` | [guides\autosprint.md](guides/autosprint.md) |
| /autopixel | Track B / C: HTML design -> Flutter screens on sample data | `kit\tools\autopixel.py` | [guides\autopixel.md](guides/autopixel.md) |

New laptop or new project: [guides\setup.md](guides/setup.md).

## What is in this folder
| Path | What |
|---|---|
| `README.md` | This file |
| `guides\autosprint.md` | Full autosprint guide: steps, models, accounts, commands, gates, outputs |
| `guides\autopixel.md` | Full autopixel guide: steps, models, accounts, commands, gates, outputs |
| `guides\setup.md` | Install, accounts, paths to change, smoke tests |
| `kit\tools\` | The drivers, their helpers and their tests (no model calls in tests) |
| `kit\.claude\skills\` | The Claude Code skills (`/autosprint`, `/autopixel`, and the base `/ultrasprint`, `/run-pixel-sprint`) |
| `kit\.claude\agents\` | Claude Code subagents the drivers start (draft-checker, drafter, reviewer, tester, design-reader) |
| `kit\opencode-agents\` | OpenCode agents (cc-worker, cc-drafter, cc-reviewer); copy to `~\.config\opencode\agents\` |
| `kit\docs\` | Sprint rules (`docs\sprints\README.md`), autosprint ratings, the autosprint research paper (md + pdf) |
| `kit\track-docs\` | Autopixel ratings and the app lessons files (from the Track B folder) |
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
No keys, passwords or tokens are in this folder. The drivers name the owner's paths (`D:\tablebooking`,
`~\.claude-account2`, `C:\src\flutter-3.44.1`); `guides\setup.md` lists every one to change.
