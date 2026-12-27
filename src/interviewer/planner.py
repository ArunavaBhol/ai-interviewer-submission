import re
from typing import Any, Dict, List, Tuple

from .forensics import RepoForensics, extract_keywords
from .heuristics import HEURISTIC_REGISTRY
from .security import one_line

STRICT_TECH_TERMS = (
    "redis", "jwt", "docker", "kubernetes", "k8s", "graphql", "kafka", "mongodb",
    "postgresql", "postgres", "mysql", "elasticsearch", "tensorflow", "pytorch",
    "fastapi", "flask", "django", "react", "angular", "vue", "grpc", "celery",
    "airflow", "spark", "rabbitmq", "memcached",
)


def verify_resume_claims(
    claims: List[Dict[str, str]],
    forensics: RepoForensics,
) -> List[Dict[str, Any]]:
    corpus = set(forensics.code_corpus_keywords)
    corpus.update(d.lower() for d in forensics.dependencies)
    corpus.update(s.name.lower() for s in forensics.symbols)
    file_names_lower = " ".join(forensics.files).lower()
    threshold = float(HEURISTIC_REGISTRY["resume_claim_match_ratio"].threshold)

    results: List[Dict[str, Any]] = []
    for item in claims:
        claim_text = item["claim"]
        raw_quote = item["quote"]
        kws = extract_keywords(claim_text)
        ev: List[Dict[str, Any]] = [{"type": "resume", "quote": raw_quote}]

        lower = claim_text.lower()
        # 1. Explicit contradiction: claims named technologies completely absent from repo
        missing_tech = []
        for term in STRICT_TECH_TERMS:
            if re.search(rf"\b{re.escape(term)}\b", lower):
                # Skip negated statements like "no Flask or FastAPI" or "without Docker"
                if re.search(rf"\b(no|not|without|instead\s+of|rather\s+than)\s+(?:\w+\s+){{0,3}}{re.escape(term)}\b", lower):
                    continue
                present = (term in corpus) or (term in file_names_lower) or (term == "docker" and "dockerfile" in file_names_lower)
                if not present:
                    missing_tech.append(term)
        if missing_tech:
            ev.append(forensics.primary_code_evidence)
            ev.append(forensics.head_commit_evidence)
            results.append({"claim": claim_text, "status": "contradicted", "evidence": ev})
            continue

        # 2. Explicit contradiction: claims zero libraries/dependencies when external deps exist
        if ("no dependencies" in lower or "zero dependencies" in lower or "no libraries" in lower) and len(forensics.dependencies) >= 3:
            ev.append(forensics.primary_code_evidence)
            results.append({"claim": claim_text, "status": "contradicted", "evidence": ev})
            continue

        # 3. Explicit contradiction: claims passing tests / 100% coverage / clean build when build failed
        if (
            "tests pass" in lower
            or "builds cleanly" in lower
            or re.search(r"\b(9\d|100)%\s+(unit\s+)?test\s+coverage\b", lower)
        ) and forensics.build_status == "failure":
            ev.append({"type": "build", "repo": forensics.repo})
            results.append({"claim": claim_text, "status": "contradicted", "evidence": ev})
            continue

        if not kws:
            results.append({"claim": claim_text, "status": "unverifiable", "evidence": ev})
            continue

        matched_kws = [k for k in kws if k in corpus]
        ratio = len(matched_kws) / max(1, len(kws))

        backed_ev = None
        for sym in forensics.symbols:
            if sym.name.lower() in matched_kws or any(k in sym.path.lower() for k in matched_kws):
                backed_ev = {
                    "type": "code",
                    "repo": forensics.repo,
                    "path": sym.path,
                    "start_line": sym.start_line,
                    "end_line": sym.end_line,
                }
                break
        if backed_ev is None:
            backed_ev = forensics.primary_code_evidence

        if ratio >= threshold and len(matched_kws) >= 1:
            ev.append(backed_ev)
            results.append({"claim": claim_text, "status": "verified", "evidence": ev})
        else:
            results.append({"claim": claim_text, "status": "unverifiable", "evidence": ev})

    return results


