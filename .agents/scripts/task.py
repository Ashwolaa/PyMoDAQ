#!/usr/bin/env python3
"""One /optimize-run task, step by step. Each step is done or verified by this script, so a step cannot be skipped
or claimed without evidence (rules.md 16). Usage, in this order:

  task.py start --task-id T --plan P        on dev_agent: checks status and budget, computes the run id
                                             (rework: -r<N>), creates the branch or rebases the existing one
  (launch the specialist; it commits product files on the branch)
  task.py checks RUN [--backend B]          on the branch, committed head: without --backend the static checks
                                             (lint_blocking, layering, merge_gate lint); with it the touched
                                             scopes' tests under that Qt binding. Tests failing here are rerun on
                                             the base commit: failing there too = pre-existing.
                                             --backend runs in a detached worker and waits at most 540 s (--wait):
                                             exit 2 = still running, call it again in the foreground (it reattaches,
                                             never starts a second run); never put it in the background
  git push [--force-with-lease] origin <branch>
  task.py ci RUN                            optional, not part of the normal flow: CI runs once, on the PR
                                             (/optimize-merge); kept for a branch whose CI must be seen early
  task.py finish RUN [--note TXT]           verifies everything for the current head (see below), switches to
                                             dev_agent, writes registry, plan status, findings and ledger
  (overwrite .agents/handoff/<scope>.md)
  task.py close RUN                         requires the handoff rewritten during the run; commits and pushes dev_agent
  task.py block RUN --reason TXT            give up on the task: plan `blocked — <reason>`, ledger, back to dev_agent
  task.py show RUN                          the run record

A `specialty: test-audit` task is report-only: `start` stays on dev_agent (no branch, no registry row), the test-agent
(one per test folder) writes `.agents/reports/<package>/<date>-test-audit-<folder>.md` and changes no test or product
file; `finish` checks the report (audit_report_problems), then `close` as usual. It deletes nothing: a deletion is a
later task that decider-test-change decides.

finish refuses unless: a specialist (spec-* or test-agent) was launched in this session since start; the main session
made no Edit/Write to a product file; static checks and every [checks].qt_backends test run are recorded for the
current head with no new failure; merge_gate lint passes; origin has the head; if a branch CI run was made, it is
green (0, or 4 = known upstream failures, filed with findings.py by finish).
Run records live in <git common dir>/agent-runs/, outside the worktree, so they never reach a branch or a PR.
"""
import argparse
import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import AGENTS_DIR, fail, load_toml, read_jsonl, today
from agentlib import evidence as ev, gitx, plans, reports

REPO = AGENTS_DIR.parent
SCRIPTS = AGENTS_DIR / "scripts"
PY = sys.executable


def sh(cmd, check=True, cwd=REPO, shell=False):
    return gitx.run(cmd, check=check, cwd=cwd, shell=shell)


def git(*args, check=True):
    return gitx.git(*args, check=check)


def script(name, *args, check=True):
    r = sh([PY, str(SCRIPTS / name), *args], check=False)
    if check and r.returncode:
        fail(f"{name} {' '.join(args)}: {(r.stdout + r.stderr).strip()}")
    return r


def runs_dir() -> Path:
    d = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "agent-runs"
    d.mkdir(exist_ok=True)
    return d


def load(run_id) -> dict:
    p = runs_dir() / f"{run_id}.json"
    if not p.exists():
        fail(f"no run record {run_id} (task.py start first)")
    return json.loads(p.read_text())


def save(rec):
    (runs_dir() / f"{rec['run_id']}.json").write_text(json.dumps(rec, indent=1, sort_keys=True))


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_on(branch):
    cur = gitx.branch()
    if cur != branch:
        fail(f"be on {branch} (you are on {cur or 'a detached head'})")
    if gitx.dirty():
        fail("commit or drop the changes first:\n" + "\n".join(f"{x} {p}" for x, p in gitx.porcelain()))


def task_block(plan, task_id: str) -> str:
    task = plans.find(task_id, plan)
    if not task:
        fail(f"{task_id} not found in {plan}")
    return task.block


def field(block, name):
    m = re.search(rf"\b{name}:\s*([\w.-]+)", block)
    return m.group(1) if m else None


def review_reports(package, task_id):
    return reports.for_task(package, task_id)


def rework_round(changes: int) -> int:
    """Number of this rework: the reviews that asked for changes, at least 1. A task blocked by red PR CI has none
    (its review approved), but a registered branch makes the run a rework all the same: with 0, `finish` took it for
    a fresh run and collided on `registry add` (2026-12-06, T-pymodaq-012)."""
    return max(changes, 1)


