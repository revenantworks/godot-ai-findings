#!/usr/bin/env python3
"""Run godot-ai-findings' checks in one local command.

Its only workflow (status.yml) is a weekly run against a new Godot release that rewrites the
status table; it needs the GitHub API, so it is a SKIP here. What runs: the helper tests the
README names, the PII scan from the status-update guard and ruff when installed.
Usage: python tools/ci_local.py [--list] [--only GROUP ...] [--keep-going]
  --list        print the steps, run nothing
  --only        run only these groups: checks, hosted
  --keep-going  run every step even after a failure (default: stop at the first)
Prints one PASS, FAIL, SKIP or WARN line per step, then a total. A SKIP is never a pass: the
total names every skipped step and why. WARN is a report-only step (continue-on-error in CI).
Exit: 0 no failure, 1 a step failed, 2 bad arguments, 3 nothing ran (all skipped). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAIL = 25
WINDOWS = os.name == "nt"
PY = sys.executable
NO_WINDOW = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW: no console flashes on the desktop
STATE: dict = {}


class Skip(Exception):
    """The step cannot run here; the message says why. A skip is never a pass."""


class Fail(Exception):
    """The step ran and failed; the message carries the tail of its output."""


def tail(text: str, n: int = TAIL) -> str:
    return "\n".join(text.rstrip().splitlines()[-n:])


def run(argv, cwd=None, env=None, ok=(0,), timeout=None) -> str:
    """Run argv and return its output; raise Fail with the output's tail on an unexpected exit."""
    argv = [str(a) for a in argv]
    full_env = None
    if env:
        full_env = os.environ.copy()
        full_env.update({k: str(v) for k, v in env.items()})
    try:
        proc = subprocess.run(argv, cwd=str(cwd or ROOT), env=full_env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except FileNotFoundError as exc:
        raise Fail(f"cannot start {argv[0]}: {exc}") from None
    except subprocess.TimeoutExpired:
        raise Fail(f"timed out after {timeout}s: {' '.join(argv)}") from None
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode not in ok:
        raise Fail(f"exit {proc.returncode}: {' '.join(argv)}\n{tail(out)}")
    return out


def py(*args, **kw) -> str:
    return run([PY, *args], **kw)


def need(tool: str) -> str:
    found = shutil.which(tool)
    if not found:
        raise Skip(f"{tool} is not installed")
    return found


def git_bash() -> str:
    """Git Bash on Windows (the bash on PATH there may be WSL's); plain bash elsewhere."""
    if not WINDOWS:
        return need("bash")
    git = shutil.which("git")
    if git:
        g = Path(git).resolve()
        for base in (g.parent.parent, g.parent.parent.parent):
            for cand in (base / "bin" / "bash.exe", base / "usr" / "bin" / "bash.exe"):
                if cand.exists():
                    return str(cand)
    raise Skip("Git Bash not found")


def bash(script: str, *args, **kw) -> str:
    return run([git_bash(), script, *args], **kw)


def venv_python(name: str, *pip_args) -> Path:
    """A cached venv holding pinned tools, rebuilt when the pins change (first run needs network)."""
    h = hashlib.sha256()
    for a in pip_args:
        h.update(str(a).encode())
        p = Path(str(a))
        if p.is_file():
            h.update(p.read_bytes())
    base = Path(os.environ.get("CI_LOCAL_VENVS") or Path(tempfile.gettempdir()) / "ci-local-venvs")
    home = base / f"{name}-{h.hexdigest()[:10]}"
    exe = home / ("Scripts/python.exe" if WINDOWS else "bin/python")
    if not (home / ".ready").exists():
        shutil.rmtree(home, ignore_errors=True)
        run([PY, "-m", "venv", home])
        run([exe, "-m", "pip", "install", "-q", "--disable-pip-version-check", *pip_args])
        (home / ".ready").write_text("ok\n")
    return exe


def venv_tool(python: Path, name: str) -> Path:
    return python.parent / (name + (".exe" if WINDOWS else ""))


def scratch(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=f"ci-local-{prefix}-"))


