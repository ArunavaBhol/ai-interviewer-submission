# Optional Bonus Pipeline (`bonus/sourcing_pipeline.py`)

This module is strictly isolated from offline interview and ranking execution.

## 1. JD Vagueness Gate (`evaluate_and_extract_jd`)
- Rejects job descriptions that fail any of: `<25` words, `<2` concrete technical stack keywords, missing engineering deliverables/action verbs, or lacking structured requirements.
- On valid JDs, parses explicit `must_have` and `good_to_have` lists.

## 2. Public ToS-Compliant Discovery & Verification
- **Service Used:** GitHub Public REST API (`https://api.github.com/search/repositories` and `/repos/{owner}/{repo}/commits`).
- **Terms & Rate Limits:** Official public API documented under GitHub Acceptable Use / API Terms (no authentication scraping, no behind-login crawling). Respects standard rate limits (60 req/hr unauthenticated, 5,000 req/hr with optional `GITHUB_TOKEN`).
- **Candidate Verification Heuristics:**
  1. Owner must be an individual `User` account (not an organization).
  2. Repository must be `fork:false` with non-trivial size (`>= 20 KB`).
  3. Recent commit authorship check: verifies `>= 3` commits authored directly by the candidate and `>= 50%` authorship share on the sampled commit history.