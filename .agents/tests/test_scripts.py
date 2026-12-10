"""The scripts' decision logic: merge gate, budget kinds, CI triggers, cost check, the upstream guard."""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

AGENTS = Path(__file__).resolve().parents[1]
REPO = AGENTS.parent


def script(*args, **kw):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=REPO, **kw)


# ---------------------------------------------------------------- merge_gate
def test_approving_deciders():
    import merge_gate
    two, veto = merge_gate.approving_deciders("decider-compat-risk and decider-triage: approve in round 2 (pilot)")
    assert two == {"decider-compat-risk", "decider-triage"} and not veto
    one, _ = merge_gate.approving_deciders("approved in all 8 runs (compat-risk and a second decisioner each time)")
    assert one == {"decider-compat-risk"}
    _, veto = merge_gate.approving_deciders("decider-compat-risk: approve; A2-haiku: blocked, owner decides")
    assert veto


@pytest.mark.parametrize("path,expected", [("packages/pymodaq_utils/tests/utils_test.py", True),
                                           ("packages/x/src/test_helpers.py", True),
                                           ("packages/pymodaq_utils/src/pymodaq_utils/utils.py", False)])
def test_is_test(path, expected):
    import merge_gate
    assert merge_gate.is_test(path) is expected


# ---------------------------------------------------------------- budget
@pytest.mark.parametrize("kind", ["executive", "rd", "merge", "pr"])
def test_budget_kinds_do_not_crash(kind):
    """7357fd0ce, 2026-11-19: a comment swallowed the 'merge' entry, `--kind merge` raised KeyError."""
    r = script(str(AGENTS / "scripts" / "budget.py"), "check", "--kind", kind)
    assert r.returncode in (0, 1), r.stderr
    assert "Traceback" not in r.stderr


# ---------------------------------------------------------------- ci
def test_ci_triggers_and_scopes():
    import ci
    utils = ci.triggers((REPO / ".github/workflows/tests-utils.yml").read_text())
    assert "workflow_dispatch" in utils and "packages/pymodaq_utils/**" in utils["pull_request"]
    doc = ci.triggers((REPO / ".github/workflows/compile-doc.yml").read_text())
    assert doc["pull_request"] is None  # no paths filter: runs on every PR
    assert ci.scope_of("tests-pymodaq.yml") == "pymodaq"
    assert ci.loose("tests (ubuntu-latest, 3.12, pyside6)") == "tests (ubuntu-latest, pyside6)"


# ---------------------------------------------------------------- cost
def test_cost_fits(tmp_path, monkeypatch):
    import cost
    monkeypatch.setattr(cost, "store", lambda: tmp_path / "costs.jsonl")
    s, w, src = cost.estimate("plan")
    assert (s, w, src) == (18.0, 2.0, "seed")
    for d in (2, 3, 4):
        with open(tmp_path / "costs.jsonl", "a") as f:
            f.write(json.dumps({"kind": "merge", "units": 1, "session": d, "week": 0}) + "\n")
    s, w, src = cost.estimate("merge", units=2)
    assert s == 6.0 and src.startswith("median of 3")


# ---------------------------------------------------------------- upstream guard hook
@pytest.mark.parametrize("cmd,blocked", [
    ("ls", False),
    ("git push origin dev_agent", False),
    ("git push --force-with-lease origin agent/pymodaq_utils/docs/2026-11-19", False),
    ("gh pr view 3 -R Ashwolaa/PyMoDAQ", False),
    ("git push upstream dev", True),
    ("cd x && git push origin upstream/dev:refs/heads/dev", True),
    ("git push origin dev", True),
    ("gh pr list -R PyMoDAQ/PyMoDAQ", True),
    ("gh run list --repo=PyMoDAQ/PyMoDAQ", True),
    ("gh pr create -R Ashwolaa/PyMoDAQ --base dev_agent", True),
    ("gh pr merge 5 -R Ashwolaa/PyMoDAQ --merge", True),
    ("gh api repos/PyMoDAQ/PyMoDAQ/issues -X POST -f title=x", True),
])
def test_guard_upstream(cmd, blocked):
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}})
    r = script(str(REPO / ".claude/hooks/guard_upstream.py"), input=payload, env={"CLAUDE_PROJECT_DIR": str(REPO),
                                                                                 "PATH": "/usr/bin:/bin"})
    assert (r.returncode == 2) is blocked, (cmd, r.stderr)


