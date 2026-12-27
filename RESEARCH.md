# Research: Evaluating Candidate Projects in Technical Interviews

## 1. How Candidate Projects Are Evaluated Today

Having gone through technical hiring processes like the Amazon SDE Intern interview and Flipkart GRiD, and having used platforms like HackerRank and HireVue, I saw firsthand how little actual attention candidate projects usually get during screening. Most hiring pipelines still follow a fairly rigid funnel:

- **Resume shortlisting:** Either an ATS keyword filter or a recruiter spends less than a minute scanning a PDF. In practice, college tier and brand names carry way more weight than the projects listed underneath. Coming from a Tier-3 college, it feels noticeably harder to even get your projects read seriously compared to candidates from Tier-1 institutes, even when you have built working software from scratch.
- **Online coding assessments (HackerRank, CodeSignal, Codility):** These measure how fast a candidate can solve timed Data Structures and Algorithms puzzles under proctoring. They say almost nothing about whether the candidate can organize a multi-file repo, write tests, debug a messy build, or make engineering trade-offs.
- **Asynchronous video and AI screens (HireVue, micro1, Mercer Mettl, Karat):** Platforms like HireVue ask pre-recorded behavioral or high-level technical questions and evaluate speech delivery, clarity, or generic rubric keywords. Newer LLM-based voice/chat interviewers ask follow-up questions on resume bullet points, but they usually only read the text of the resume, not the actual repository.
- **Live human technical interviews:** A human engineer reads the resume five minutes before the call and asks something broad like "Tell me about your main project." Because interviewers are busy and interview dozens of applicants, they almost never have time to clone two repositories, inspect git commit logs, read the actual source files, or check whether the project even builds.

## 2. What Existing Tools Do Well and Where They Fail

Each existing approach solves one piece of hiring, but all of them break down on the specific problem of verifying project ownership and real engineering depth.

- **Coding test platforms (HackerRank / LeetCode-style OA):**
  - *What they do well:* Standardized, scalable, easy to auto-grade deterministically across thousands of applicants.
  - *Where they fail:* They test isolated algorithmic speed rather than software engineering. A student who grinds 400 standard problems can pass while never having built or maintained a real project, while a strong builder who does not memorize obscure DP tricks gets filtered out early.
- **One-way video screening (HireVue and similar tools):**
  - *What they do well:* Fast screening for large hiring drives where recruiters cannot speak to everyone.
  - *Where they fail:* They heavily reward spoken fluency, confidence on camera, and polished English. A genuine engineer who is nervous or speaks briefly in imperfect English looks worse than someone reciting memorized buzzwords smoothly.
- **Resume-only review and college-tier filtering:**
  - *What they do well:* Cheap and fast at the top of the funnel.
  - *Where they fail:* With the rise of "vibe coding" and AI code generation, almost anyone can copy-paste or prompt an entire repository in an afternoon, slap impressive buzzwords like Redis, JWT, Docker, or Kubernetes onto their resume, and submit a link that looks great on paper. Reading a resume alone cannot separate someone who wrote and debugged every module from someone who just copied a repo and skimmed the README.
- **Generic AI interviewers (chatbots reading only the resume or a single code snippet):**
  - *What they do well:* Can hold a conversation at scale and probe basic concepts.
  - *Where they fail:* Without grounding in the full repository and git history, they ask surface-level questions ("What does this app do?", "Why did you choose Python?") that a candidate can easily answer by skimming the README or pasting the question into another AI tab during the interview. They also hallucinate file paths or claims, and they are vulnerable to prompt injection if a candidate hides instructions in a README or types override commands into the chat.

## 3. Methods Studied and Why They Were Chosen or Rejected

Before settling on the final architecture, I looked at different models and techniques across three areas: understanding code, picking good questions, and judging answers fairly.

### A. Understanding Code and Project History

- **Pure LLM ingestion (dumping the whole repo into a large prompt) — Rejected:**
  - Initially, I thought about feeding files straight into models like ChatGPT or DeepSeek. First, hosted APIs like ChatGPT are completely disallowed here because the system must run locally with zero network access. Second, even with local models, stuffing an entire repository into context on a single 16 GB T4 GPU is slow, blows up KV cache memory, and still causes the model to hallucinate line numbers, file paths, or commit hashes.
