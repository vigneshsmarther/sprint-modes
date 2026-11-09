# OpenCode setup (providers, models, agents, bridge)

The modes run non-Claude models through the OpenCode CLI (`opencode run --format json --agent cc-worker -m <provider>/<model>#<variant> "<brief>"`).
`tools/sprint_runner.py` starts each session, waits until it is idle, and reads the model and variant the provider
really used (`review/<id>/models.txt`).

## 1. Install and check
```powershell
npm i -g opencode-ai          # or the installer from opencode.ai; this kit was built on opencode v2.2.6
opencode --version
opencode models               # every model id you can use, as provider/model
```

## 2. Providers the modes use
| Provider id | What | How to connect | Models used |
|---|---|---|---|
| `opencode-go` | OpenCode Go subscription | `opencode auth login` -> choose OpenCode Go, paste the key | `beam-free` (autopixel spec), `deepseek-v4.1-flash` (autosprint drafter, fixer), `muse-spark-1.3-contributor` (autosprint reviewer) |
| `deepai` | Deep AI Code (desktop app) via a local bridge | install and sign in to the DeepAI Code app, run the bridge (section 3), add the provider block (section 4) | `gpt-6-luna` (autopixel build and fix) |

`opencode auth list` shows the connected providers. Keys live in `~\.local\share\opencode\auth.json`: never copy
that file into a repo; `opencode auth export` prints secrets.

## 3. The Deep AI Code bridge (needed for GPT 6 Luna)
DeepAI Code starts a private OpenAI-shaped server on a random port with a random key, written to
`~\.deepai-code\userdata\deepai\pi\deepai\models.json`. `kit\opencode\deepai-bridge\deepai_bridge.py` (stdlib only)
re-exposes it on a fixed port with no auth, re-reads the file when the app restarts, and adds the system message the
upstream requires.

```powershell
mkdir $HOME\.config\opencode\deepai-bridge -Force
copy D:\sprint-modes\kit\opencode\deepai-bridge\deepai_bridge.py $HOME\.config\opencode\deepai-bridge\
start pythonw $HOME\.config\opencode\deepai-bridge\deepai_bridge.py        # listens on 127.0.0.1:8799
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8799/health).Content   # "healthy": true
```
- The DeepAI Code app must be running and signed in; the bridge must be running. Both are needed after every reboot.
  `autopixel.py preflight` checks `/health` when a step uses a `deepai/` model and stops with this hint if it is down.
- Optional autostart: put a shortcut to `pythonw.exe <path>\deepai_bridge.py` in `shell:startup`.
- Port: set `DEEPAI_BRIDGE_PORT` (and change `baseURL` in the config to match).

## 4. Config file `~\.config\opencode\opencode.json`
Start from `kit\opencode\opencode.template.json` (no keys in it). The `deepai` block points OpenCode at the bridge;
its `apiKey` is any text (the bridge needs none). Merge it into your own config; keep your other providers, MCP
servers and `instructions`.

## 5. Model ids and effort
- Form: `provider/model#variant`, e.g. `deepai/gpt-6-luna#high`, `opencode-go/beam-free#max`,
  `opencode-go/muse-spark-1.3-contributor#xhigh`. The part after `#` is the variant (reasoning effort).
- The worker names live in `tools/sprint_runner.py` `WORKERS` (`luna`, `beam`, `muse`, `opencode`, `haiku2xhigh`, ...).
  To change a mode's model, change the worker or constant (`autopixel.py` `BUILD_WORKER`, `SPEC_MODEL`;
  `pixel_review.py` `FIX_MODEL`), the SKILL table and `tools/test_autopixel.py`, then run the tests.
- Confirm a new model once, live, before a sprint uses it:
  `opencode run --agent cc-worker -m deepai/gpt-6-luna#high "Reply with the single word OK."` from the project folder,
  then check `review/<id>/models.txt` on the first real run (it logs the model and variant the provider reports).

## 6. Agents
Copy `kit\opencode-agents\*.md` to `~\.config\opencode\agents\`:
| Agent | Used by | Rights |
|---|---|---|
| `cc-worker` | builders, fixers, spec writers | edit + bash in the current repo; no push, no `git add -A`, no checkout, no outside folders, no `AGENTS.md` reads |
| `cc-drafter` | autosprint drafter | writes only the drafts folder |
| `cc-reviewer` | autosprint reviewer | read only |
The `model:` line in each agent is only a default: the drivers always pass `-m`.

## 7. Things that went wrong once (and the fix that is in the code)
- `opencode run` returns before the session is done: the runner waits for idle (`wait_idle`) before reading results.
- OpenCode takes the session folder from `PWD`, not the real cwd: from Git Bash a track-folder session wrote into the
  main repo. `run_opencode` now sets `PWD` to the run folder.
- Windows limits a command line to 32,767 characters: briefs pass long specs by file path.
- GPT models edit with the `patch` tool; it follows the session folder too (same `PWD` fix).
