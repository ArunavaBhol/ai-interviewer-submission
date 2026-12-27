from typing import Any, Dict, List, Tuple

from .security import one_line


def _numeric_level(obj: Any) -> float:
    if isinstance(obj, dict):
        lvl = obj.get("level")
        if isinstance(lvl, int) and not isinstance(lvl, bool) and 1 <= lvl <= 4:
            return float(lvl)
    return 0.0


def _score_candidate_report(candidate_id: str, report: Dict[str, Any]) -> Tuple[float, Dict[str, Any]]:
    verdict = str(report.get("verdict", "Inconclusive"))
    skills = report.get("skills") if isinstance(report.get("skills"), dict) else {}
    own = _numeric_level(skills.get("ownership"))
    und = _numeric_level(skills.get("understanding"))
    des = _numeric_level(skills.get("design_reasoning"))

    job_fit_entries = report.get("job_fit") if isinstance(report.get("job_fit"), list) else []
    jf_levels = [_numeric_level(e) for e in job_fit_entries if isinstance(e, dict)]
    assessed_jf = [x for x in jf_levels if x > 0]
    mean_jf = (sum(jf_levels) / len(jf_levels)) if jf_levels else 0.0
    coverage_jf = (len(assessed_jf) / len(jf_levels)) if jf_levels else 0.0

    if verdict == "Author":
        verdict_bonus = 35.0
    elif verdict == "Inconclusive":
        verdict_bonus = 18.0
    else:
        verdict_bonus = 0.0

    score = (
        verdict_bonus
        + own * 7.5
        + mean_jf * 6.5
        + des * 1.5
        + und * 0.75
    )

    meta = {
        "candidate": candidate_id,
        "verdict": verdict,
        "ownership": int(own) if own else None,
        "understanding": int(und) if und else None,
        "design_reasoning": int(des) if des else None,
        "mean_job_fit": round(mean_jf, 2),
        "assessed_job_fit": len(assessed_jf),
        "total_job_fit": len(jf_levels),
        "coverage_jf": round(coverage_jf, 2),
        "score": round(score, 4),
    }
    return score, meta


def rank_reports(job_description_path: str, reports: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Stateless, strictly deterministic ranking of N candidate final reports."""
    scored: List[Tuple[Tuple[float, float, float, float, str], Dict[str, Any]]] = []
    for entry in reports:
        cid = entry["candidate"]
        rep = entry.get("report") if isinstance(entry.get("report"), dict) else {}
        score, meta = _score_candidate_report(cid, rep)
        sort_key = (
            -meta["score"],
            -(meta["ownership"] or 0),
            -meta["mean_job_fit"],
            -(meta["design_reasoning"] or 0),
            cid,
        )
        scored.append((sort_key, meta))

    scored.sort(key=lambda x: x[0])

    ranking_out: List[Dict[str, str]] = []
    n = len(scored)
    for idx, (_k, m) in enumerate(scored):
        own_s = f"L{m['ownership']}" if m["ownership"] is not None else "unassessed"
        des_s = f"L{m['design_reasoning']}" if m["design_reasoning"] is not None else "unassessed"
        und_s = f"L{m['understanding']}" if m["understanding"] is not None else "unassessed"
        jf_s = f"{m['mean_job_fit']:.2f}/4 across {m['assessed_job_fit']}/{m['total_job_fit']} JD reqs"

        if m["verdict"] == "Inconclusive":
            above_id = scored[idx - 1][1]["candidate"] if idx > 0 else None
            below_id = scored[idx + 1][1]["candidate"] if idx + 1 < n else None
            shift_note = (
                f"Uncertainty could move this candidate above {above_id} if ownership is verified"
                if above_id
                else (
                    f"Uncertainty could drop this candidate below {below_id} if ownership is disproved"
                    if below_id
                    else "Uncertainty requires follow-up verification"
                )
            )
            reason = (
                f"Inconclusive (not penalized as Not Author): ownership {own_s}, job_fit {jf_s}, "
                f"design {des_s}, understanding {und_s}. {shift_note}."
            )
        elif m["verdict"] == "Author":
            reason = (
                f"Verified Author: ownership {own_s}, job_fit {jf_s}, design {des_s}, understanding {und_s}."
            )
        else:
            reason = (
                f"Not Author (corroborated contradictions): ownership {own_s}, job_fit {jf_s}, "
                f"design {des_s}, understanding {und_s}."
            )

        ranking_out.append({
            "candidate": m["candidate"],
            "reason": one_line(reason),
        })

    return {"ranking": ranking_out}