# ---------------------------------------------------------------- status
def test_status_next_is_a_known_step():
    r = script(str(AGENTS / "scripts" / "status.py"), "next")
    assert r.returncode == 0 and r.stdout.split()[0] in ("merge", "run", "plan", "review", "idle")


# ---------------------------------------------------------------- docs
def test_commands_page_is_current():
    """COMMANDS.md is generated from the commands, agents and scripts; regenerate it after changing any of them."""
    r = script(str(AGENTS / "scripts" / "docs.py"), "--check")
    assert r.returncode == 0, r.stdout


# ---------------------------------------------------------------- grill
GOOD = "## Decision\nWhich API?\n\n1. A or B?\n   Recommended: A (evidence)\n2. Keep X?\n   Recommended: yes\n3. Scope?\n   Recommended: small\n"


def test_grill_file_check():
    import grill
    assert grill.check_file(GOOD) == []
    assert any("Decision" in p for p in grill.check_file(GOOD.replace("## Decision", "## Why")))
    assert any("numbered" in p for p in grill.check_file("## Decision\nx\n1. only one\n   Recommended: a\n"))
    assert any("Recommended" in p for p in grill.check_file(GOOD.replace("   Recommended: yes\n", "")))


def test_grill_add_cap_and_answer(tmp_path, monkeypatch):
    import grill
    monkeypatch.setattr(grill, "AGENTS_DIR", tmp_path)
    monkeypatch.setattr(grill, "read_jsonl", lambda name: [json.loads(l) for l in (tmp_path / name).read_text().splitlines()]
                        if (tmp_path / name).exists() else [])
    monkeypatch.setattr(grill, "require_state_branch", lambda: None)
    monkeypatch.setattr(grill, "max_open", lambda: 1)
    (tmp_path / "t.md").write_text(GOOD)
    ns = lambda **k: type("A", (), {"scope": "s", "file": str(tmp_path / "t.md"), "source": None, **k})
    grill.cmd_add(ns(topic="one"))
    grill.cmd_add(ns(topic="one"))  # already open: no second row
    assert len(grill.read_jsonl("grill.jsonl")) == 1
    with pytest.raises(SystemExit) as e:
        grill.cmd_add(ns(topic="two"))
    assert e.value.code == 3  # cap reached
    grill.cmd_answer(type("A", (), {"topic": "one", "status": "answered"}))
    assert grill.read_jsonl("grill.jsonl")[0]["status"] == "answered"
    grill.cmd_add(ns(topic="two"))  # room again


# ---------------------------------------------------------------- status: pending
def test_pending_skips_branches_blocked_by_review(monkeypatch):
    """2026-11-22: a pushed branch whose task was blocked by its review made the cycle pick `merge` for ever
    ('merge again, no progress') while the rework was never run."""
    import status
    rows = [{"status": "pushed", "task_id": "T-a", "branch": "b-a"}, {"status": "pushed", "task_id": "T-b", "branch": "b-b"},
            {"status": "pushed", "task_id": "T-c", "branch": "b-c"}, {"status": "merged", "task_id": "T-d", "branch": "b-d"}]
    monkeypatch.setattr(status, "read_jsonl", lambda name: rows)
    monkeypatch.setattr(status, "tasks", lambda: [("T-a", "", "done — branch b-a, CI green, awaiting review", "", "x"),
                                                  ("T-b", "", "blocked — review: changes", "", "x"),
                                                  ("T-c", "", "blocked — CI red", "", "x")])
    assert [r["task_id"] for r in status.pending()] == ["T-a", "T-c"]


# ---- task.py checks: a test run never hangs an agent, never touches the real HOME
def _fake_profile(tmp_path, **checks):
    return {"tools": {"env": ""}, "checks": {
        "test": f"cd {tmp_path} && {sys.executable} -m pytest", "qt_backend_env": "X_BACKEND={backend}",
        "qt_headless": "", **checks}}


