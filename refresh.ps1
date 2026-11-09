# Copies the latest /autosprint and /autopixel files from the project into this kit.
# Run after a mode changes:  powershell -ExecutionPolicy Bypass -File D:\sprint-modes\refresh.ps1
# It only overwrites files under kit\ ; the README files you read are not touched.
param(
    [string]$Repo = "D:\tablebooking",
    [string]$Track = "D:\tablebooking-customer",
    [string]$TrackC = "D:\tablebooking-restaurant",
    [string]$OpenCodeAgents = "$env:USERPROFILE\.config\opencode\agents",
    [switch]$Push
)
$ErrorActionPreference = "Stop"
$Kit = Join-Path $PSScriptRoot "kit"

$files = @(
    # drivers and their helpers (both modes)
    "tools\sprint_runner.py", "tools\test_sprint_runner.py", "tools\quiet_test.py", "tools\plan_index.py",
    # /autosprint (Track A): subclasses ultrasprint
    "tools\autosprint.py", "tools\test_autosprint.py", "tools\ultrasprint.py", "tools\test_ultrasprint.py",
    "tools\ultrawatch.py", "tools\ultrapixel.py", "tools\ds_draft.py", "tools\draft_lint.py", "tools\test_draft_lint.py",
    # /autopixel (Track B / C)
    "tools\autopixel.py", "tools\test_autopixel.py", "tools\pixel_review.py", "tools\review_shots.py",
    "tools\visual_diff.py", "tools\fix_finish.py", "tools\export_design_png.py",
    # skills
    ".claude\skills\autosprint\SKILL.md", ".claude\skills\ultrasprint\SKILL.md", ".claude\skills\autopixel\SKILL.md",
    ".claude\skills\run-pixel-sprint\SKILL.md", ".claude\skills\plan-sprint\SKILL.md", ".claude\skills\run-sprint-oc\SKILL.md",
    # project rules the prompts name: root rules, worker lessons (Track A), drafter rules, app lessons and visual review
    "AGENTS.md", "docs\sprints\worker-lessons.md", "docs\sprints\drafter-backend.md", "docs\sprints\drafter-app.md",
    "docs\sprints\app-visual-review.md", "docs\quality\testing.md",
    # Claude Code agents the drivers start
    ".claude\agents\draft-checker.md", ".claude\agents\drafter.md", ".claude\agents\reviewer.md",
    ".claude\agents\tester.md", ".claude\agents\design-reader.md",
    # sprint rules, ratings and the research paper
    "docs\sprints\README.md", "docs\sprints\autosprint-ratings.md",
    "docs\research\autosprint-mode.md", "docs\research\autosprint-mode.pdf"
)
foreach ($f in $files) {
    $src = Join-Path $Repo $f
    if (-not (Test-Path $src)) { Write-Warning "missing: $src"; continue }
    $dst = Join-Path $Kit $f
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    Copy-Item $src $dst -Force
}
# The track folders keep the autopixel ratings, the app lessons (the inspector edits them there) and the progress
# file with the track's loop rules ("Team and visual review", "Build with the runner")
$tracks = @{ "customer" = @($Track, "docs\plan\progress-customer.md"); "restaurant" = @($TrackC, "docs\plan\progress-restaurant.md") }
foreach ($name in $tracks.Keys) {
    $root, $progress = $tracks[$name]
    foreach ($f in @("docs\sprints\autopixel-ratings.md", "docs\sprints\app-worker-lessons.md",
                     "docs\sprints\app-visual-lessons.md", $progress)) {
        $src = Join-Path $root $f
        if (Test-Path $src) {
            $dst = Join-Path $Kit ("track-docs\$name\" + (Split-Path $f -Leaf))
            New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
            Copy-Item $src $dst -Force
        }
    }
}
# autosprint's local (git-ignored) mode ratings and flow gaps
foreach ($f in @("review\ultra\GAPS.md", "review\ultra\autosprint-ratings.md")) {
    $src = Join-Path $Repo $f
    if (Test-Path $src) {
        New-Item -ItemType Directory -Force (Join-Path $Kit "docs\autosprint-local") | Out-Null
        Copy-Item $src (Join-Path $Kit ("docs\autosprint-local\" + (Split-Path $f -Leaf))) -Force
    }
}
# OpenCode agents (they live in the user folder, not in the repo)
foreach ($a in @("cc-worker.md", "cc-drafter.md", "cc-reviewer.md")) {
    $src = Join-Path $OpenCodeAgents $a
    if (Test-Path $src) {
        New-Item -ItemType Directory -Force (Join-Path $Kit "opencode-agents") | Out-Null
        Copy-Item $src (Join-Path $Kit "opencode-agents\$a") -Force
    } else { Write-Warning "missing: $src" }
}
# The Deep AI Code bridge (stdlib script, no keys inside; it reads the app's key at run time)
$bridge = "$env:USERPROFILE\.config\opencode\deepai-bridge\deepai_bridge.py"
if (Test-Path $bridge) {
    New-Item -ItemType Directory -Force (Join-Path $Kit "opencode\deepai-bridge") | Out-Null
    Copy-Item $bridge (Join-Path $Kit "opencode\deepai-bridge\deepai_bridge.py") -Force
}
$commit = (git -C $Repo log -1 --format="%h %ad" --date=short)
Set-Content -Encoding utf8 (Join-Path $PSScriptRoot "kit\VERSION.txt") "Copied from $Repo at commit $commit on $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
Write-Host "kit refreshed from $Repo ($commit)"
if ($Push) {  # commit and push to the private GitHub repo (vigneshsmarther/sprint-modes)
    git -C $PSScriptRoot add README.md guides refresh.ps1 kit  # the kit holds no keys (see README "Sharing")
    git -C $PSScriptRoot diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git -C $PSScriptRoot commit -q -m "kit: refresh from $commit"
        git -C $PSScriptRoot push -q
        Write-Host "pushed to GitHub"
    } else { Write-Host "no changes to push" }
}
