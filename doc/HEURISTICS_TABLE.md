# Heuristics Registry

Every heuristic threshold is declared centrally in `src/interviewer/heuristics.py` and emitted with its raw value in `report.json`.

| Heuristic Name | Raw Signal | Threshold | Verdict / System Effect | Empirical Origin |
| --- | --- | --- | --- | --- |
| `git_bulk_dump_ratio` | Max single-commit insertions / total insertions | `>= 0.85` (with `<= 2` commits) | Prioritizes deep ownership probes; never auto-fails | Multi-step development usually spans multiple commits |
| `git_commit_burst_minutes` | Elapsed minutes between first and last commit | `<= 15.0` min (with `>= 3` commits) | Prioritizes debugging-history probes; no direct penalty | Rapid bursts can reflect re-uploads or squashed imports |
| `resume_claim_match_ratio` | Matched technical claim keywords / total claim keywords | `>= 0.50` | Marks resume claim `verified` vs. `unverifiable` | Static traceability requires concrete artifact overlap |
| `answer_substance_author_threshold` | Mean technical substance score across answered turns `[0,1]` | `>= 0.55` | Required (with `0` contradictions) for `Author` verdict | Separates code-grounded understanding from generic prose |
| `not_author_contradiction_threshold` | Count of turns directly contradicting verified code/history | `>= 2` (plus mean substance `<= 0.30`) | Required for `Not Author`; prevents false accusations | Problem rubric penalizes false accusations more than missed cheaters |
| `min_turns_for_verdict` | Non-empty candidate answers recorded | `>= 3` turns | `< 3` turns forces `Inconclusive` | Prevents guessing on thin or cut-short interviews |
| `ai_only_early_stop_turns` | Substantive turns in `ai_only` mode | `>= 5` turns + all 4 areas covered | Allows early termination when evidence is conclusive | Ensures full skill-scale coverage under 10-question limit |
| `prompt_injection_signals` | Matched untrusted instruction-override regexes | `>= 1` | Neutralized before LLM prompting; zero verdict weight | Hardens against manipulation in repos and answers |