def changes_rounds(package, task_id):
    return reports.changes_rounds(package, task_id)


def profile():
    return load_toml("profile.toml")


def env_prefix(backend=None):
    pr = profile()
    parts = [pr["tools"].get("env", "")]
    if backend:
        ck = pr["checks"]
        parts.append(f"export {ck['qt_backend_env'].format(backend=backend)} QT_API={backend} {ck.get('qt_headless', '')}")
    return "; ".join(p for p in parts if p)


def run_tests(backend, scope, ids=()):
    """One pytest run of a scope, the way CI would see it and without ever hanging an agent:
    - a throwaway HOME/USERPROFILE: the shared ~/.pymodaq leaks test state between runs and branches
      (2026-11-23: a stale save_path made h5manager open a modal dialog, 80 minutes lost);
    - faulthandler_timeout: a test stuck for N seconds dumps every thread's stack into the output;
    - a wall-clock limit on the whole run (coreutils timeout, exit 124), killed with its children;
    - --continue-on-collection-errors: a file that fails to import (a missing optional dependency) is reported
      as an ERROR id and the rest of the suite still runs (2026-11-26: 0 tests run, check passed vacuously).
    - [checks].test_crash_isolation (pytest-xdist `-n 1`): the suite runs in one worker, in the same order; a test that
      crashes the interpreter is reported as a FAILED id and a new worker runs the rest, so the flaky rerun and the
      base comparison below apply to crashes too (2026-12-05: the PySide6 teardown segfault, also on upstream CI,
      ended the run with no test id and blocked finish).
    Returns (CompletedProcess, timed_out)."""
    import tempfile
    ck = profile()["checks"]
    limit = int(ck.get("test_timeout_s", 1500))
    fh = int(ck.get("test_faulthandler_s", 120))
    isolate = ck.get("test_crash_isolation", "")  # e.g. "-n 1": a crashing test fails alone, the rest still runs
    with tempfile.TemporaryDirectory(prefix="agents-home-") as home:
        pre = f"{env_prefix(backend)}; export HOME={shlex.quote(home)} USERPROFILE={shlex.quote(home)}"
        cmd = ck["test"].format(scope=scope)
        # `cd packages/x && pytest` : the limit must wrap pytest, not the cd
        head, _, tool = cmd.rpartition("&&")
        tool = tool.strip()
        extra = " ".join(shlex.quote(i) for i in ids)
        full = (f"{pre}; {head + '&& ' if head else ''}timeout -k 10 {limit} {tool} -q -rfE -p no:cacheprovider --continue-on-collection-errors "
                f"-o faulthandler_timeout={fh} {isolate} {extra}")
        r = sh(full, check=False, shell=True)
    return r, r.returncode == 124


def free_branch_name(branch: str, title: str, exists) -> str:
    """`branch` if free, else `branch-<first 3 words of the title>`, else that with -2, -3... (2026-12-05: T-019 and
    T-020, "Reconcile on load, part 1/2", got the same fallback name and start refused T-020)."""
    if not exists(branch):
        return branch
    branch += "-" + "-".join(re.findall(r"[a-z0-9]+", title.lower())[:3])
    stem, k = branch, 2
    while exists(branch):
        branch, k = f"{stem}-{k}", k + 1
    return branch


def touched_scopes(base, head):
    pr = profile()
    root, order = pr["scopes"].get("root", "packages"), pr["scopes"]["order"]
    changed = git("diff", "--name-only", f"{base}...{head}").splitlines()
    return [s for s in order if any(c.startswith(f"{root}/{s}/") for c in changed)]


# ------------------------------------------------------------------ start
AUDIT_KINDS = ("assertion-free", "duplicate", "slow", "flaky", "other")


def audit_report_problems(text: str) -> list:
    """What is missing from a test-audit report: the three sections, and each finding a `- <kind>: <test> — <evidence>`
    bullet with a known kind (assertion-free, duplicate, slow, flaky, other)."""
    out = []
    for h in ("## Findings", "## Commands run", "## Not checked"):
        if h not in text:
            out.append(f"the report has no '{h}' section")
    body = text.split("## Findings", 1)[-1].split("\n## ", 1)[0] if "## Findings" in text else ""
    bullets = [l for l in body.splitlines() if l.lstrip().startswith("- ")]
    for l in bullets:
        m = re.match(r"\s*- (\w[\w-]*)(?: \([^)]*\))?:\s*(\S.*\S)", l)
        if not m or m.group(1) not in AUDIT_KINDS:
            out.append(f"finding not '- <kind>: <test> — <evidence>' with kind in {', '.join(AUDIT_KINDS)}: {l.strip()[:80]}")
        elif not re.search(r"\s[—-]\s+\S", m.group(2)):
            out.append(f"finding has no evidence after a dash: {l.strip()[:80]}")
    return out