def test_run_tests_kills_a_hung_test_and_dumps_its_stack(tmp_path, monkeypatch):
    import task
    (tmp_path / "test_hang.py").write_text("import time\n\ndef test_hang():\n    time.sleep(60)\n")
    monkeypatch.setattr(task, "profile", lambda: _fake_profile(tmp_path, test_timeout_s=4, test_faulthandler_s=1))
    r, timed_out = task.run_tests("pyqt6", "x")
    assert timed_out
    assert "test_hang" in task.dump_of(r.stdout + r.stderr)


def _crash_check(task, monkeypatch, out):
    import subprocess
    monkeypatch.setattr(task, "profile", lambda: {"checks": {}})
    monkeypatch.setattr(task, "touched_scopes", lambda base, head: ["x"])
    monkeypatch.setattr(task, "run_tests", lambda b, s, ids=(): (subprocess.CompletedProcess([], 139, out, ""), False))
    res = task.backend_checks({"base": "b", "branch": "br"}, "pyside6", "h")
    return res["scopes"]["x"]["error"]


def test_backend_checks_keeps_the_fatal_python_error_block_of_a_crash(monkeypatch):
    import task
    out = ("collected 5 items\n" + "progress line\n" * 100 + "Fatal Python error: Segmentation fault\n\n"
           "Current thread 0x1 (most recent call first):\n  File \"qt.py\", line 3 in teardown\n" + "x" * 3000 + "\nfooter\n")
    err = _crash_check(task, monkeypatch, out)
    assert "Fatal Python error: Segmentation fault" in err and "in teardown" in err
    assert len(err) < 1800


def test_backend_checks_falls_back_to_the_tail_without_a_fatal_block(monkeypatch):
    import task
    err = _crash_check(task, monkeypatch, "start\n" + "y" * 1000 + "\nImportError: boom")
    assert err.endswith("ImportError: boom") and "start" not in err


def test_run_tests_uses_a_throwaway_home(tmp_path, monkeypatch):
    import task
    (tmp_path / "test_home.py").write_text(
        "import os, pathlib\n\ndef test_home():\n    pathlib.Path(%r).write_text(os.environ['HOME'] + '|' + os.environ['USERPROFILE'])\n"
        % str(tmp_path / "seen.txt"))
    monkeypatch.setattr(task, "profile", lambda: _fake_profile(tmp_path))
    r, timed_out = task.run_tests("pyqt6", "x")
    home, userprofile = (tmp_path / "seen.txt").read_text().split("|")
    assert r.returncode == 0 and not timed_out
    assert home == userprofile and home != os.environ["HOME"] and not Path(home).exists()  # removed afterwards


def test_run_tests_runs_the_rest_of_the_suite_past_a_collection_error(tmp_path, monkeypatch):
    # 2026-11-26: a missing optional dependency (QtWebEngine) broke collection of two pymodaq_gui files,
    # pytest stopped with 0 tests run and the check passed vacuously
    import task
    (tmp_path / "test_broken.py").write_text("import not_a_module_xyz\n")
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    pass\n")
    monkeypatch.setattr(task, "profile", lambda: _fake_profile(tmp_path))
    r, _ = task.run_tests("pyqt6", "x")
    assert "1 passed" in r.stdout
    assert task.pytest_failures(r.stdout) == ["test_broken.py"]


def test_a_pr_without_checks_yet_is_retried_by_merge_not_run():
    import merge, status
    assert "blocked — PR CI unavailable" in merge.RETRY
    assert "blocked — PR CI unavailable" in status.MERGE_RETRY
    assert "blocked — PR CI unavailable" not in status.RETRY  # /optimize-run must not take it as a fresh task


@pytest.mark.parametrize("changed, errors", [
    ([".agents/scripts/scan.py", ".agents/tests/test_scripts.py", ".agents/COMMANDS.md"], []),
    ([".agents/scripts/scan.py", "packages/pymodaq_gui/src/x.py"], ["packages/pymodaq_gui/src/x.py"]),
    ([".agents/ledger.jsonl", ".agents/plans/p.md"], [".agents/ledger.jsonl", ".agents/plans/p.md"]),
    ([".claude/agents/spec-tool.md"], [".claude/agents/spec-tool.md"]),
])
def test_tool_branch_carries_tool_code_only(changed, errors):
    import merge_gate
    assert merge_gate.is_tool_branch("agent-tool/T-pymodaq_gui-004")
    assert not merge_gate.is_tool_branch("agent/pymodaq_gui/tool/2026-11-26")
    assert merge_gate.tool_path_errors(changed) == errors