- **Static analysis + Git forensics before any LLM call — Chosen:**
  - Every repository is already a real git clone with full history on `main`, alongside build logs and run outputs. Using deterministic tools (`git log --numstat`, `git ls-tree`, `git cat-file`, Python's `ast` module, and language-specific regex symbol extractors for JS/TS/Java/Go/C/C++/Rust) extracts exact 1-indexed line numbers, complexity hotspots, refactor commits, magic constants, TODO notes, dependencies, and build failures in under 2 seconds with zero hallucination.
  - I considered integrating full `tree-sitter` grammars for every language, which would give cleaner ASTs for Java, C++, and JavaScript. I held off on bundling multiple compiled tree-sitter bindings to keep installation simple, portable, and strictly pinned across Kaggle and Docker, though upgrading to tree-sitter is the clearest next improvement.

### B. Selecting a Local Model

- **Hosted APIs (ChatGPT / OpenAI / Anthropic / Gemini) — Rejected:**
  - Violates the offline local-only rule and creates external latency and privacy risks.
- **Large local models (DeepSeek 14B/32B, 30B+ coding models) — Rejected:**
  - I looked at DeepSeek models because they are strong at code reasoning, but 14B-32B weights either do not fit comfortably in 16 GB VRAM alongside an 8K context window on a Tesla T4 or push per-turn inference close to or past the 20-second hard timeout.
- **Qwen2.5-Coder-7B-Instruct (Q4_K_M GGUF via llama-cpp-python) — Chosen:**
  - At 4-bit `Q4_K_M` quantization (~4.4 GB on disk), `Qwen2.5-Coder-7B-Instruct` uses around 5.1 GB VRAM and 5.0 GB system RAM on a single T4 GPU. It is specifically trained on code, supports greedy deterministic decoding (`temperature=0`, `top_k=1`, fixed seed) and JSON-schema constrained output, and finishes answer evaluations in ~5.9 seconds on average (well below the 20-second cap).

### C. Choosing Questions That Resist Skimming and AI Assistance

- **Generic behavioral / high-level questions — Rejected:**
  - Questions like "Tell me about your project" or "What challenges did you face?" can be faked easily by someone who read the README for five minutes or asked an LLM to summarize the code.
- **Forensic anti-skimmer probes tied to the 4-level skill scale — Chosen:**
  - Someone who actually built a repo knows *why* a past commit refactored one file into another, *why* a weird constant like `STEP = 1024` exists at a specific line, *why* a build failed or needed a workaround, and *what breaks* if load increases 10x across two interacting modules. Grounding questions in real commit diffs, complexity hotspots, constants, and build logs makes it much harder for a vibe-coder or copy-paster to bluff, while keeping questions fair for genuine authors.

### D. Judging Answers Fairly

- **Pure LLM free-form grading — Rejected:**
  - LLMs naturally give higher marks to long, polished, confident paragraphs and penalize short or broken-English replies. They can also be tricked by prompt injection hidden inside code comments or candidate answers.
- **Hybrid substance scoring + PII isolation + programmatic citation checking — Chosen:**
  - Candidate PII (name, college/university, email, phone, location, gender pronouns) is stripped before any model prompt so college tier or background can never bias a judgment.
  - Untrusted text from both repos and answers is scanned for override patterns and wrapped in explicit data delimiters.
  - Technical substance is scored on concrete mechanisms, code symbols, and factual contradictions against verified repo facts rather than grammar or answer length.
  - Every single evidence citation (file path, line range, commit hash, build log quote, answer quote) is checked programmatically against the real repo and transcript before leaving the system.

## 4. Bonus Pipeline Research: Public Candidate Sourcing and Verification

For the optional internet-enabled sourcing feature (`bonus/sourcing_pipeline.py`), which runs completely separately from the offline interviews, I studied how to find and verify real builders using only public, Terms-of-Service-compliant data.

### Services Used and Terms & Conditions

- **GitHub Public REST API (`https://api.github.com/search/repositories` and `/repos/{owner}/{repo}/commits`):**
  - *Why chosen:* GitHub explicitly provides a documented public REST API for querying public repositories and public commit metadata without scraping HTML behind a login wall. Under GitHub's Acceptable Use Policies and API Terms, automated access to public repository endpoints is permitted as long as rate limits are respected (60 requests/hour unauthenticated, or 5,000 requests/hour with a standard personal token), a valid `User-Agent` header is sent, and private/personal data is not harvested for spam or resale.
- **LinkedIn / private job boards — Rejected:**
  - Scraping LinkedIn or behind-login sites violates their Terms of Service and produces resume claims rather than verifiable code anyway.

### Sourcing and Verification Pipeline Design

1. **JD Vagueness Gate:** Before touching the internet, the pipeline checks whether the job description is concrete enough to source against. If it has fewer than 25 words, fewer than 2 concrete technical stack terms, no clear engineering action scope, or no structured requirements, the pipeline refuses it and lists exactly what is missing. For valid JDs, it extracts structured `must_have` and `good_to_have` requirements.
2. **Public Discovery:** Uses the extracted technical stack keywords to query GitHub's public search API for original (`fork:false`), active repositories with real community signal (`stars:>5`).
3. **Authorship Verification:** Instead of trusting profile bios, the pipeline checks each candidate's repository directly:
   - Confirms the owner is an individual `User` account (not an organization).
   - Checks that the repository is not a fork and has non-trivial code size (`>= 20 KB`).
   - Fetches up to 20 recent commits via the public commits API and verifies that the candidate directly authored at least 3 commits and accounts for at least 50% of the sampled commit history.
