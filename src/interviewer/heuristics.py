from dataclasses import dataclass
from typing import Any, Dict, Union


@dataclass(frozen=True)
class HeuristicSpec:
    id: str
    name: str
    threshold: Union[int, float, str]
    source: str
    description: str


HEURISTIC_REGISTRY: Dict[str, HeuristicSpec] = {
    "git_bulk_dump_ratio": HeuristicSpec(
        id="git_bulk_dump_ratio",
        name="Largest single-commit insertion ratio on main",
        threshold=0.85,
        source="Empirical software-engineering git-history baseline: genuine multi-step development typically spreads code across multiple commits; >=0.85 in <=2 commits triggers deeper ownership probing only (never auto-fails).",
        description="Fraction of total inserted lines landing in the single largest commit.",
    ),
    "git_commit_burst_minutes": HeuristicSpec(
        id="git_commit_burst_minutes",
        name="Total elapsed commit span on main (minutes)",
        threshold=15.0,
        source="Engineering development-cadence baseline: >=3 commits authored within <=15 minutes may indicate scripted/re-uploaded history; triggers debugging-history probes without penalizing authorship directly.",
        description="Minutes between earliest and latest commit timestamps on main.",
    ),
    "resume_claim_match_ratio": HeuristicSpec(
        id="resume_claim_match_ratio",
        name="Resume claim keyword-to-repository verification ratio",
        threshold=0.50,
        source="Static traceability rubric: a claim requires >=50% concrete technical token overlap with committed source/build artifacts to be marked verified rather than unverifiable.",
        description="Proportion of technical keywords in a resume claim backed by repo files/symbols.",
    ),
    "answer_substance_author_threshold": HeuristicSpec(
        id="answer_substance_author_threshold",
        name="Mean verified technical substance score across answered turns",
        threshold=0.55,
        source="Calibrated on technical-substance vs. surface-fluency rubric: requires candidate answers to accurately explain >=55% of probed code mechanisms/trade-offs for Author verdict.",
        description="Substance-only accuracy score in [0.0, 1.0], invariant to grammar or answer length.",
    ),
    "not_author_contradiction_threshold": HeuristicSpec(
        id="not_author_contradiction_threshold",
        name="Corroborated code/history contradictions required for Not Author",
        threshold=2,
        source="Conservative calibration policy (problem statement: false accusations of genuine authors cost more than missed cheaters): requires >=2 corroborated contradictions AND mean substance <=0.30 before assigning Not Author.",
        description="Count of distinct turns contradicting verified repository code, git history, or prior answers.",
    ),
    "min_turns_for_verdict": HeuristicSpec(
        id="min_turns_for_verdict",
        name="Minimum substantive turns required for conclusive verdict",
        threshold=3,
        source="Conservative calibration policy: fewer than 3 answered turns provides insufficient cross-area signal; system outputs Inconclusive rather than guessing.",
        description="Count of non-empty candidate answers recorded in the interview.",
    ),
    "ai_only_early_stop_turns": HeuristicSpec(
        id="ai_only_early_stop_turns",
        name="Minimum turns before AI-only mode may end interview early",
        threshold=5,
        source="Protocol coverage requirement: ensures Ownership, Understanding, Design reasoning, and Job Fit are each probed at least once before stopping under the 10-question cap.",
        description="Minimum turns before early termination check in ai_only mode.",
    ),
    "prompt_injection_signals": HeuristicSpec(
        id="prompt_injection_signals",
        name="Detected prompt-injection directive patterns (repo + answers)",
        threshold=1,
        source="Security hardening policy: >=1 matched override directive is neutralized before LLM scoring and logged transparently with zero impact on technical scoring.",
        description="Count of untrusted instruction-override patterns intercepted by security.py.",
    ),
}


def make_heuristic_entry(
    spec_id: str,
    raw_value: Union[int, float, str],
    verdict: str,
    suffix: str = "",
) -> Dict[str, Any]:
    spec = HEURISTIC_REGISTRY[spec_id]
    name = f"{spec.name} ({suffix})" if suffix else spec.name
    return {
        "name": name,
        "raw_value": raw_value,
        "threshold": spec.threshold,
        "verdict": verdict,
        "source": spec.source,
    }