def test_tool_branch_auto_merges_only_outside_the_guards():
    import merge_gate
    scan = [".agents/scripts/scan.py", ".agents/tests/test_scripts.py"]
    assert merge_gate.tool_human_reasons(scan, [("3", "1", scan[0]), ("12", "0", scan[1])]) == []
    gate = [".agents/scripts/merge_gate.py"]
    assert "guards" in merge_gate.tool_human_reasons(gate, [("2", "2", gate[0])])[0]
    assert "removes lines" in merge_gate.tool_human_reasons(scan, [("3", "1", scan[0]), ("0", "4", scan[1])])[0]


def test_scan_jscpd_ignores_generated_icon_resources(monkeypatch, tmp_path):
    """jscpd skips the generated material icon resources, and the scan section header says so."""
    import scan
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        out = Path(cmd[cmd.index("-o") + 1])
        (out / "jscpd-report.json").write_text(json.dumps(
            {"statistics": {"total": {"percentage": 1.5, "clones": 0}}, "duplicates": []}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(scan, "run", fake_run)
    lines = scan.section_jscpd(tmp_path)
    pattern = "**/resources/material_icons/resources/**"
    assert scan.JSCPD_IGNORE == pattern
    cmd = calls[0]
    assert cmd[cmd.index("--ignore") + 1] == pattern
    assert pattern in lines[0] and lines[0].startswith("## jscpd")


# ---- task.py checks --backend: a detached worker, bounded waits, exit 2 = call again (2026-12-04)
def _job_env(tmp_path, monkeypatch, worker_src):
    """task.py wired to tmp_path: run records there, no git, and a fake worker script instead of the test suites."""
    import task
    monkeypatch.setattr(task, "runs_dir", lambda: tmp_path)
    monkeypatch.setattr(task, "profile", lambda: {"checks": {"qt_backends": ["pyqt6", "pyside6"]}})
    monkeypatch.setattr(task, "clean_on", lambda branch: None)
    monkeypatch.setattr(task, "git", lambda *a, **k: "f" * 40)
    worker = tmp_path / "worker.py"
    worker.write_text("import json, sys, time\nfrom pathlib import Path\njob = Path(sys.argv[1])\n" + worker_src)
    monkeypatch.setattr(task, "worker_cmd",
                        lambda run_id, b, head: [sys.executable, str(worker), str(task.job_path(run_id, b))])
    rec = {"run_id": "R", "branch": "agent/x", "base": "b", "checks": {}}
    return task, rec


DONE = ("time.sleep({s})\nprint('pyqt6 x: 3 passed')\n"
        "d = json.loads(job.read_text()); d['status'] = 'done'; job.write_text(json.dumps(d))\n")


def test_backend_check_exits_2_while_running_and_the_next_call_reattaches(tmp_path, monkeypatch):
    task, rec = _job_env(tmp_path, monkeypatch, DONE.format(s=3))
    assert task.backend_job(rec, "pyqt6", None, wait=0.5) == 2
    job = task.running_job("R")
    assert job and job["backend"] == "pyqt6"
    assert task.backend_job(rec, "pyqt6", job, wait=30) == 0  # same worker, not a second one
    assert task.job_read("R", "pyqt6")["pid"] == job["pid"]
    assert "3 passed" in task.log_tail(task.job_read("R", "pyqt6"))


def test_backend_check_worker_that_dies_without_recording_is_reported(tmp_path, monkeypatch, capsys):
    task, rec = _job_env(tmp_path, monkeypatch, "print('boom'); sys.exit(1)\n")
    assert task.backend_job(rec, "pyqt6", None, wait=30) == 1
    assert task.job_read("R", "pyqt6")["status"] == "crashed"
    assert "boom" in capsys.readouterr().out


def test_no_second_check_while_another_backend_runs(tmp_path, monkeypatch):
    task, rec = _job_env(tmp_path, monkeypatch, DONE.format(s=5))
    monkeypatch.setattr(task, "load", lambda run_id: rec)
    assert task.backend_job(rec, "pyqt6", None, wait=0.2) == 2
    for backend in ("pyside6", None):  # the other binding, and the static checks (the worker may be on the base)
        with pytest.raises(SystemExit):
            task.cmd_checks(SimpleNamespace(run_id="R", backend=backend, wait=1))
    os.killpg(task.running_job("R")["pid"], signal.SIGKILL)


def test_step_counts_background_bash_launches():
    import step
    assert step.background_launch({"type": "tool_use", "name": "Bash",
                                   "input": {"command": "pytest x", "run_in_background": True}}) == "pytest x"
    assert step.background_launch({"type": "tool_use", "name": "Bash", "input": {"command": "pytest x"}}) is None
    assert step.background_launch({"type": "text", "text": "hi"}) is None


@pytest.mark.parametrize("ok", [True, False])
def test_checks_worker_records_the_result_then_its_status(tmp_path, monkeypatch, ok):
    task, rec = _job_env(tmp_path, monkeypatch, "")
    store = {"R": json.loads(json.dumps(rec))}
    monkeypatch.setattr(task, "load", lambda run_id: json.loads(json.dumps(store[run_id])))
    monkeypatch.setattr(task, "save", lambda r: store.__setitem__(r["run_id"], r))

    def fake_checks(rec, backend, head):
        if not ok:
            raise RuntimeError("suite crashed")
        return {"head": head, "scopes": {}}
    monkeypatch.setattr(task, "backend_checks", fake_checks)
    task.job_write({"run_id": "R", "backend": "pyqt6", "head": "h", "pid": 1, "status": "running", "log": "x"})
    args = SimpleNamespace(run_id="R", backend="pyqt6", head="h")
    if ok:
        task.cmd_checks_worker(args)
    else:
        with pytest.raises(RuntimeError):
            task.cmd_checks_worker(args)
    assert task.job_read("R", "pyqt6")["status"] == ("done" if ok else "crashed")
    assert ("pyqt6" in store["R"]["checks"]) is ok


# ---- ci.py verdict: failed jobs are rerun once per run, ever (2026-12-05: PR #35 reached attempt 4)
@pytest.mark.parametrize("attempt, reruns", [(1, 1), (2, 0)])
def test_ci_verdict_reruns_a_run_only_on_its_first_attempt(monkeypatch, attempt, reruns):
    import ci
    calls = []
    monkeypatch.setattr(ci, "project", lambda: {"fork": "f/r", "upstream": "u/r"})
    monkeypatch.setattr(ci, "failed_jobs", lambda run_ids: [("tests-x.yml", "tests (pyqt6)", 7, 70)])
    monkeypatch.setattr(ci, "attempt", lambda rid: attempt)
    monkeypatch.setattr(ci, "wait_runs", lambda ids, deadline: None)
    monkeypatch.setattr(ci.time, "sleep", lambda s: None)
    monkeypatch.setattr(ci, "sh", lambda *cmd, check=True: calls.append(cmd) or "")
    monkeypatch.setattr(ci, "signature", lambda repo, rid, jid: {"kind": "tests", "detail": "1 failed", "tests": ["t"]})
    monkeypatch.setattr(ci, "upstream_match", lambda wf, job, sig: None)
    with pytest.raises(SystemExit) as e:
        ci.verdict({"tests-x.yml": 7}, deadline=0, rerun=True)
    assert e.value.code == 1  # still red either way
    assert sum(1 for c in calls if c[:3] == ("gh", "run", "rerun")) == reruns


# ---- merge.py: after a rebase, the local Qt suites rerun only if the rebase touched the branch's files (2026-12-05)
def test_rebase_overlap_is_the_files_both_sides_changed():
    import merge
    assert merge.rebase_overlap(["a.py", "docs/x.rst"], ["b.py", "a.py"]) == ["a.py"]
    assert merge.rebase_overlap(["docs/x.rst"], ["b.py"]) == []


@pytest.mark.parametrize("recheck, missing", [(True, 2), (False, 0), (None, 2)])  # None: a record from before the field
def test_review_problems_ask_for_backend_checks_only_when_the_rebase_overlaps(tmp_path, monkeypatch, recheck, missing):
    import merge
    report = tmp_path / "r.md"
    report.write_text("x")
    monkeypatch.setattr(merge, "REPO", tmp_path)
    monkeypatch.setattr(merge.ev, "launches", lambda session, since: {"pr-reviewer": 1})
    monkeypatch.setattr(merge.T, "git", lambda *a, **k: "h")
    monkeypatch.setattr(merge.T, "profile", lambda: {"checks": {"qt_backends": ["pyqt6", "pyside6"]}})
    rec = {"session": "s", "started": "2000-01-01T00:00:00Z", "report": "r.md", "branch": "b", "head": "h",
           "rebased": True, "checks": {"static": {"head": "h"}}}
    if recheck is not None:
        rec["recheck_backends"] = recheck
    problems = [p for p in merge.review_problems(rec) if "--backend" in p]
    assert len(problems) == missing


# ---- task.py run_tests with crash isolation: a segfault is one failed id, the rest still runs (2026-12-05)
ISOLATE = "-p xdist -n 1 --max-worker-restart=10"


def test_run_tests_turns_a_crash_into_a_failed_test_id(tmp_path, monkeypatch):
    import task
    (tmp_path / "test_c.py").write_text(
        "import ctypes\n\ndef test_a():\n    pass\n\ndef test_crash():\n    ctypes.string_at(0)\n\ndef test_after():\n    pass\n")
    monkeypatch.setattr(task, "profile", lambda: _fake_profile(tmp_path, test_crash_isolation=ISOLATE))
    r, timed_out = task.run_tests("pyqt6", "x")
    assert not timed_out
    assert task.pytest_failures(r.stdout) == ["test_c.py::test_crash"]
    assert "2 passed" in r.stdout


def test_run_tests_with_crash_isolation_still_dumps_a_hung_test(tmp_path, monkeypatch):
    import task
    (tmp_path / "test_hang.py").write_text("import time\n\ndef test_hang():\n    time.sleep(60)\n")
    monkeypatch.setattr(task, "profile", lambda: _fake_profile(tmp_path, test_timeout_s=8, test_faulthandler_s=1,
                                                               test_crash_isolation=ISOLATE))
    r, timed_out = task.run_tests("pyqt6", "x")
    assert timed_out
    assert "test_hang" in task.dump_of(r.stdout + r.stderr)


# ---- status.py next: a task whose `depends on:` is not merged waits; the wheel picks a ready one (2026-12-05)
def test_unmet_deps_reads_task_ids_and_prs():
    import status
    reg = [{"task_id": "T-a-001", "pr": 23, "status": "merged"}, {"task_id": "T-a-002", "pr": 44, "status": "open"}]
    assert status.unmet_deps("PR #23 (T-a-001) merged", reg) == []
    assert status.unmet_deps("T-a-002 merged", reg) == ["T-a-002"]
    # a short id in a comment is not a dependency (2026-12-07: "folded into T-024" held T-pymodaq_utils-025)
    assert status.unmet_deps("T-a-001 merged; may be folded into T-024", reg) == []
    assert status.unmet_deps("T-pymodaq_utils-024 merged", reg) == ["T-pymodaq_utils-024"]
    assert status.unmet_deps("PR #44 merged; fresh branch off dev_agent", reg) == ["PR #44"]
    assert status.unmet_deps("", reg) == []


def test_next_skips_an_approved_task_whose_dependency_is_not_merged(monkeypatch):
    import status
    q = [("T-a-019", "x", "approved", "p.md", "pymodaq_utils"), ("T-a-021", "y", "approved", "p.md", "pymodaq_utils")]
    monkeypatch.setattr(status, "pending", lambda: [])
    monkeypatch.setattr(status, "queue", lambda: q)
    monkeypatch.setattr(status, "blocked_by_deps", lambda: {"T-a-019": ["T-a-018"]})
    assert status.next_step() == "run T-a-021 p.md"


# ---- gitx.push_dev_agent: the owner merging on GitHub mid-step no longer makes the agent's push fail (2026-12-05)
def test_push_dev_agent_rebases_state_commits_on_the_owners_merges(tmp_path):
    from agentlib import gitx
    g = lambda cwd, *a: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
    remote, agent, owner = tmp_path / "remote.git", tmp_path / "agent", tmp_path / "owner"
    g(tmp_path, "init", "-q", "--bare", "-b", "dev_agent", str(remote))
    for clone in (agent, owner):
        g(tmp_path, "clone", "-q", str(remote), str(clone))
        g(clone, "config", "user.email", "t@t")
        g(clone, "config", "user.name", "t")
        g(clone, "checkout", "-q", "-B", "dev_agent")
    (agent / "a.txt").write_text("a\n")
    g(agent, "add", "a.txt")
    g(agent, "commit", "-q", "-m", "init")
    g(agent, "push", "-q", "origin", "dev_agent")
    g(owner, "pull", "-q", "origin", "dev_agent")
    (owner / "product.py").write_text("x = 1\n")  # the owner merges a PR on GitHub
    g(owner, "add", "product.py")
    g(owner, "commit", "-q", "-m", "Merge pull request #44")
    g(owner, "push", "-q", "origin", "dev_agent")
    (agent / ".agents").mkdir()
    (agent / ".agents" / "ledger.jsonl").write_text("{}\n")  # the step's unpushed state commit
    g(agent, "add", ".agents")
    g(agent, "commit", "-q", "-m", "Log /optimize-merge")
    gitx.push_dev_agent(cwd=agent)
    log = g(remote, "log", "--format=%s", "dev_agent")
    assert log.splitlines()[:2] == ["Log /optimize-merge", "Merge pull request #44"]


# ---- merge_gate: only the verdict counts, not the reasons or remarks (2026-12-05: PR #49 held by a "round-1 veto")
@pytest.mark.parametrize("verdicts, approvers, veto", [
    ("decider-compat-risk: approve (round 2) — ok; decider-triage: approve (round 2) — round-1 veto answered",
     {"decider-compat-risk", "decider-triage"}, False),
    ("decider-compat-risk: approve; decider-test-change: approve (round 2, after procedural veto) — coverage diff",
     {"decider-compat-risk", "decider-test-change"}, False),
    ("decider-compat-risk: approve in round 1, VETO in round 2 — duplicates PR #3", set(), True),
    ("decider-compat-risk: not approved — owner decision; decider-test-change: veto — untested", set(), True),
    ("decider-compat-risk: approve — fine; decider-triage (2nd): veto — same evidence", {"decider-compat-risk"}, True),
])
def test_gate_reads_only_the_verdict_of_each_decider(verdicts, approvers, veto):
    import merge_gate
    assert merge_gate.approving_deciders(verdicts) == (approvers, veto)


# ---- task.py start: a free branch name even when two tasks' titles start alike (2026-12-05: T-019/T-020)
def test_free_branch_name_adds_the_title_then_a_number():
    import task
    title = "Reconcile on load, part 2: snapshot"
    base, named = "agent/u/refactor/2026-12-05", "agent/u/refactor/2026-12-05-reconcile-on-load"
    assert task.free_branch_name(base, title, set().__contains__) == base
    assert task.free_branch_name(base, title, {base}.__contains__) == named
    assert task.free_branch_name(base, title, {base, named}.__contains__) == named + "-2"
    assert task.free_branch_name(base, title, {base, named, named + "-2"}.__contains__) == named + "-3"


# ---- task.py start: a rework after red PR CI (no changes-requested review) is still a rework (2026-12-06, T-pymodaq-012)
def test_rework_round_is_at_least_one():
    import task
    assert [task.rework_round(n) for n in (0, 1, 3)] == [1, 1, 3]


# ---- pr-reviewer reports: the `## Choices and why` section feeds the PR body and is required for an approve
def test_reports_choices_reads_the_section(tmp_path):
    from agentlib import reports
    f = tmp_path / "r.md"
    f.write_text("verdict: approve\n\n## Choices and why\nPlaced in __init_subclass__ rather than a class list: plugins subclass too.\nLeft out: migrations.\n\n## Findings\n- a.py:1 x\nsummary: s\n")
    assert reports.choices(f).startswith("Placed in __init_subclass__") and "Left out" in reports.choices(f) and "a.py" not in reports.choices(f)
    f.write_text("verdict: approve\n\n## Findings\n- a.py:1 x\nsummary: s\n")
    assert reports.choices(f) == ""


GOOD_AUDIT = """# Audit

## Findings
- assertion-free: foo_test.py::test_a — lines 10-14 call load() and assert nothing
- duplicate: foo_test.py::test_b — same inputs and asserts as test_c (lines 30, 41)

## Commands run
- pytest --durations=10: slowest 0.4 s

## Not checked
- mutation survivors
"""


def test_audit_report_accepts_a_complete_report():
    import task
    assert task.audit_report_problems(GOOD_AUDIT) == []
    assert task.audit_findings_count(GOOD_AUDIT) == 2
    assert task.audit_findings_count(GOOD_AUDIT.replace("- assertion-free", "- none #").replace("- duplicate", "# x")) == 0


def test_audit_report_refuses_missing_sections_bad_kinds_and_no_evidence():
    import task
    assert any("Not checked" in p for p in task.audit_report_problems(GOOD_AUDIT.replace("## Not checked", "## Other")))
    assert any("kind" in p for p in task.audit_report_problems(GOOD_AUDIT.replace("duplicate:", "ugly:")))
    assert any("evidence" in p for p in task.audit_report_problems(GOOD_AUDIT.replace(" — same inputs and asserts as test_c (lines 30, 41)", " nothing")))


def test_audit_findings_are_parsed_for_the_findings_file():
    import task
    got = task.audit_findings(GOOD_AUDIT)
    assert got[0][:2] == ("assertion-free", "foo_test.py::test_a") and "assert nothing" in got[0][2]
    assert [g[0] for g in got] == ["assertion-free", "duplicate"]
    assert task.audit_findings("## Findings\n- none\n\n## Commands run\n") == []


def test_open_audit_findings_make_the_next_step_a_plan(tmp_path, monkeypatch):
    import status
    monkeypatch.setattr(status, "pending", lambda: [])
    monkeypatch.setattr(status, "queue", lambda: [])
    monkeypatch.setattr(status, "blocked_by_deps", lambda: {})
    rows = [{"kind": "audit", "status": "open", "scope": "pymodaq_data"}]
    monkeypatch.setattr(status, "read_jsonl", lambda f: rows if f == "findings.jsonl" else [])
    assert status.next_step() == "plan pymodaq_data"
    rows[0]["status"] = "planned"
    assert status.next_step() != "plan pymodaq_data"


def test_audit_findings_keep_spaces_qualifiers_and_skip_none():
    import task
    text = """## Findings
- other: tests/matplotlib_plotter_test.py (both tests) — skipped on both backends
- duplicate (partial overlap): tests/s_test.py::a vs ::b — both round-trip
- slow: none — whole folder under 3 s
- flaky: none — 3 reruns passed
- assertion-free: x_test.py::t — no assert

## Commands run
- x

## Not checked
- y
"""
    got = task.audit_findings(text)
    assert [g[0] for g in got] == ["other", "duplicate", "assertion-free"]
    assert got[0][1] == "tests/matplotlib_plotter_test.py (both tests)"
    assert task.audit_findings_count(text) == 3
    assert task.audit_report_problems(text) == []


def test_commit_state_commits_agents_files_only_when_there_are_some(monkeypatch):
    import merge
    calls = []
    monkeypatch.setattr(merge.gitx, "porcelain", lambda: [(" M", ".agents/registry.jsonl")])
    monkeypatch.setattr(merge.T, "git", lambda *a, **k: calls.append(a) or ("x" if a[:2] == ("diff", "--cached") else ""))
    assert merge.commit_state("msg") is True
    assert ("add", ".agents") in calls and ("commit", "-q", "-m", "msg") in calls
    calls.clear()
    monkeypatch.setattr(merge.gitx, "porcelain", lambda: [(" M", "packages/x.py")])
    assert merge.commit_state("msg") is False and calls == []


def test_merge_start_commits_state_files_before_the_clean_check(monkeypatch):
    import merge
    order = []

    class Stop(Exception):
        pass

    def clean_on(branch):
        order.append("clean_on")
        raise Stop

    monkeypatch.setattr(merge.gitx, "branch", lambda: "dev_agent")
    monkeypatch.setattr(merge, "commit_state", lambda msg: order.append("commit_state") or True)
    monkeypatch.setattr(merge.T, "clean_on", clean_on)
    with pytest.raises(Stop):
        merge.cmd_start(None)
    assert order == ["commit_state", "clean_on"]