def identities() -> str:
    out = run(["git", "log", "--format=%ae%n%ce"])
    good = re.compile(r"(@users\.noreply\.github\.com|^noreply@github\.com|^noreply@anthropic\.com)$")
    bad = {e for e in out.split() if not good.search(e)}
    if bad:
        raise Fail(f"{len(bad)} commit email(s) are not no-reply addresses (values not printed)")
    return "every commit email is no-reply"


class Step:
    def __init__(self, group: str, name: str, fn, report: bool = False):
        self.group, self.name, self.fn, self.report = group, name, fn, report


def skipped(reason: str):
    def fn():
        raise Skip(reason)
    return fn


def main(steps, argv=None) -> int:
    groups = list(dict.fromkeys(s.group for s in steps))
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", nargs="+", choices=groups, metavar="GROUP")
    ap.add_argument("--keep-going", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    chosen = [s for s in steps if not a.only or s.group in a.only]
    if a.list:
        for s in chosen:
            print(f"{s.group:10} {s.name}{'  (report-only)' if s.report else ''}")
        return 0
    passed, skips, warns, failed = [], [], [], []
    start_all = time.monotonic()
    for s in chosen:
        label = f"{s.group}: {s.name}"
        start = time.monotonic()
        try:
            note = s.fn()
        except Skip as exc:
            skips.append(f"{label} ({exc})")
            print(f"SKIP  {label} ({exc})", flush=True)
            continue
        except Fail as exc:
            took = time.monotonic() - start
            lines = str(exc).splitlines()
            if s.report:
                warns.append(label)
                print(f"WARN  {label} (report-only, {took:.1f}s): {lines[0] if lines else ''}", flush=True)
                continue
            failed.append(label)
            print(f"FAIL  {label} ({took:.1f}s)", flush=True)
            for line in lines:
                print(f"      | {line}", flush=True)
            if not a.keep_going:
                break
            continue
        took = time.monotonic() - start
        passed.append(label)
        print(f"PASS  {label} ({took:.1f}s){': ' + note if note else ''}", flush=True)
    total = time.monotonic() - start_all
    not_run = len(chosen) - len(passed) - len(skips) - len(warns) - len(failed)
    verdict = "FAIL" if failed else ("NOT RUN" if not passed else ("PASS with skips" if skips else "PASS"))
    print(f"ci_local: {verdict}: {len(passed)} passed, {len(failed)} failed, "
          f"{len(skips)} skipped, {len(warns)} report-only warnings, {not_run} not run "
          f"({total:.0f}s)")
    for f in failed:
        print(f"  failed:  {f}")
    for s in skips:
        print(f"  skipped: {s}")
    for w in warns:
        print(f"  warning: {w}")
    return 1 if failed else (3 if not passed else 0)

def repro_tests():
    try:
        import pytest  # noqa: F401  (the repro helper tests are pytest-style)
    except ImportError:
        raise Skip("pytest is not installed") from None
    py("-m", "pytest", "repros", "-q", "-p", "no:cacheprovider")


def pii_scan():
    """The PII half of `run_findings.py guard`; its diff-scope half only fits the status update."""
    sys.path.insert(0, str(ROOT / "tools"))
    import run_findings
    found = run_findings.scan_tracked(ROOT)
    if found:
        raise Fail("\n".join(f"{name}: " + ", ".join(f"{rule} x{n}" for rule, n in hits.items())
                             for name, hits in sorted(found.items())))
    return "tracked files clean"


def ruff():
    run([need("ruff"), "check", "."])


STEPS = [
    Step("checks", "tools unit tests", lambda: py("-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py") and None),
    Step("checks", "repro helper tests (pytest)", repro_tests),
    Step("checks", "PII scan of tracked files (run_findings guard, scan half)", pii_scan),
    Step("checks", "ruff", ruff),
    Step("hosted", "status.yml (weekly findings run)", skipped(
        "scheduled; needs the GitHub API and a newer Godot release, and commits the table")),
]


if __name__ == "__main__":
    sys.exit(main(STEPS))
