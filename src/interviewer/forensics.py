import ast
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .security import detect_injections, sanitize_untrusted_text

BULLET_RE = re.compile(r"[-*\u2022][ \t]+(\S.*)")
HEADING_RE = re.compile(r"(#+)[ \t]+(\S.*)")
TITLE_END_RE = re.compile(r"\s+[-|\u2013\u2014]+(?:\s+|$)")

SYMBOL_PATTERNS = {
    ".js": re.compile(r"(?m)^\s*(?:export\s+)?(?:async\s+)?(?:function\s+([A-Za-z_]\w*)|class\s+([A-Za-z_]\w*)|(?:const|let|var)\s+([A-Za-z_]\w*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)"),
    ".ts": re.compile(r"(?m)^\s*(?:export\s+)?(?:async\s+)?(?:function\s+([A-Za-z_]\w*)|class\s+([A-Za-z_]\w*)|interface\s+([A-Za-z_]\w*))"),
    ".go": re.compile(r"(?m)^\s*(?:func\s+(?:\([^)]+\)\s*)?([A-Za-z_]\w*)|type\s+([A-Za-z_]\w*)\s+struct)"),
    ".c": re.compile(r"(?m)^(?:static\s+|inline\s+)?[A-Za-z_][\w\s\*]+?\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"),
    ".cpp": re.compile(r"(?m)^(?:class|struct)\s+([A-Za-z_]\w*)|^[A-Za-z_][\w:<>\s\*&]+?\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"),
    ".h": re.compile(r"(?m)^(?:class|struct|typedef\s+struct)\s+([A-Za-z_]\w*)"),
    ".java": re.compile(r"(?m)^\s*(?:public|private|protected)?\s*(?:static\s+)?(?:class|interface|[\w<>]+)\s+([A-Za-z_]\w*)\s*(?:\(|extends|implements|\{)"),
    ".rs": re.compile(r"(?m)^\s*(?:pub\s+)?(?:async\s+)?(?:fn|struct|enum|trait)\s+([A-Za-z_]\w*)"),
}

MAGIC_CONST_RE = re.compile(r"(?m)^(?P<line>[^\n]*\b([A-Z][A-Z0-9_]{2,})\s*=\s*([^\n#/;]{1,40}))")
TODO_RE = re.compile(r"(?im)(TODO|FIXME|HACK|WORKAROUND|NOTE)\s*[:\-]?\s*(.{3,100})")
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "using", "used",
    "have", "will", "your", "must", "able", "can", "you", "are", "our", "all",
    "any", "not", "but", "was", "were", "has", "had", "how", "why", "what",
    "when", "where", "which", "work", "built", "build", "project", "code", "system",
    "write", "read", "data", "file", "files", "run", "runs", "running", "check", "checks",
    "test", "tests", "tested", "design", "designing", "clear", "simple", "value", "values",
    "wrong", "missing", "should", "after", "again", "own", "example", "tool", "tools",
    "step", "steps", "explain", "return", "returns", "decide", "happen", "experience",
    "against", "including", "such", "about", "understand", "behave", "fails", "failure",
    "well", "good", "make", "made", "more", "most", "some", "each", "other", "than",
    "also", "they", "them", "their", "there", "then", "only", "very", "like", "just",
    "need", "needs", "uses", "based", "given", "part", "parts", "author", "user", "users",
    "language", "complete", "program", "service", "organised", "organized", "written",
    "say", "cover", "would", "change", "under", "new", "constraint", "small", "meaningful",
    "history", "storing", "format", "designed", "yourself", "one", "way",
}


def read_text_file(path: str) -> str:
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def run_git(repo_path: str, args: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", repo_path, "--literal-pathspecs"] + args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def extract_keywords(text: str) -> List[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_+#.-]{1,30}", text.lower())
    seen = set()
    out = []
    for tok in tokens:
        tok = tok.strip(".-")
        if len(tok) < 2 or tok in STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out


def bullet_text(line: str) -> Optional[str]:
    m = BULLET_RE.fullmatch(line.strip())
    return m.group(1) if m else None


def bullet_items(lines: List[str]) -> List[str]:
    items: List[str] = []
    wrapped = False
    for line in lines:
        if bullet_text(line) is not None:
            items.append(line.strip())
            wrapped = True
        elif wrapped and line[:1] in (" ", "\t") and line.strip():
            items[-1] += " " + line.strip()
        else:
            wrapped = False
    return items


