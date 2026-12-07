---
description: Executive: carry out approved tasks of the plan on agent branches within the budget
argument-hint: "[scope | task-id] [--explain]"
---

You are the coordinator of the executive. Arguments: `$ARGUMENTS`. Scope = package or `package/slice`, a task id (`T-...`), or empty to take the next scope with approved tasks in dependency order.

0. Note the start time first: `date -u +%FT%TZ` (START). The ledger measures this run's tokens from it.
1. Read `.agents/core/layers.md`, `.agents/core/rules.md`, `.agents/profile.toml`. Run `python3 .agents/scripts/budget.py check` and `budget.py disable-check`; stop on STOP/DISABLE after writing the handoff.
2. If `.agents/budget.toml` `[pilot] mode = "explain"` or `--explain` is given: list what you would do, write `.agents/reports/<scope>/<date>-run.md`, change nothing else.
3. Make sure you are on `dev_agent` (see `scripts/sync_branches.sh`); never touch `dev`.
4. Adopt the cocoordinator role (`.claude/agents/cocoordinator.md`) for the scope. Each task goes through `scripts/task.py`, which does or verifies every step; never do a step by hand that it covers, and never work around a refusal (rules.md 16). Per task (`budget.py check` between tasks):
   a. `python3 .agents/scripts/task.py start --task-id <id> --plan <plan>`: on `dev_agent`; it refuses a task that is neither `approved` nor `blocked — review` (rework: two rounds, then only while each review has fewer findings than the one before, at most four), computes the run id (`-r<N>` for a rework), and creates the branch or rebases the existing one. A task whose PR CI is red because of its own code (not a flake) is reworked the same way: the owner or coordinator sets its status to `blocked — review: <what CI says>` first, and the rework counts as r1 at least. It prints the run id: use it below.
   b. Launch the task's specialist (`spec-<specialty>`; `specialty: tool` = `spec-tool`, on `agent-tool/<task-id>`, whose static checks run `.agents/tests`; for tests one `test-agent` per test folder) with a folder-level scope and the task block; for a rework also the latest review report, told to fix exactly its findings and nothing else. The specialist commits **product files only** with the trailer `Agent-Run: <run-id>`. Never edit product files yourself.
   c. `task.py checks <run-id>` (flake8 blocking set, layering test, `merge_gate.py lint`), then `task.py checks <run-id> --backend <b>` for each `[checks].qt_backends` entry, in the foreground with Bash `timeout` 600000: exit 2 = still running, call the same command again until it exits 0 or 1 (rules.md 17). The script runs each scope with a throwaway HOME, a wall-clock limit and a stack dump of any test stuck for 2 minutes (a timeout is an error with the dump, never retry it blindly: read the dump). Failing tests are rerun on the branch (green = flaky, recorded, not blocking), then on the base commit (failing there too = pre-existing). Any new failure: have the specialist fix it, then run the checks again. Never skip or weaken a test.
   d. `git push origin <branch>` (`--force-with-lease` for a rebased rework). **Open no PR**: `/optimize-merge` opens it once `pr-reviewer` has validated the branch. Never open a PR upstream.
   e. No CI on the branch: it runs once, on the PR that `/optimize-merge` opens after the review (rules.md 20).
   f. `task.py finish <run-id> [--note "<one line>"]`: refuses unless a specialist was launched, you edited no product file, and checks and lint are recorded for the pushed head. Then it switches to `dev_agent` and writes the registry row, the plan status, the findings and the ledger line itself.
   g. Overwrite `.agents/handoff/<scope>.md` (<= 40 lines, template `handoff/_template.md`; `<scope>` = the package). Problems outside the task go to `findings.py add --kind run` (rules.md 18).
   h. `task.py close <run-id>`: refuses unless the handoff was rewritten; commits and pushes `dev_agent`.
   A `specialty: test-audit` task is report-only: `task.py start` stays on `dev_agent` (no branch), launch one `test-agent` per test folder of the scope (format in `.claude/agents/test-agent.md`), skip c-e, then `task.py finish`, g and h. Nothing is deleted; each finding that deserves a change becomes a later task.
   To give up on a task: `task.py block <run-id> --reason "<why>"`, then g and h.
5. Report in <= 20 lines, ending with the branch, the local check results and the paths of the files written. Next step for the human: `/optimize-merge <task-id>`.

Handle a rate-limit error by writing the handoff, logging `--outcome limit --session current --since <START>` and stopping.
