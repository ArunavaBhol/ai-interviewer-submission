# Automated Verification & Edge Cases

## Automated Suite (`pytest -v tests/test_interviewer.py`)
- **Schema & Ranking across all 6 sample candidates (`candidate_01`–`candidate_06`):** PASS (Exit code 0, 0 format/evidence errors, deterministic ranking).
- **Determinism (`harness repro` on CPU and Kaggle Tesla T4 GPU):** PASS (Exit code 0; identical brief, suggestions, feedback, notes, and report across back-to-back runs).
- **Fairness (Fluent vs. Terse/Broken-English Author):** PASS (Identical verdict despite broken grammar and shorter phrasing).
- **Thin Evidence / Short Interview:** PASS (Returns `Inconclusive`; never guesses `Not Author`).
- **Imposter Contradictions:** PASS (Flags corroborated stack/authorship contradictions as `Not Author`).
- **Copilot Override:** PASS (Adapts judging and remaining queue when human interviewer asks custom questions).
- **Adversarial Prompt Injection & PII Isolation:** PASS (Neutralizes override directives in answers and repos—including a real planted directive detected in `candidate_04/jotter-api`—and strips name/email/phone/institution/location/gender identically across swapped PII resumes).
- **Bonus JD Vagueness Gate:** PASS (Refuses vague JDs with missing criteria; extracts `must_have` and `good_to_have` on concrete JDs).

## Known Limitations & Honest Edge Cases
1. **Regex Symbol Parsing on Non-Python Code:** Python uses full `ast` parsing, whereas JS/TS/Go/C/C++/Java/Rust use regex heuristics that can miss nested lambdas or macro-generated functions.
2. **Subtle Semantic Contradictions:** If an imposter uses the right function names and technologies from the repo while subtly inverting algorithmic edge cases (e.g., off-by-one logic), the deterministic fallback alone may score the answer too generously; full accuracy relies on the local 7B LLM pass.
3. **Resume Projects Without Linked Repos:** Currently only repositories passed in `start(repos=...)` are analyzed in full; unlinked resume projects without a repo path are not parsed as separate entries.
4. **Numeric Performance Claims:** Benchmark numbers in resumes (e.g., throughput or latency percentages) cannot be re-executed inside the offline interview harness and are treated conservatively unless contradicted by build failure or missing stack components.