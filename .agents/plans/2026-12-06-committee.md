# Plan: committee suggestions — 2026-12-06
base commit: dev_agent head   mode: explain

## T-tool-C01 ci.py: classify red jobs vs dev_agent base (KNOWN-BASE)
- scope: .agents/scripts   specialty: tool
- risk: low
- files: `.agents/scripts/ci.py`
- verdicts: none yet
- status: proposed

## T-tool-C02 merge.py: show veto reason and hard-rule at top of wait message
- scope: .agents/scripts   specialty: tool
- risk: low
- files: `.agents/scripts/merge.py`
- status: proposed

## T-tool-C03 /optimize-plan: give advisors prior triage "Dropped" lists
- scope: .claude/commands   specialty: tool
- risk: low
- status: proposed

## T-tool-C04 merge_gate.py: auto-merge test-only PRs approved by decider-test-change
- scope: .agents/scripts   specialty: tool
- risk: medium
- files: `.agents/scripts/merge_gate.py`
- status: proposed

## T-tool-C05 ledger.py reject duplicate run ids; task.py add task id to branch name
- scope: .agents/scripts   specialty: tool
- risk: low
- files: `.agents/scripts/ledger.py`, `.agents/scripts/task.py`
- status: proposed

## T-tool-C06 triage: route tool tasks to a tool command, not /optimize-run
- scope: .claude/commands   specialty: tool
- risk: low
- status: proposed

## T-tool-C07 ledger: add window-share field
- scope: .agents/scripts   specialty: tool
- risk: low
- status: proposed

## T-tool-C08 Restrict advisor-performance to UI scopes (committee recommendation; human confirms)
- scope: .claude/agents   specialty: tool
- risk: low
- status: proposed