def audit_findings_count(text: str) -> int:
    body = text.split("## Findings", 1)[-1].split("\n## ", 1)[0]
    return sum(1 for l in body.splitlines() if l.lstrip().startswith("- ") and not re.match(r"\s*- (none\b|\w[\w-]*(?: \([^)]*\))?:\s*none)", l))


def audit_findings(text: str) -> list:
    """[(kind, subject, evidence)] of a test-audit report's `- <kind>: <subject> — <evidence>` bullets. The subject may
    hold spaces and parentheses; `- none` bullets and subjects that start with `none` are not findings."""
    body = text.split("## Findings", 1)[-1].split("\n## ", 1)[0]
    out = []
    for l in body.splitlines():
        m = re.match(r"\s*- (\w[\w-]*)(?: \([^)]*\))?:\s*(.+?)\s+[—-]\s+(\S.*)", l)
        if m and m.group(1) in AUDIT_KINDS and not m.group(2).lower().startswith("none"):
            out.append((m.group(1), m.group(2), m.group(3)))
    return out


def audit_report(rec):
    d = AGENTS_DIR / "reports" / rec["scope"]
    return sorted(d.glob(f"{today()}-test-audit*.md")) if d.is_dir() else []


def cmd_start(a):
    clean_on(profile()["project"].get("integration_branch", "dev_agent"))
    script("budget.py", "check")
    plan = plans.resolve(a.plan)
    task = plans.find(a.task_id, plan) or fail(f"{a.task_id} not found in {a.plan}")
    block, status = task.block, task.status
    port_from = None
    # state paths and branch names use the package (rules.md 19); a plan may say `scope: docs`
    scope, specialty, risk = plans.package_of(task), task.get("specialty"), task.get("risk", "medium")
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        fail("CLAUDE_CODE_SESSION_ID is not set: run task.py from the coordinator's session")
    base = git("rev-parse", "HEAD")
    rows = [r for r in read_jsonl("registry.jsonl") if r.get("task_id") == a.task_id]
    if status.startswith("blocked — review"):
        n = changes_rounds(scope, a.task_id)
        ok, why = reports.rework_allowed(scope, a.task_id, int(field(block, 'extra_rounds') or 0))
        if not ok:
            script("plan.py", "set-status", str(plan), a.task_id, f"blocked — review: still failing, for the human ({why})")
            fail(f"no more rework rounds ({why}): the task goes to the human (plan updated; commit it with the handoff)", 1)
        print(f"rework allowed: {why}")
        if not rows:
            fail(f"{a.task_id} has no registered branch to rework")
        n = rework_round(n)
        branch, run_id, rework = rows[-1]["branch"], f"{today()}-run-{a.task_id}-r{n}", n
        git("switch", "-q", branch)
        r = sh(["git", "rebase", "-q", base], check=False)
        if r.returncode:
            # dev_agent moved under the branch (2026-11-24: T-015 changed the lines T-007 edits). Do not stop: start the
            # rework on a fresh branch from dev_agent and have the specialist port the old change onto it.
            sh(["git", "rebase", "--abort"], check=False)
            git("switch", "-q", "dev_agent")
            port_from = branch
            k = 2
            while git("rev-parse", "-q", "--verify", f"{port_from}-v{k}", check=False) or \
                    git("ls-remote", "origin", f"refs/heads/{port_from}-v{k}"):
                k += 1
            branch = f"{port_from}-v{k}"
            git("switch", "-q", "-c", branch, base)
            git("switch", "-q", "dev_agent")
            script("registry.py", "set-status", "--branch", port_from, "--status", "closed")
            script("registry.py", "add", "--run-id", run_id, "--scope", scope, "--specialty", specialty, "--branch", branch,
                   "--risk", risk, "--task-id", a.task_id, "--status", "pushed")
            git("add", ".agents/registry.jsonl")  # the new branch must start from a clean tree (checks refuse a dirty one)
            git("commit", "-q", "-m", f"Registry: {a.task_id} continues on {branch} [skip ci]")
            base = git("rev-parse", "HEAD")
            git("switch", "-q", branch)
            git("reset", "-q", "--hard", base)  # the fresh branch carries the registry commit too
    elif status.startswith("approved") and specialty == "test-audit":
        # report-only: stays on dev_agent, no branch, no registry row (merge.py never sees it)
        branch, run_id, rework = None, f"{today()}-run-{a.task_id}", 0
    elif status.startswith("approved"):
        if rows:
            fail(f"{a.task_id} already has a branch ({rows[-1]['branch']}); a rework needs status 'blocked — review'")
        # a tool task changes the agents' own scripts: its branch is agent-tool/<task-id> (rules.md 3)
        branch = f"agent-tool/{a.task_id}" if specialty == "tool" else f"agent/{scope}/{specialty}/{today()}"
        exists = lambda b: git("rev-parse", "-q", "--verify", b, check=False) or git("ls-remote", "origin", f"refs/heads/{b}")
        title = re.match(rf"## {re.escape(a.task_id)}\s+(.*)", block).group(1)
        branch = free_branch_name(branch, title, exists)
        run_id, rework = f"{today()}-run-{a.task_id}", 0
        git("switch", "-q", "-c", branch, base)
    else:
        fail(f"{a.task_id} is '{status}': only approved tasks, or tasks blocked by review (rework), can run")
    rec = {"run_id": run_id, "task_id": a.task_id, "plan": str(plan.relative_to(REPO)) if plan.is_relative_to(REPO) else str(plan), "scope": scope,
           "specialty": specialty, "risk": risk, "branch": branch, "rework": rework, "session": session,
           "started": now(), "base": base, "checks": {}, "ci": None, "port_from": port_from}
    save(rec)
    if branch is None:
        print(f"run {run_id}: audit, on dev_agent (no branch). Launch one test-agent per test folder of {scope}; each writes "
              f".agents/reports/{scope}/{today()}-test-audit-<folder>.md (format: .claude/agents/test-agent.md) and changes no test; "
              f"then `task.py finish {run_id}`")
        return
    print(f"run {run_id}: on {branch}" + (f" (rework of review r{rework}, rebased on dev_agent)" if rework else ""))
    if port_from:
        print(f"{port_from} no longer rebases on dev_agent: this rework is on the fresh branch {branch}. The specialist re-applies "
              f"that branch's change by hand (`git diff {base[:9]}...{port_from}` shows it; the code under it moved), "
              f"then fixes the review points.")
    print(f"next: launch the {specialty} specialist with the task block"
          + (f" and the latest review report ({review_reports(scope, a.task_id)[-1].relative_to(REPO)})" if rework and review_reports(scope, a.task_id) else "")
          + f", then `task.py checks {run_id}`")