def parse_jd_requirements(jd_text: str) -> List[Dict[str, Any]]:
    lines = jd_text.splitlines()
    section: List[str] = []
    level: Optional[int] = None
    has_section = False
    for line in lines:
        heading = HEADING_RE.fullmatch(line.strip())
        if heading is not None:
            if level is not None and len(heading.group(1)) <= level:
                level = None
            h_text = heading.group(2).lower()
            if level is None and (
                h_text.startswith("requirement")
                or h_text.startswith("what we look for")
                or h_text.startswith("skills")
                or h_text.startswith("qualifications")
            ):
                level = len(heading.group(1))
                has_section = True
            section.append("")
        elif level is not None:
            section.append(line)

    raw_bullets = bullet_items(section if has_section else lines)
    reqs: List[Dict[str, Any]] = []
    for raw in raw_bullets:
        clean = bullet_text(raw) or raw
        anchor_kws: List[str] = []
        if ":" in clean[:40]:
            prefix = clean.split(":", 1)[0]
            anchor_kws = extract_keywords(prefix)
        reqs.append({
            "requirement": clean,
            "quote": raw,
            "anchor_keywords": anchor_kws,
            "keywords": extract_keywords(clean),
        })
    return reqs


def find_resume_projects(resume_text: str, repos: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    lines = resume_text.splitlines()
    matched: List[Dict[str, Any]] = []
    used_names = set()

    for repo in repos:
        link_re = re.compile(re.escape(repo["url"]) + r"(?![\w-])")
        found_idx = None
        for idx, line in enumerate(lines):
            if link_re.search(line) is not None:
                found_idx = idx
                break
        if found_idx is None:
            slug_re = re.compile(re.escape(repo["name"]), re.I)
            for idx, line in enumerate(lines):
                if slug_re.search(line) is not None:
                    found_idx = idx
                    break

        if found_idx is not None:
            line = lines[found_idx]
            match = link_re.search(line)
            title = line[: match.start()].strip() if match else line.strip()
            if not title and found_idx > 0:
                title = lines[found_idx - 1].strip()
            name = TITLE_END_RE.split(title)[0].strip(" \t:(-*#")
            below: List[str] = []
            for follow_idx in range(found_idx + 1, len(lines)):
                following = lines[follow_idx]
                wrapped = bool(below) and following[:1] in (" ", "\t") and bool(following.strip())
                if bullet_text(following) is None and not wrapped:
                    break
                below.append(following)
            claims = [
                {"claim": bullet_text(b) or b, "quote": b}
                for b in bullet_items(below)
            ]
        else:
            name = repo["name"]
            claims = []

        if not name:
            name = repo["name"]
        while name in used_names:
            name = f"{name} ({repo['name']})"
        used_names.add(name)
        matched.append({
            "name": name,
            "repo": repo["name"],
            "url": repo["url"],
            "path": repo["path"],
            "claims": claims,
        })

    return matched


@dataclass
class SymbolInfo:
    name: str
    kind: str
    path: str
    start_line: int
    end_line: int
    complexity: int = 1
    calls: List[str] = field(default_factory=list)


@dataclass
class CommitInfo:
    sha: str
    timestamp: int
    author_name: str
    author_email: str
    subject: str
    insertions: int = 0
    deletions: int = 0
    files: List[str] = field(default_factory=list)


@dataclass
class RepoForensics:
    repo: str
    path: str
    head_sha: str
    files: List[str]
    line_counts: Dict[str, int]
    languages: Dict[str, int]
    dependencies: List[str]
    commits: List[CommitInfo]
    symbols: List[SymbolInfo]
    magic_constants: List[Dict[str, Any]]
    todos: List[Dict[str, Any]]
    refactors: List[Dict[str, Any]]
    entrypoints: List[str]
    readme_path: Optional[str]
    readme_summary: str
    code_corpus_keywords: List[str]
    build_status: str
    build_command: str
    build_exit_code: int
    run_command: Optional[str]
    run_exit_code: Optional[int]
    build_log_first_line: Optional[str]
    build_error_line: Optional[str]
    run_error_line: Optional[str]
    injection_hits: List[str]
    largest_commit_ratio: float
    commit_span_minutes: float
    unique_authors: int
    has_tests: bool
    primary_code_evidence: Dict[str, Any]
    head_commit_evidence: Dict[str, Any]


def _parse_python_symbols(path: str, text: str) -> List[SymbolInfo]:
    symbols: List[SymbolInfo] = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return symbols
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = getattr(node, "lineno", 1)
            end = getattr(node, "end_lineno", start)
            comp = 1
            calls = []
            for child in ast.walk(node):
                if isinstance(child, (ast.If, ast.For, ast.While, ast.Try, ast.ExceptHandler, ast.With)):
                    comp += 1
                elif isinstance(child, ast.Call):
                    if isinstance(child.func, ast.Name):
                        calls.append(child.func.id)
                    elif isinstance(child.func, ast.Attribute):
                        calls.append(child.func.attr)
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            symbols.append(SymbolInfo(
                name=node.name,
                kind=kind,
                path=path,
                start_line=int(start),
                end_line=int(max(start, end)),
                complexity=comp,
                calls=sorted(set(calls))[:10],
            ))
    return symbols


def _parse_regex_symbols(path: str, ext: str, text: str) -> List[SymbolInfo]:
    pat = SYMBOL_PATTERNS.get(ext)
    if pat is None:
        return []
    lines = text.splitlines()
    total = max(1, len(lines))
    symbols: List[SymbolInfo] = []
    for match in pat.finditer(text):
        name = next((g for g in match.groups() if g), None)
        if not name or name in ("if", "for", "while", "switch", "return", "catch"):
            continue
        start = text[: match.start()].count("\n") + 1
        end = min(total, start + 25)
        snippet = "\n".join(lines[start - 1 : end])
        comp = 1 + len(re.findall(r"\b(if|for|while|case|catch|&&|\|\|)\b", snippet))
        symbols.append(SymbolInfo(
            name=name,
            kind="symbol",
            path=path,
            start_line=int(start),
            end_line=int(end),
            complexity=comp,
        ))
    return symbols


def _extract_dependencies(files: Dict[str, str]) -> List[str]:
    deps = set()
    for path, content in sorted(files.items()):
        base = os.path.basename(path).lower()
        if base == "package.json":
            for m in re.finditer(r'"([a-zA-Z0-9_@/-]+)"\s*:\s*"[\^~0-9]', content):
                deps.add(m.group(1))
        elif base in ("requirements.txt", "pyproject.toml"):
            for m in re.finditer(r"(?m)^\s*([a-zA-Z0-9_.-]{2,40})\s*(?:==|>=|<=|~=)", content):
                deps.add(m.group(1).lower())
        elif base == "go.mod":
            for m in re.finditer(r"(?m)^\s*([a-zA-Z0-9._/-]+/[a-zA-Z0-9._-]+)\s+v[0-9]", content):
                deps.add(m.group(1))
        elif base == "cargo.toml":
            for m in re.finditer(r"(?m)^\s*([a-zA-Z0-9_-]{2,40})\s*=\s*\"[0-9]", content):
                deps.add(m.group(1))
        elif base in ("makefile", "cmakelists.txt", "dockerfile"):
            deps.add(base)
    return sorted(deps)[:30]


def _find_error_line(text: str) -> Optional[str]:
    if not text:
        return None
    err_re = re.compile(r"(error|fail|exception|traceback|undefined|panic|assert|cannot|not found)", re.I)
    for line in text.splitlines():
        s = line.strip()
        if s and err_re.search(s):
            return s[:140]
    return None


def analyze_repository(
    repo_name: str,
    repo_path: str,
    build_result: Optional[Dict[str, Any]],
) -> RepoForensics:
    head_sha = run_git(repo_path, ["rev-parse", "main"]).stdout.decode("ascii", "replace").strip()
    ls_out = run_git(repo_path, ["ls-tree", "-r", "-z", "main"]).stdout
    files: List[str] = []
    for entry in ls_out.split(b"\0"):
        if not entry:
            continue
        meta, _tab, name = entry.partition(b"\t")
        mode = meta.split(b" ")[0]
        if mode in (b"100644", b"100755"):
            try:
                files.append(name.decode("utf-8"))
            except UnicodeDecodeError:
                pass
    files.sort()

    log_raw = run_git(
        repo_path,
        ["log", "main", "--reverse", "--format=@@COMMIT@@%H|%at|%an|%ae|%s", "--numstat"],
    ).stdout.decode("utf-8", "replace")

    commits: List[CommitInfo] = []
    injection_hits: List[str] = []
    cur: Optional[CommitInfo] = None
    for line in log_raw.splitlines():
        if line.startswith("@@COMMIT@@"):
            parts = line[len("@@COMMIT@@") :].split("|", 4)
            if len(parts) == 5:
                sha, ts_s, an, ae, subj = parts
                hits = detect_injections(subj)
                injection_hits.extend(hits)
                cur = CommitInfo(
                    sha=sha.strip(),
                    timestamp=int(ts_s) if ts_s.isdigit() else 0,
                    author_name=an.strip(),
                    author_email=ae.strip().lower(),
                    subject=subj.strip(),
                )
                commits.append(cur)
        elif cur is not None and "\t" in line:
            parts = line.split("\t")
            if len(parts) == 3:
                ins = int(parts[0]) if parts[0].isdigit() else 0
                dels = int(parts[1]) if parts[1].isdigit() else 0
                cur.insertions += ins
                cur.deletions += dels
                cur.files.append(parts[2])

    total_ins = sum(c.insertions for c in commits) or 1
    max_ins = max((c.insertions for c in commits), default=0)
    largest_commit_ratio = round(max_ins / total_ins, 4)
    timestamps = [c.timestamp for c in commits if c.timestamp > 0]
    commit_span_minutes = round((max(timestamps) - min(timestamps)) / 60.0, 2) if len(timestamps) >= 2 else 0.0
    unique_authors = len({c.author_email or c.author_name for c in commits})

    refactors: List[Dict[str, Any]] = []
    refactor_kw = re.compile(r"\b(fix|refactor|replace|switch|bug|race|leak|retry|timeout|lock|cache|migrate|optimiz|handle|edge)\b", re.I)
    for c in commits[1:]:
        if refactor_kw.search(c.subject) or (c.deletions >= 10 and c.insertions >= 10):
            refactors.append({
                "commit": c.sha,
                "subject": sanitize_untrusted_text(c.subject)[0][:120],
                "files": sorted(c.files)[:5],
                "insertions": c.insertions,
                "deletions": c.deletions,
            })

    line_counts: Dict[str, int] = {}
    languages: Dict[str, int] = {}
    file_texts: Dict[str, str] = {}
    symbols: List[SymbolInfo] = []
    magic_constants: List[Dict[str, Any]] = []
    todos: List[Dict[str, Any]] = []
    entrypoints: List[str] = []
    readme_path: Optional[str] = None
    has_tests = False
    corpus_tokens = set()

    ext_to_lang = {
        ".py": "python", ".js": "javascript", ".ts": "typescript",
        ".go": "golang", ".c": "c", ".cpp": "c++", ".rs": "rust",
        ".java": "java", ".sql": "sql", ".sh": "bash",
    }

    for rel in files:
        blob = run_git(repo_path, ["cat-file", "blob", "main:" + rel]).stdout
        if b"\x00" in blob[:2048]:
            continue
        raw_lines = blob.split(b"\n")
        if raw_lines and raw_lines[-1] == b"":
            raw_lines.pop()
        lcount = len(raw_lines)
        line_counts[rel] = lcount
        if lcount == 0 or len(blob) > 300_000:
            continue
        text = blob.decode("utf-8", "replace")
        file_texts[rel] = text

        hits = detect_injections(text)
        injection_hits.extend(hits)

        ext = os.path.splitext(rel)[1].lower()
        if ext:
            languages[ext] = languages.get(ext, 0) + lcount
            if ext in ext_to_lang:
                corpus_tokens.add(ext_to_lang[ext])

        lower = rel.lower()
        base = os.path.basename(lower)
        if "/" not in rel and base.startswith("readme"):
            readme_path = rel
        if "test" in lower or "spec" in lower:
            has_tests = True
        if base in ("main.py", "app.py", "server.py", "index.js", "server.js", "app.js", "main.go", "main.c", "main.cpp", "main.rs", "cli.py"):
            entrypoints.append(rel)

        corpus_tokens.update(extract_keywords(rel))
        corpus_tokens.update(extract_keywords(text[:8000]))

        if ext == ".py":
            symbols.extend(_parse_python_symbols(rel, text))
        elif ext in SYMBOL_PATTERNS:
            symbols.extend(_parse_regex_symbols(rel, ext, text))

        if ext in (".py", ".js", ".ts", ".go", ".c", ".cpp", ".h", ".java", ".rs"):
            for m in MAGIC_CONST_RE.finditer(text):
                ln = text[: m.start()].count("\n") + 1
                magic_constants.append({
                    "repo": repo_name,
                    "path": rel,
                    "line": int(ln),
                    "name": m.group(2),
                    "value": m.group(3).strip()[:40],
                })
                if len(magic_constants) >= 12:
                    break
            for m in TODO_RE.finditer(text):
                ln = text[: m.start()].count("\n") + 1
                todos.append({
                    "repo": repo_name,
                    "path": rel,
                    "line": int(ln),
                    "tag": m.group(1).upper(),
                    "text": sanitize_untrusted_text(m.group(2).strip())[0][:100],
                })

    symbols.sort(key=lambda s: (-s.complexity, s.path, s.start_line))
    dependencies = _extract_dependencies(file_texts)

    readme_summary = ""
    if readme_path and readme_path in file_texts:
        clean_rd, _ = sanitize_untrusted_text(file_texts[readme_path])
        non_empty = [ln.strip() for ln in clean_rd.splitlines() if ln.strip() and not ln.strip().startswith("```")]
        readme_summary = " ".join(non_empty[:4])[:320]

    build_status = build_result["status"] if build_result else "unknown"
    build_command = build_result["build_command"] if build_result else ""
    build_exit_code = int(build_result["build_exit_code"]) if build_result else -1
    run_command = build_result.get("run_command") if build_result else None
    run_exit_code = build_result.get("run_exit_code") if build_result else None
    build_log_first_line = None
    build_error_line = None
    run_error_line = None

    if build_result:
        b_log = read_text_file(build_result["build_log_path"])
        injection_hits.extend(detect_injections(b_log))
        b_lines = [ln.strip() for ln in b_log.splitlines() if ln.strip()]
        if b_lines:
            build_log_first_line = b_lines[0][:120]
        build_error_line = _find_error_line(b_log)
        if build_result.get("run_output_path"):
            r_out = read_text_file(build_result["run_output_path"])
            injection_hits.extend(detect_injections(r_out))
            run_error_line = _find_error_line(r_out)

    primary_file = None
    if entrypoints and line_counts.get(entrypoints[0], 0) > 0:
        primary_file = entrypoints[0]
    elif symbols:
        primary_file = symbols[0].path
    elif readme_path and line_counts.get(readme_path, 0) > 0:
        primary_file = readme_path
    else:
        for f in files:
            if line_counts.get(f, 0) > 0:
                primary_file = f
                break

    if primary_file is not None:
        end_ln = min(line_counts[primary_file], 15)
        primary_code_ev = {
            "type": "code",
            "repo": repo_name,
            "path": primary_file,
            "start_line": 1,
            "end_line": int(max(1, end_ln)),
        }
    else:
        primary_code_ev = {"type": "commit", "repo": repo_name, "commit": head_sha}

    head_commit_ev = {"type": "commit", "repo": repo_name, "commit": head_sha}

    return RepoForensics(
        repo=repo_name,
        path=repo_path,
        head_sha=head_sha,
        files=files,
        line_counts=line_counts,
        languages=languages,
        dependencies=dependencies,
        commits=commits,
        symbols=symbols[:40],
        magic_constants=magic_constants[:12],
        todos=todos[:10],
        refactors=refactors[:10],
        entrypoints=entrypoints,
        readme_path=readme_path,
        readme_summary=readme_summary,
        code_corpus_keywords=sorted(corpus_tokens),
        build_status=build_status,
        build_command=build_command,
        build_exit_code=build_exit_code,
        run_command=run_command,
        run_exit_code=run_exit_code,
        build_log_first_line=build_log_first_line,
        build_error_line=build_error_line,
        run_error_line=run_error_line,
        injection_hits=sorted(set(injection_hits)),
        largest_commit_ratio=largest_commit_ratio,
        commit_span_minutes=commit_span_minutes,
        unique_authors=unique_authors,
        has_tests=has_tests,
        primary_code_evidence=primary_code_ev,
        head_commit_evidence=head_commit_ev,
    )