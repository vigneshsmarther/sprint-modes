"""Run a test command, save the full output to a file, print only what an agent needs.

Usage: python quiet_test.py <command ...>        e.g. python quiet_test.py php artisan test tests/Feature/XTest.php

Pass: one summary line.  Fail: each failure's header, message and first source line, capped,
then the summary. The full output is always in the log file named on the last line.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_LINES_PER_FAILURE = 25
MAX_FAILURES = 5
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # B7c: cp1252 console crashed on test names
    cmd = sys.argv[1:]
    # Inside the repo (git-ignored) so a sandboxed worker can read the full log.
    repo_logs = Path(__file__).resolve().parents[1] / "backend" / "storage" / "logs"
    default = repo_logs / "quiet-test" if repo_logs.is_dir() else Path(tempfile.gettempdir()) / "quiet-test"
    log_dir = Path(os.environ.get("QUIET_TEST_DIR", default))
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"test-{time.strftime('%Y%m%d-%H%M%S')}.log"

    start = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       shell=os.name == "nt")
    text = ANSI.sub("", p.stdout + p.stderr)
    log.write_text(text, encoding="utf-8")
    if text.lstrip().startswith('{"tool":'):  # Pest 5 agent mode prints one JSON object
        return pest_json(json.loads(text[text.index("{"):]), log)
    lines = text.splitlines()
    summary = [l.strip() for l in lines if re.match(r"\s*(Tests|Duration|Assertions):", l)]
    flutter_end = [l.strip() for l in lines if re.search(r"(All tests passed!|Some tests failed\.)\s*$", l)]
    summary += flutter_end[-1:]

    if p.returncode == 0:
        print("PASS " + " | ".join(summary or [f"exit 0 in {time.time() - start:.0f}s"]))
        print(f"full log: {log}")
        return 0

    out, failures, cur = [], 0, None
    for l in lines:
        if (re.match(r"\s*(FAILED|FAIL|ERROR|⨯)\b", l.strip()) or "EXCEPTION CAUGHT BY" in l
                or re.search(r"\[E\]\s*$", l)):  # Pest/PHPUnit text, Flutter exception block, Flutter failed test
            failures += 1
            if failures > MAX_FAILURES:
                break
            cur = 0
            out.append("")
        if cur is None:
            continue
        if re.match(r"\s*\d+▕", l) and not re.match(r"\s*➜", l):  # code frame lines except the failing one
            continue
        if re.match(r"\s*➜", l) or cur < MAX_LINES_PER_FAILURE:
            out.append(l.rstrip())
        cur += 1
    if not out:  # unknown format (fatal error, missing file...): show the tail
        out = lines[-30:]
    print(f"FAIL exit {p.returncode}" + (f" — showing {min(failures, MAX_FAILURES)} of {failures} failures" if failures else ""))
    print("\n".join(l for l in out if l.strip() or l == ""))
    print(" | ".join(summary))
    print(f"full log: {log}")
    return p.returncode


def pest_json(d, log):
    """Summarise Pest's agent-mode JSON; group failures that share one message."""
    head = (f"{d.get('result', '?').upper()} tests={d.get('tests')} passed={d.get('passed')} "
            f"failed={d.get('failed', 0)} errors={d.get('errors', 0)} {d.get('duration_ms', 0) / 1000:.1f}s")
    print(head)
    groups = {}
    for e in d.get("error_details", []) + d.get("failures", []):
        groups.setdefault(e.get("message", "")[:300], []).append(e)
    for i, (msg, items) in enumerate(groups.items()):
        if i == MAX_FAILURES:
            print(f"... {len(groups) - MAX_FAILURES} more distinct failures in the log")
            break
        e = items[0]
        test = re.sub(r"^P\\|__pest_evaluable_", "", e.get("test", "")).replace("_", " ")[:140]
        in_tests = [t for t in e.get("trace", []) if re.search(r"[\\/]tests[\\/]", t)]
        where = in_tests[-1] if in_tests else f"{e.get('file')}:{e.get('line')}"
        print(f"\n[{len(items)}x] {test}\n  at {where}\n  {msg}")
    print(f"full log: {log}")
    return 0 if d.get("result") == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