# ------------------------------------------------------------------ checks
def dump_of(out, n=1500):
    """The faulthandler dump of a hung test ('Timeout (0:02:00)!' then the thread stacks), or the end of the output."""
    i = out.find("Timeout (")
    return (out[i:i + n] if i >= 0 else out.strip()[-n // 3:]).strip()


def crash_of(out, n=1500, tail=400):
    """The 'Fatal Python error' block of a crashed run (message and faulthandler stack dump, capped at n characters),
    or the last `tail` characters of the output when there is none."""
    i = out.find("Fatal Python error")
    return (out[i:i + n] if i >= 0 else out.strip()[-tail:]).strip()


def pytest_failures(out):
    return sorted({m.split(" - ")[0] for m in re.findall(r"^(?:FAILED|ERROR) (\S+(?: - .*)?)$", out, re.M)})


CHECK_WAIT_S = 540  # one call of `checks --backend` waits at most this long: under the 600 s cap of one Bash call


def backend_checks(rec, backend, head):
    """The touched scopes' tests under one Qt binding, for `head` (run by the checks worker)."""
    ck = profile()["checks"]
    scopes = touched_scopes(rec["base"], head)
    result = {"head": head, "scopes": {}}
    for s in scopes:
        r, timed_out = run_tests(backend, s)
        tail = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
        failed = pytest_failures(r.stdout)
        entry = {"rc": r.returncode, "summary": tail, "failed": failed, "preexisting": [], "flaky": []}
        if timed_out:
            entry["error"] = (f"timed out after {ck.get('test_timeout_s', 1500)} s (hung test, killed). "
                              "Thread stacks dumped by faulthandler: " + dump_of(r.stdout + r.stderr))
        elif r.returncode and not failed:
            entry["error"] = "pytest failed without a failing test id (crash or collection error): " + \
                             crash_of(r.stdout + r.stderr)
        elif not timed_out and not re.search(r"\b\d+ passed\b", tail):
            entry["error"] = f"no test passed ({tail}): the check proves nothing"
        if failed and not timed_out:
            # 1. rerun the failures on the branch: green the second time = flaky, recorded, not blocking
            r2, _ = run_tests(backend, s, failed)
            still = [f for f in failed if f in pytest_failures(r2.stdout)]
            entry["flaky"] = [f for f in failed if f not in still]
            # 2. rerun the remaining ones on the base commit: failing there too = pre-existing
            if still:
                git("switch", "-q", "--detach", rec["base"])
                try:
                    b, _ = run_tests(backend, s, still)
                    entry["preexisting"] = [f for f in still if f in pytest_failures(b.stdout)]
                finally:
                    git("switch", "-q", rec["branch"])
        entry["new"] = [f for f in failed if f not in entry["preexisting"] and f not in entry["flaky"]]
        result["scopes"][s] = entry
        print(f"{backend} {s}: {tail}" + (f"; pre-existing: {', '.join(entry['preexisting'])}" if entry["preexisting"] else "")
              + (f"; flaky (passed on rerun): {', '.join(entry['flaky'])}" if entry["flaky"] else "")
              + (f"; NEW FAILURES: {', '.join(entry['new'])}" if entry["new"] else "") + (f"; {entry['error']}" if entry.get("error") else ""), flush=True)
    if not scopes:
        print(f"{backend}: no package touched, no scope tests to run", flush=True)
    return result


# A backend check runs in a detached worker, so that it outlives the Bash call that starts it: one scope can take
# test_timeout_s (1500 s) plus the reruns, a Bash call at most 600 s. 2026-12-04: the agent started the suites in
# the background to get past that cap, ended its turn waiting for them, and step.py killed the session: no checks
# recorded, branch never pushed. Now `checks --backend` waits CHECK_WAIT_S, exits 2 if the worker still runs, and
# the next call reattaches to the same worker (never a second one).
def job_path(run_id, backend) -> Path:
    return runs_dir() / f"{run_id}.checks-{backend}.json"


def job_read(run_id, backend):
    p = job_path(run_id, backend)
    return json.loads(p.read_text()) if p.exists() else None


def job_write(job):
    p = job_path(job["run_id"], job["backend"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(job, indent=1, sort_keys=True))
    tmp.replace(p)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_job(run_id):
    for b in profile()["checks"]["qt_backends"]:
        j = job_read(run_id, b)
        if j and j.get("status") == "running" and j.get("pid") and alive(j["pid"]):
            return j
    return None


def log_tail(job, n=None):
    p = Path(job["log"])
    text = p.read_text(errors="replace").rstrip() if p.exists() else ""
    return "\n".join(text.splitlines()[-n:]) if n else text


def worker_cmd(run_id, backend, head):
    return [PY, str(Path(__file__).resolve()), "checks-worker", run_id, "--backend", backend, "--head", head]


def backend_job(rec, backend, job, wait):
    """Start (or reattach to) the backend worker and wait for it at most `wait` s. Exit code: 0 recorded,
    1 the worker died without recording, 2 still running (call again)."""
    import subprocess
    import time
    run_id, proc = rec["run_id"], None
    branch_head = git("rev-parse", rec["branch"])
    if job is None:
        clean_on(rec["branch"])
        head = git("rev-parse", "HEAD")
        log = job_path(run_id, backend).with_suffix(".log")
        job = {"run_id": run_id, "backend": backend, "head": head, "pid": None, "status": "running",
               "started": now(), "log": str(log)}
        job_write(job)
        with open(log, "w") as f:
            proc = subprocess.Popen(worker_cmd(run_id, backend, head), cwd=REPO, stdout=f, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        job["pid"] = proc.pid
        job_write(job)
        print(f"{backend} checks started for {head[:9]} (worker pid {proc.pid}, log {log})", flush=True)
    elif job["head"] != branch_head:
        fail(f"the running {backend} checks (pid {job['pid']}) are for {job['head'][:9]}, the branch is now at "
             f"{branch_head[:9]}: call this again once they end, then once more for the new head")
    else:
        print(f"{backend} checks already running for {job['head'][:9]} since {job['started']} "
              f"(pid {job['pid']}): waiting for them", flush=True)
    deadline = time.time() + wait
    while True:
        j = job_read(run_id, backend) or job
        if j.get("status") != "running":
            break
        dead = (proc.poll() is not None) if proc else not alive(j["pid"])
        if dead:
            j = job_read(run_id, backend) or j  # it may have written its status just before exiting
            if j.get("status") == "running":
                j["status"] = "crashed"
                job_write(j)
            break
        if time.time() >= deadline:
            tail = log_tail(j, 3)
            print(f"{backend} checks still running after {wait} s (pid {j['pid']}, started {j['started']}). "
                  f"Call `task.py checks {run_id} --backend {backend}` again, in the foreground: it waits for the "
                  f"same worker and never starts a second one." + (f"\nlast output:\n{tail}" if tail else ""))
            return 2
        time.sleep(min(5, max(0.1, deadline - time.time())))
    print(log_tail(j))
    if j["status"] != "done":
        print(f"{backend} checks: the worker ended without recording a result ({j['status']}); "
              "read the output above, then run the check again")
        return 1
    return 0


def cmd_checks_worker(a):
    """Internal: run by `checks --backend`, detached; records the result in the run record, then its job status."""
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so `finally` runs and the branch is switched back
    job = job_read(a.run_id, a.backend) or {"run_id": a.run_id, "backend": a.backend, "head": a.head}
    status = "crashed"
    try:
        result = backend_checks(load(a.run_id), a.backend, a.head)
        rec = load(a.run_id)  # reread: the record may have changed while the tests ran
        rec["checks"][a.backend] = result
        save(rec)
        status = "done"
    finally:
        job = job_read(a.run_id, a.backend) or job
        job.update(status=status, ended=now())
        job_write(job)


def cmd_checks(a):
    rec = load(a.run_id)
    if rec["branch"] is None:
        fail("an audit run has no branch: nothing to check; `task.py finish` verifies the report")
    ck = profile()["checks"]
    if a.backend and a.backend not in ck["qt_backends"]:
        fail(f"--backend must be one of {ck['qt_backends']}")
    job = running_job(a.run_id)
    if job and job["backend"] != a.backend:
        fail(f"the {job['backend']} checks of this run are still running (pid {job['pid']}, since {job['started']}): "
             f"wait for them first with `task.py checks {a.run_id} --backend {job['backend']}`")
    if a.backend:
        sys.exit(backend_job(rec, a.backend, job, a.wait))
    clean_on(rec["branch"])
    head = git("rev-parse", "HEAD")
    scopes = touched_scopes(rec["base"], head)
    result = {"head": head, "items": {}}
    for s in scopes:
        r = sh(f"{env_prefix()}; {ck['lint_blocking'].format(scope=s)}", check=False, shell=True)
        result["items"][f"lint_blocking {s}"] = {"rc": r.returncode, "out": (r.stdout + r.stderr).strip()[-300:]}
    r = sh(f"{env_prefix('pyqt6')}; {ck['layering']} -q -p no:cacheprovider", check=False, shell=True)
    result["items"]["layering"] = {"rc": r.returncode, "out": (r.stdout.strip().splitlines() or [""])[-1]}
    r = script("merge_gate.py", "lint", "--branch", rec["branch"], "--task-id", rec["task_id"], "--base", rec["base"],
               check=False)
    result["items"]["merge_gate lint"] = {"rc": r.returncode, "out": (r.stdout + r.stderr).strip()}
    if rec["branch"].startswith("agent-tool/"):
        # a tool branch touches no package: the agents' own test suite is what proves it
        r = sh(f"{env_prefix()}; cd {shlex.quote(str(REPO))} && timeout -k 10 600 python3 -m pytest .agents/tests -q "
               f"-p no:cacheprovider", check=False, shell=True)
        result["items"]["agents tests"] = {"rc": r.returncode, "out": (r.stdout.strip().splitlines() or [""])[-1]}
    for k, v in result["items"].items():
        print(f"{'ok  ' if v['rc'] == 0 else 'FAIL'} {k}: {v['out'].splitlines()[-1] if v['out'] else ''}")
    rec["checks"]["static"] = result
    save(rec)


# ------------------------------------------------------------------ ci
def cmd_ci(a):
    rec = load(a.run_id)
    if rec["branch"] is None:
        fail("an audit run has no branch: nothing to check; `task.py finish` verifies the report")
    head = git("rev-parse", rec["branch"])
    r = script("ci.py", "run", "--branch", rec["branch"], "--base", rec["base"], "--timeout", "540", check=False)
    print(r.stdout.strip() + ("\n" + r.stderr.strip() if r.stderr.strip() else ""))
    if r.returncode == 2:
        print(f"CI still running: call `task.py ci {a.run_id}` again")
    rec["ci"] = {"head": head, "rc": r.returncode, "out": r.stdout[-4000:]}
    save(rec)
    sys.exit(0 if r.returncode in (0, 4) else r.returncode)


# ------------------------------------------------------------------ finish / close / block
def evidence(rec):
    """Problems that forbid `finish`, read from the transcripts and the run record."""
    problems = []
    if not ev.specialist_launched(rec["session"], rec["started"]):
        problems.append("no specialist was launched in this run (rules.md 16)")
    for fp in ev.coordinator_edits(rec["session"], rec["started"], REPO):
        problems.append(f"the coordinator edited a product file itself: {fp} (rules.md 16)")
    if rec["branch"].startswith("agent-tool/"):  # on a tool run the tool code is the product
        for fp in ev.coordinator_edits(rec["session"], rec["started"], REPO, allowed=()):
            if any(t in fp for t in ("/.agents/scripts/", "/.agents/runner/", "/.agents/tests/")):
                problems.append(f"the coordinator edited tool code itself: {fp} (rules.md 16)")
    head = git("rev-parse", rec["branch"])
    static = rec["checks"].get("static")
    if not static or static["head"] != head:
        problems.append("static checks not recorded for the current head: task.py checks RUN")
    elif any(v["rc"] for v in static["items"].values()):
        problems.append("static checks failed: " + ", ".join(k for k, v in static["items"].items() if v["rc"]))
    for b in profile()["checks"]["qt_backends"]:
        t = rec["checks"].get(b)
        if not t or t["head"] != head:
            problems.append(f"tests under {b} not recorded for the current head: task.py checks RUN --backend {b}")
            continue
        for s, e in t["scopes"].items():
            if e.get("new") or e.get("error"):
                problems.append(f"{b} {s}: new failures {e.get('new') or e.get('error')}")
    remote = git("ls-remote", "origin", f"refs/heads/{rec['branch']}").split()
    if not remote or remote[0] != head:
        problems.append(f"origin does not have {head[:9]}: push the branch")
    ci = rec.get("ci")  # optional: CI runs once, on the PR (/optimize-merge); a branch run, if made, must be green
    if ci and ci["head"] == head and ci["rc"] not in (0, 4):
        problems.append(f"CI is not green (ci.py exit {ci['rc']})")
    return problems


def ci_word(rec):
    if not rec.get("ci"):
        return "on the PR"
    return {0: "green", 4: "green except known upstream failures"}.get(rec["ci"].get("rc"), "?")


def finish_audit(a, rec):
    problems = []
    if not ev.specialist_launched(rec["session"], rec["started"]):
        problems.append("no test-agent was launched in this run (rules.md 16)")
    reports_ = audit_report(rec)
    if not reports_:
        problems.append(f"no .agents/reports/{rec['scope']}/{today()}-test-audit*.md written")
    other = [f"{x} {p}" for x, p in gitx.porcelain() if not p.startswith(".agents/")]
    if other:
        problems.append("an audit changes no product or test file: " + ", ".join(other))
    for r in reports_:  # every report of the run is checked, not only one (a second report went unchecked on 2026-12-08)
        problems += [f"{r.name}: {x}" for x in audit_report_problems(r.read_text())]
    texts = [r.read_text() for r in reports_]
    if problems:
        print("finish refused:\n  " + "\n  ".join(problems))
        sys.exit(1)
    n = sum(audit_findings_count(t) for t in texts)
    # each finding becomes an open `audit` finding: the next /optimize-plan of the scope turns it into a task (or drops it)
    for r, t in zip(reports_, texts):
        for kind, test, evid in audit_findings(t):
            script("findings.py", "add", "--scope", rec["scope"], "--kind", "audit", "--key", f"{test}|{kind}",
                   "--title", f"test audit ({kind}): {test} — {evid[:160]}", "--evidence", str(r.relative_to(REPO)),
                   "--source", rec["run_id"])
    status = f"done — audit report(s) {', '.join(str(r.relative_to(REPO)) for r in reports_)}, {n} finding(s); no test changed, deletions need a task"
    script("plan.py", "set-status", rec["plan"], rec["task_id"], status)
    script("ledger.py", "add", "--run-id", rec["run_id"], "--command", "optimize-run", "--scope", rec["scope"],
           "--session", rec["session"], "--since", rec["started"], "--outcome", "ok", "--note", status)
    rec["finished"] = now()
    save(rec)
    print(f"finished {rec['run_id']}: {status}")
    print(f"next: overwrite .agents/handoff/{rec['scope']}.md, then `task.py close {rec['run_id']}`")


def cmd_finish(a):
    rec = load(a.run_id)
    if rec["branch"] is None:
        return finish_audit(a, rec)
    problems = evidence(rec)
    if problems:
        print("finish refused:\n  " + "\n  ".join(problems))
        sys.exit(1)
    clean_on(rec["branch"])
    git("switch", "-q", "dev_agent")
    if not rec["rework"]:
        script("registry.py", "add", "--run-id", rec["run_id"], "--scope", rec["scope"], "--specialty", rec["specialty"],
               "--branch", rec["branch"], "--risk", rec["risk"], "--task-id", rec["task_id"], "--status", "pushed")
    status = f"done — branch {rec['branch']}, local checks green, CI {ci_word(rec)}" + \
             (f", reworked after review r{rec['rework']}" if rec["rework"] else "") + ", awaiting review"
    script("plan.py", "set-status", rec["plan"], rec["task_id"], status)
    for line in re.findall(r"^\s*record: (python3 .*)$", (rec.get("ci") or {}).get("out", ""), re.M):
        args = shlex.split(line)[2:]  # drop "python3 .agents/scripts/findings.py"
        print(script("findings.py", *args).stdout.strip())
    pre = sorted({f for b in profile()["checks"]["qt_backends"] for e in rec["checks"][b]["scopes"].values()
                  for f in e["preexisting"]})
    note = "; ".join(x for x in [a.note, f"pre-existing local failures: {', '.join(pre)}" if pre else ""] if x)
    script("ledger.py", "add", "--run-id", rec["run_id"], "--command", "optimize-run", "--scope", rec["scope"],
           "--session", rec["session"], "--since", rec["started"], "--outcome", "ok", "--note", note or status)
    rec["finished"] = now()
    save(rec)
    print(f"finished {rec['run_id']}: {status}")
    print(f"next: overwrite .agents/handoff/{rec['scope']}.md, then `task.py close {rec['run_id']}`")


def cmd_close(a):
    rec = load(a.run_id)
    if not rec.get("finished") and not rec.get("blocked"):
        fail("finish (or block) the run first")
    if git("branch", "--show-current") != "dev_agent":
        fail("be on dev_agent")
    handoff = AGENTS_DIR / "handoff" / f"{rec['scope']}.md"
    if not gitx.dirty(str(handoff.relative_to(REPO))):
        fail(f"rewrite {handoff.relative_to(REPO)} for this run first (formats.md: handoff)")
    lines = len(handoff.read_text().splitlines())
    limit = profile()["limits"].get("handoff_max_lines", 40)
    if lines > limit:
        fail(f"{handoff.name} has {lines} lines > {limit}")
    other = [f"{x} {p}" for x, p in gitx.porcelain() if not p.startswith(".agents/")]
    if other:
        fail("product files changed on dev_agent: " + ", ".join(other))
    script("status.py", "--write")  # STATUS.md follows every run
    git("add", ".agents")
    what = "blocked" if rec.get("blocked") else "audit report" if rec["branch"] is None else f"branch pushed, CI {ci_word(rec)}"
    git("commit", "-q", "-m", f"Log /optimize-run {rec['task_id']} ({what}) [skip ci]\n\nAgent-Run: {rec['run_id']}")
    gitx.push_dev_agent()
    rec["closed"] = now()
    save(rec)
    print(f"closed {rec['run_id']}: state committed and pushed on dev_agent")


def cmd_block(a):
    rec = load(a.run_id)
    if gitx.dirty():
        fail("commit or drop the changes on the branch first")
    if git("branch", "--show-current") != "dev_agent":
        git("switch", "-q", "dev_agent")
    script("plan.py", "set-status", rec["plan"], rec["task_id"], f"blocked — {a.reason}")
    script("ledger.py", "add", "--run-id", rec["run_id"], "--command", "optimize-run", "--scope", rec["scope"],
           "--session", rec["session"], "--since", rec["started"], "--outcome", "failed", "--note", a.reason)
    rec["blocked"] = a.reason
    save(rec)
    print(f"blocked {rec['run_id']}: {a.reason}\nnext: overwrite .agents/handoff/{rec['scope']}.md, then `task.py close {rec['run_id']}`")


def cmd_show(a):
    print(json.dumps(load(a.run_id), indent=1, sort_keys=True))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--task-id", required=True)
    s.add_argument("--plan", required=True)
    s.set_defaults(fn=cmd_start)
    c = sub.add_parser("checks")
    c.add_argument("run_id")
    c.add_argument("--backend", default=None)
    c.add_argument("--wait", type=int, default=CHECK_WAIT_S, help="with --backend: seconds to wait before exit 2")
    c.set_defaults(fn=cmd_checks)
    w = sub.add_parser("checks-worker")  # internal, started by `checks --backend`
    w.add_argument("run_id")
    w.add_argument("--backend", required=True)
    w.add_argument("--head", required=True)
    w.set_defaults(fn=cmd_checks_worker)
    for name, fn in (("ci", cmd_ci), ("close", cmd_close), ("show", cmd_show)):
        x = sub.add_parser(name)
        x.add_argument("run_id")
        x.set_defaults(fn=fn)
    f = sub.add_parser("finish")
    f.add_argument("run_id")
    f.add_argument("--note", default="")
    f.set_defaults(fn=cmd_finish)
    b = sub.add_parser("block")
    b.add_argument("run_id")
    b.add_argument("--reason", required=True)
    b.set_defaults(fn=cmd_block)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
