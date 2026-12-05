# upstream-strategy: how dev_agent work should reach PyMoDAQ/PyMoDAQ
Run 2026-12-05 (R4), read-only, base `dev_agent` ce25a3b18, upstream/dev dfac6c6eb, upstream/5.3.x as fetched. No grill file.

## How upstream merges today (git mining; `pr_stats.py` needs `gh` on upstream, blocked by the hook: not run)
- Sample: last 100 PR merges on upstream/dev (2026-10-12 -> 12-03) and 78 on upstream/5.3.x (10-23 -> 12-03), from
  "Merge pull request #N" commits, size = numstat of merge-base..second parent. Kind from branch prefix + title + files.
- dev: feature 34 (median 250 lines), fix 25 (44), docs 13 (146), port/merge of 5.3.x 13, ci/chore 6 (15), tests 5 (46),
  refactor 2. 5.3.x: fix 34 (48), docs 12 (78), feature 9, port 8. All kinds, both branches: fix median 45 / p75 124 /
  p90 217 lines (n=59); docs median 93 / p75 204 (n=25).
- Merger: Sébastien Weber authored all 178 merge commits (GitHub web merge). No squash: since 10-01 the only non-merge
  first-parent commits on dev are 8 README-bot commits. 37 of 100 dev PRs port 5.3.x work (`-dev`/`_dev` branch suffix,
  "(dev)", "port", plus 5 bulk "Merge 5.3.x into dev" PRs up to 8671 lines). Origin: 68 PyMoDAQ/*, 29 Ashwolaa/*, 3 other.
- Owner's 29 dev PRs, first authored commit -> merge (proxy, includes pre-PR time): <=150 lines median 2.3 d (n=15),
  >150 lines 6.8 d (n=14). Maintainer's own fixes: median 28 lines, merged same day.
- NOT measured (needs the upstream PR API): open->merge time, review rounds, splits, closed-unmerged PRs, labels.
## Project rules (primary sources)
- AGENTS.md (upstream/dev:10-18): features -> `dev` only; bugfixes -> `5.3.x` first; never open both PRs of a fix at once;
  port to `dev` in a second PR after the maintainer OKs the first (rule added by #1564, 2026-11-26). A fix that started on
  `dev` is reviewed there first, then ported. Owner's older pairs #1440/#1441 etc. were opened together (before the rule).
- docs/src/developer_folder/contributing.rst: branch prefixes feature/, bugfix/, hotfix/; "any bugfix must then be applied
  to all branches, if applicable". No PR template (.github has only ISSUE_TEMPLATE/bug_report.yaml, feature_request.md).
- Changelogs (docs/src/changelogs/release_5_3.rst) are written per release by the maintainer, PRs grouped by topic:
  a PR needs no changelog entry. Public names: shim + deprecation_msg, regenerate legacy_to_current.rst (AGENTS.md:131).
- grill/config-isolation.md Direction: PYMODAQ_CONFIG_DIR work stays fork-only "until a clean week of runs".
## Strategy per kind
- bug fix: one PR per bug, <=150 lines (fix p75 124), with its test. Base `5.3.x` when the bug exists there (checked by
  `git merge-tree` + the buggy line on 5.3.x), else `dev`. Dev port only after the 5.3.x PR is OK'd, branch `<name>-dev`.
- docs: group by audience/page set, <=300 lines (docs p75 204). Docs about released features -> 5.3.x then dev.
- tests: group small robustness tests of one package, <=150 lines, `dev`; send after the fixes they protect.
- hygiene (lint, dead code, imports): one PR per package, <=150 lines, `dev` only, never backported. Waits for the
  maintainer's yes to one sample PR (smallest first) before the rest: no hygiene-only PR from outside seen upstream.
- refactor, feature, public-behaviour change (new env var, SystemExit -> exception): issue first (feature_request.md),
  then `dev`; never bundled with a fix. tooling (.agents/, .claude/, jscpd config): fork-only, never upstream.
- Pacing (proposal): <=2 agent-derived PRs open upstream at once (one reviewer merges all). Cherry-pick product commits
  only; drop the fork-internal `Agent-Run:` trailer, keep `Co-Authored-By` (64 of 100 dev PRs carry Claude commits).
- Score = impact (user-hit bug 4, plugin/dev-facing bug 3, wrong docs 2.5, new docs/tests 1.5, hygiene 1, refactor 0.5)
  +1 bug/docs also on 5.3.x, +1 <=50 lines, -1 >150, -1 medium risk or behaviour change, -1 needs rebase on other work.
## Merged tasks: 36 (35 product, 1 tool); none upstream yet (merge-tree onto upstream/dev never gave upstream's tree)
Clean onto dev except #5 (upstream #1556 rewrote extract_authors: moot), #28 (overlaps owner's #1607), #33 (tool),
#18/#24/#25 (stacked on agent PRs: #18<-#3/#4/#9/#14, #24<-#14/#21, #25<-#5). Fixes re-checked on 5.3.x by its lines.
## Ranked list (PR# task kind score targets group order)
1. #31 T-pymodaq_gui-002 fix 6 5.3.x->dev U1: PatternCompleter ImportError under PySide6 (direct PyQt6 import, both lines)
2. #6 T-pymodaq_utils-M02 fix 5 5.3.x->dev U2: ThreadCommand(attributes=) value overwritten by None (verified on 5.3.x:265)
3. #30 T-pymodaq_gui-001 fix 4 5.3.x->dev U3: shared mutable defaults in pymodaq_gui (h5tree_to_QTree pixmap_items)
4. #15+#13 T-pymodaq_utils-010/M10 docs 4/3.5 5.3.x->dev U4: check_plugin codes table + plugin_tools move note (9 lines)
5. #39 T-pymodaq-007 fix 3.5 5.3.x->dev U5: "Enable scripting" tooltip (3 lines)
6. #7 T-pymodaq_utils-M03 fix 3 5.3.x->dev U6: legacy Socket infinite loop on closed peer (used by serializer_legacy)
7. #8 T-pymodaq_utils-M05 fix 3 dev, manual 5.3.x port U7: recursive_find_files* paths=[] accumulates across calls
8. #36 T-pymodaq-003 fix 3 dev (5.3.x if it ships 3.14: unverified) U8: return in finally (PEP 765) in discovery helpers
9. #34 T-pymodaq_utils-M06 fix 2.5 5.3.x->dev U9: moved plugin_tools shims emit deprecation_msg (+entry point, generated page)
10. #19+#20+#26 T-pymodaq_utils-008/M12/014 tests 2.5 dev U10 (52 lines)
11. #9+#11+#12+#14 T-pymodaq_utils-M07/M08/M09/009 docs 1.5 dev U11: pymodaq_utils docstrings + API pages (169 lines)
12. #24 T-pymodaq_utils-007 fix 2 dev, issue first U12: set_logger raises ConfigError instead of sys.exit (after U11/U13)
13. #32 T-pymodaq_gui-003 uiux 2 dev U13: manager sub-entry colours via StatusPalette (attr type change: say so)
14. #29+#27 T-pymodaq_gui-005/T-pymodaq_scripting-001 hygiene 2 dev U14 (18 lines; sample PR for the hygiene question)
15. #35+#37+#38 T-pymodaq-001/004/005 hygiene 1.5 dev U15 (62 lines)
16. #3+#4+#21 T-pymodaq_utils-001/M04/015 hygiene 1 dev U16 (79 lines)
17. #16 T-pymodaq_data-001 hygiene 1 dev U17 (85 lines)
18. #28 T-pymodaq_scripting-002 docs 1.5 dev U18: rebase on #1607, send only what is left (maybe nothing)
19. #22+#23 T-pymodaq_utils-012/013 feature 1 dev U19: PYMODAQ_CONFIG_DIR + pytest save guard; issue first, clean week
20. #17 M11, #18 006, #25 011 refactor <=0 dev U20: issue first; #18 waits for config-schema, #25 redo on new parser
-. #5 T-pymodaq_utils-M01 moot (upstream #1556); #33 T-pymodaq_gui-004 tooling, fork-only.
## /optimize-upstream (design; nothing opened by the command, ever)
- `plan`: rebuild the queue from registry `merged` + plan fields (below); per task detect upstream state by
  `git merge-tree --write-tree --merge-base=<mb> upstream/<base> <head>` (present / clean / conflict) and moot cases;
  write `.agents/upstream/queue.md` (group, order, base, status pending|built|owner-ok|opened #n|merged|dropped).
- `build <group>`: fork branch `upstream/<bugfix|feature|docs|hygiene>/<slug>` from upstream/5.3.x or upstream/dev,
  cherry-pick the group's product commits (drop .agents/.claude, strip Agent-Run), run `[checks]` on touched scopes
  under PyQt6 and PySide6 + layering + flake8 against that base, push to the fork only, write the PR text draft
  (what/why, user impact, tests, base, "port to dev follows after review"). Then STOP and show the owner branch,
  checks and text. The owner opens the upstream PR (hook blocks agents anyway).
- `sync`: read `git log upstream/<base>` merges "from Ashwolaa/upstream/..." to mark opened/merged; when a 5.3.x fix
  merges, queue its `-dev` port; refuse `build` beyond `[upstream].max_open` (2) open groups or a size cap breach.
## Proposed tasks for /optimize-plan (all `proposed`: tooling or owner-facing)
- A tool `agent-tool/optimize-upstream`: command + `scripts/upstream.py` (plan/build/sync above), `[upstream]` in
  profile.toml (bases dev/5.3.x, max_open 2, caps fix 150 / docs+hygiene 300), registry rows kind `upstream`.
- B plan format: per task `kind:` (bugfix|feature|docs|hygiene|tests|refactor|tooling), `stable: yes|no|n/a`,
  `relevance: <score>`, `upstream: <group>|fork-only|moot`; plan.py validates; decider-triage fills them.
- C pr_stats.py: git-only fallback (merge-commit mining as here) when `gh` on upstream is blocked.
- D spec-test-quality, pymodaq_utils: do #5's tests hold for `plugin_tools.readme.extract_authors`? yes: tests PR; no: drop.