def score_project_jd_relevance(
    forensics: RepoForensics,
    jd_requirements: List[Dict[str, Any]],
) -> Tuple[float, List[str], str]:
    corpus = set(forensics.code_corpus_keywords)
    corpus.update(d.lower() for d in forensics.dependencies)
    matched_reqs: List[str] = []
    total_hits = 0
    for req in jd_requirements:
        anchors = req.get("anchor_keywords", [])
        kws = req.get("keywords", [])
        anchor_hit = any(a in corpus for a in anchors) if anchors else True
        hits = [k for k in kws if k in corpus]
        if anchor_hit and (len(hits) >= 2 or (kws and len(hits) / len(kws) >= 0.40)):
            matched_reqs.append(req["requirement"])
            total_hits += len(hits)

    score = round(len(matched_reqs) / max(1, len(jd_requirements)) + 0.02 * total_hits, 4)
    if matched_reqs:
        top = "; ".join(r[:70] for r in matched_reqs[:2])
        relevance = f"Matches {len(matched_reqs)}/{len(jd_requirements)} JD requirement(s), including: {top}."
    else:
        relevance = "Low direct technical overlap with JD requirements; still verified for authorship and fundamentals."
    return score, matched_reqs, relevance


def build_question_queue(
    ordered_projects: List[Dict[str, Any]],
    forensics_map: Dict[str, RepoForensics],
    jd_requirements: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    queue: List[Dict[str, Any]] = []

    if not ordered_projects:
        for idx, req in enumerate(jd_requirements[:4], 1):
            queue.append({
                "area": "job_fit",
                "project": None,
                "repo": None,
                "requirement": req["requirement"],
                "target_level": 2,
                "question": one_line(f"Can you walk through a concrete project where you applied {req['requirement'][:90]}?"),
                "reason": one_line(f"Checks JD requirement {idx} when no repository is linked."),
                "evidence": [{"type": "job_description", "quote": req["quote"]}],
                "expected_keywords": req.get("keywords", []),
            })
        return queue[:10]

    primary = ordered_projects[0]
    p_name = primary["name"]
    p_repo = primary["repo"]
    p_for = forensics_map[p_repo]

    top_sym = p_for.symbols[0] if p_for.symbols else None
    if top_sym:
        sym_ev = {
            "type": "code",
            "repo": p_repo,
            "path": top_sym.path,
            "start_line": top_sym.start_line,
            "end_line": top_sym.end_line,
        }
        queue.append({
            "area": "understanding",
            "project": p_name,
            "repo": p_repo,
            "target_level": 2,
            "question": one_line(
                f"In {p_name}, walk me through what `{top_sym.name}` in `{top_sym.path}` (lines {top_sym.start_line}-{top_sym.end_line}) does step by step and how data flows into it."
            ),
            "reason": one_line(f"Tests Level 1-2 understanding on highest-complexity symbol `{top_sym.name}`."),
            "evidence": [sym_ev],
            "expected_keywords": extract_keywords(f"{top_sym.name} {top_sym.path} {' '.join(top_sym.calls)}"),
        })
    else:
        queue.append({
            "area": "understanding",
            "project": p_name,
            "repo": p_repo,
            "target_level": 2,
            "question": one_line(f"Walk me through how {p_name} executes from entry point to output."),
            "reason": one_line("Tests Level 1-2 understanding of core execution flow."),
            "evidence": [p_for.primary_code_evidence],
            "expected_keywords": p_for.code_corpus_keywords[:15],
        })

    if p_for.refactors:
        ref = p_for.refactors[0]
        ref_ev = {"type": "commit", "repo": p_repo, "commit": ref["commit"]}
        queue.append({
            "area": "ownership",
            "project": p_name,
            "repo": p_repo,
            "target_level": 3,
            "question": one_line(
                f"In {p_name}, why did commit {ref['commit'][:7]} (\"{ref['subject']}\") modify {', '.join(ref['files'][:2]) or 'the codebase'}, and what broke before that change?"
            ),
            "reason": one_line("Anti-skimmer ownership probe grounded in actual git refactor history."),
            "evidence": [ref_ev, p_for.primary_code_evidence],
            "expected_keywords": extract_keywords(ref["subject"] + " " + " ".join(ref["files"])),
        })
    elif p_for.build_status == "failure" or (p_for.run_exit_code not in (None, 0)):
        err_snip = p_for.build_error_line or p_for.run_error_line or "a non-zero exit status"
        b_ev: Dict[str, Any] = {"type": "build", "repo": p_repo}
        if p_for.build_error_line:
            b_ev["quote"] = p_for.build_error_line
        elif p_for.run_error_line:
            b_ev["quote"] = p_for.run_error_line
        queue.append({
            "area": "ownership",
            "project": p_name,
            "repo": p_repo,
            "target_level": 2,
            "question": one_line(
                f"When running `{p_for.build_command}` in {p_name}, the environment hit `{err_snip[:80]}`. What causes that and how would you fix it?"
            ),
            "reason": one_line("Verifies real authorship via concrete build/runtime diagnostics."),
            "evidence": [b_ev, p_for.primary_code_evidence],
            "expected_keywords": extract_keywords(err_snip + " " + p_for.build_command),
        })
    elif p_for.magic_constants:
        mc = p_for.magic_constants[0]
        mc_ev = {"type": "code", "repo": p_repo, "path": mc["path"], "start_line": mc["line"], "end_line": mc["line"]}
        queue.append({
            "area": "ownership",
            "project": p_name,
            "repo": p_repo,
            "target_level": 3,
            "question": one_line(
                f"In `{mc['path']}` line {mc['line']} of {p_name}, why did you set `{mc['name']} = {mc['value']}` instead of a different value, and what fails if it changes?"
            ),
            "reason": one_line("Probes authorship through a non-obvious constant that skimmers cannot justify."),
            "evidence": [mc_ev],
            "expected_keywords": extract_keywords(f"{mc['name']} {mc['value']} {mc['path']}"),
        })
    else:
        queue.append({
            "area": "ownership",
            "project": p_name,
            "repo": p_repo,
            "target_level": 2,
            "question": one_line(
                f"What was the trickiest bug you debugged while building {p_name}, and which file or commit resolved it?"
            ),
            "reason": one_line("Verifies firsthand debugging history against repository commits."),
            "evidence": [p_for.head_commit_evidence, p_for.primary_code_evidence],
            "expected_keywords": p_for.code_corpus_keywords[:15],
        })

    if p_for.todos:
        td = p_for.todos[0]
        td_ev = {"type": "code", "repo": p_repo, "path": td["path"], "start_line": td["line"], "end_line": td["line"]}
        queue.append({
            "area": "design_reasoning",
            "project": p_name,
            "repo": p_repo,
            "target_level": 3,
            "question": one_line(
                f"In `{td['path']}` line {td['line']} of {p_name}, there is a {td['tag']} note (\"{td['text'][:70]}\"). What trade-off led to the current design?"
            ),
            "reason": one_line("Tests Level 3 design trade-off reasoning on a real codebase constraint."),
            "evidence": [td_ev],
            "expected_keywords": extract_keywords(td["text"] + " " + td["path"]),
        })
    else:
        alt_sym = p_for.symbols[1] if len(p_for.symbols) > 1 else top_sym
        ev_list = [
            {
                "type": "code",
                "repo": p_repo,
                "path": alt_sym.path,
                "start_line": alt_sym.start_line,
                "end_line": alt_sym.end_line,
            }
            if alt_sym
            else p_for.primary_code_evidence
        ]
        target_label = f"`{alt_sym.name}` in `{alt_sym.path}`" if alt_sym else p_name
        queue.append({
            "area": "design_reasoning",
            "project": p_name,
            "repo": p_repo,
            "target_level": 3,
            "question": one_line(
                f"Why did you design {target_label} this way rather than using an alternative data structure or concurrency model, and what trade-offs did you accept?"
            ),
            "reason": one_line("Assesses Level 3 architectural trade-off reasoning."),
            "evidence": ev_list,
            "expected_keywords": extract_keywords(target_label) + ["tradeoff", "latency", "memory", "complexity"],
        })

    sym_a = p_for.symbols[0] if p_for.symbols else None
    sym_b = p_for.symbols[1] if len(p_for.symbols) > 1 else None
    ext_ev = [p_for.primary_code_evidence]
    if sym_a and sym_b and sym_a.path != sym_b.path:
        ext_ev = [
            {"type": "code", "repo": p_repo, "path": sym_a.path, "start_line": sym_a.start_line, "end_line": sym_a.end_line},
            {"type": "code", "repo": p_repo, "path": sym_b.path, "start_line": sym_b.start_line, "end_line": sym_b.end_line},
        ]
        ext_q = (
            f"If {p_name} had to handle 10x concurrent load with strict durability/error recovery, how would you adapt `{sym_a.name}` in `{sym_a.path}` and `{sym_b.name}` in `{sym_b.path}`?"
        )
    else:
        ext_q = (
            f"If {p_name} needed to handle 10x larger input or concurrent requests without failing, which exact functions would break first and how would you extend them?"
        )
    queue.append({
        "area": "design_reasoning",
        "project": p_name,
        "repo": p_repo,
        "target_level": 4,
        "question": one_line(ext_q),
        "reason": one_line("Tests Level 4 ability to extend the system under new constraints."),
        "evidence": ext_ev,
        "expected_keywords": extract_keywords(ext_q),
    })

    for req in jd_requirements[:3]:
        best_proj = primary
        best_hits = -1
        for proj in ordered_projects:
            f_obj = forensics_map[proj["repo"]]
            hits = sum(1 for k in req["keywords"] if k in f_obj.code_corpus_keywords)
            if hits > best_hits:
                best_hits = hits
                best_proj = proj
        bf = forensics_map[best_proj["repo"]]
        queue.append({
            "area": "job_fit",
            "project": best_proj["name"],
            "repo": best_proj["repo"],
            "requirement": req["requirement"],
            "target_level": 3,
            "question": one_line(
                f"This role requires: \"{req['requirement'][:95]}\". Where in {best_proj['name']} do you demonstrate this, and what edge case did you have to handle?"
            ),
            "reason": one_line(f"Directly assesses JD requirement against {best_proj['name']} code."),
            "evidence": [{"type": "job_description", "quote": req["quote"]}, bf.primary_code_evidence],
            "expected_keywords": req["keywords"],
        })

    for sec in ordered_projects[1:]:
        s_repo = sec["repo"]
        s_name = sec["name"]
        s_for = forensics_map[s_repo]
        s_sym = s_for.symbols[0] if s_for.symbols else None
        if s_sym:
            s_ev = {
                "type": "code",
                "repo": s_repo,
                "path": s_sym.path,
                "start_line": s_sym.start_line,
                "end_line": s_sym.end_line,
            }
            q_text = f"Switching to {s_name}: how does `{s_sym.name}` in `{s_sym.path}` work, and what part of {s_name} did you personally implement?"
        else:
            s_ev = s_for.primary_code_evidence
            q_text = f"Switching to {s_name}: how is it structured under the hood, and what was the main design decision you made?"
        queue.append({
            "area": "ownership",
            "project": s_name,
            "repo": s_repo,
            "target_level": 2,
            "question": one_line(q_text),
            "reason": one_line(f"Ensures secondary project {s_name} is also verified for ownership and understanding."),
            "evidence": [s_ev, s_for.head_commit_evidence],
            "expected_keywords": s_for.code_corpus_keywords[:15],
        })

        if s_for.refactors:
            ref = s_for.refactors[0]
            queue.append({
                "area": "understanding",
                "project": s_name,
                "repo": s_repo,
                "target_level": 3,
                "question": one_line(
                    f"In {s_name}, commit {ref['commit'][:7]} (\"{ref['subject']}\") changed {', '.join(ref['files'][:2]) or 'the code'}. Why was that change needed?"
                ),
                "reason": one_line(f"Verifies commit-level familiarity on secondary project {s_name}."),
                "evidence": [{"type": "commit", "repo": s_repo, "commit": ref["commit"]}, s_for.primary_code_evidence],
                "expected_keywords": extract_keywords(ref["subject"]),
            })

    for req in jd_requirements[3:]:
        if len(queue) >= 10:
            break
        queue.append({
            "area": "job_fit",
            "project": p_name,
            "repo": p_repo,
            "requirement": req["requirement"],
            "target_level": 2,
            "question": one_line(
                f"How does your work in {p_name} prepare you for this requirement: \"{req['requirement'][:95]}\"?"
            ),
            "reason": one_line("Covers remaining concrete JD requirement."),
            "evidence": [{"type": "job_description", "quote": req["quote"]}, p_for.primary_code_evidence],
            "expected_keywords": req["keywords"],
        })

    return queue[:10]