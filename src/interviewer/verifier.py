import re
import subprocess
from typing import Any, Dict, List, Optional, Tuple

from .security import one_line

_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_SPACE_RUN = re.compile(r"[ \t\r\n]+")
_FILE_MODES = ("100644", "100755")
REPO_EVIDENCE_TYPES = ("code", "commit", "build")


def normalize_text(text: str) -> str:
    return _SPACE_RUN.sub(" ", text).strip(" ")


def is_valid_path(path: str) -> bool:
    if not isinstance(path, str) or not path or "\0" in path or path.startswith("/"):
        return False
    try:
        if len(path.encode("utf-8")) > 4096:
            return False
    except UnicodeError:
        return False
    for seg in path.split("/"):
        if seg in ("", ".", ".."):
            return False
    return True


class EvidenceVerifier:
    """Programmatically validates every citation identically to harness/reference.py and harness/validate.py."""

    def __init__(
        self,
        repos: List[Dict[str, str]],
        resume_text: str,
        jd_text: str,
        build_texts: Dict[str, List[str]],
    ):
        self.repo_paths: Dict[str, str] = {r["name"]: r["path"] for r in repos}
        self.repo_names: List[str] = sorted(self.repo_paths.keys())
        self.resume_norm: str = normalize_text(resume_text)
        self.jd_norm: str = normalize_text(jd_text)
        self.build_norms: Dict[str, List[str]] = {
            repo: [normalize_text(t) for t in texts if t]
            for repo, texts in build_texts.items()
        }
        self.answers_norm: Dict[int, str] = {}
        self._line_cache: Dict[Tuple[str, str], Optional[int]] = {}
        self._commit_cache: Dict[Tuple[str, str], bool] = {}

    def record_answer(self, turn: int, answer: str) -> None:
        self.answers_norm[int(turn)] = normalize_text(answer or "")

    def _git(self, repo: str, args: List[str]) -> subprocess.CompletedProcess:
        path = self.repo_paths[repo]
        return subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", path, "--literal-pathspecs"] + args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def line_count(self, repo: str, path: str) -> Optional[int]:
        if repo not in self.repo_paths or not is_valid_path(path):
            return None
        key = (repo, path)
        if key in self._line_cache:
            return self._line_cache[key]
        listed = self._git(repo, ["ls-tree", "-z", "main", "--", path])
        entries = [e for e in listed.stdout.split(b"\0") if e]
        target = path.encode("utf-8")
        mode = None
        for entry in entries:
            meta, _tab, name = entry.partition(b"\t")
            if name == target:
                mode = meta.split(b" ")[0].decode("ascii", "replace")
                break
        if listed.returncode != 0 or mode not in _FILE_MODES:
            self._line_cache[key] = None
            return None
        blob = self._git(repo, ["cat-file", "blob", "main:" + path])
        if blob.returncode != 0:
            self._line_cache[key] = None
            return None
        lines = blob.stdout.split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        count = len(lines)
        self._line_cache[key] = count
        return count

    def commit_exists(self, repo: str, commit: str) -> bool:
        if repo not in self.repo_paths or not isinstance(commit, str) or not _COMMIT_RE.fullmatch(commit):
            return False
        key = (repo, commit)
        if key in self._commit_cache:
            return self._commit_cache[key]
        found = self._git(repo, ["rev-parse", "--verify", "--quiet", commit + "^{commit}"])
        full = found.stdout.decode("ascii", "replace").strip()
        if found.returncode != 0 or not full:
            self._commit_cache[key] = False
            return False
        anc = self._git(repo, ["merge-base", "--is-ancestor", full, "main"])
        ok = anc.returncode == 0
        self._commit_cache[key] = ok
        return ok

    def verify_item(self, item: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(item, dict):
            return None
        kind = item.get("type")
        if kind == "code":
            repo = item.get("repo")
            path = item.get("path")
            try:
                start_line = int(item.get("start_line"))
                end_line = int(item.get("end_line"))
            except (TypeError, ValueError):
                return None
            if isinstance(item.get("start_line"), bool) or isinstance(item.get("end_line"), bool):
                return None
            count = self.line_count(repo, path)
            if count is None or count < 1:
                return None
            start_line = max(1, min(start_line, count))
            end_line = max(start_line, min(end_line, count))
            return {
                "type": "code",
                "repo": repo,
                "path": path,
                "start_line": int(start_line),
                "end_line": int(end_line),
            }

        if kind == "commit":
            repo = item.get("repo")
            commit = str(item.get("commit", "")).strip().lower()
            if self.commit_exists(repo, commit):
                return {"type": "commit", "repo": repo, "commit": commit}
            return None

        if kind == "build":
            repo = item.get("repo")
            if repo not in self.repo_paths:
                return None
            if "quote" in item and item["quote"] is not None:
                quote = str(item["quote"]).strip()
                norm_q = normalize_text(quote)
                if norm_q and any(norm_q in src for src in self.build_norms.get(repo, [])):
                    return {"type": "build", "repo": repo, "quote": quote}
                return {"type": "build", "repo": repo}
            return {"type": "build", "repo": repo}

        if kind == "answer":
            try:
                turn = int(item.get("turn"))
            except (TypeError, ValueError):
                return None
            if isinstance(item.get("turn"), bool):
                return None
            quote = str(item.get("quote", "")).strip()
            norm_q = normalize_text(quote)
            ans = self.answers_norm.get(turn, "")
            if norm_q and ans and norm_q in ans:
                return {"type": "answer", "turn": int(turn), "quote": quote}
            return None

        if kind == "resume":
            quote = str(item.get("quote", "")).strip()
            norm_q = normalize_text(quote)
            if norm_q and norm_q in self.resume_norm:
                return {"type": "resume", "quote": quote}
            return None

        if kind == "job_description":
            quote = str(item.get("quote", "")).strip()
            norm_q = normalize_text(quote)
            if norm_q and norm_q in self.jd_norm:
                return {"type": "job_description", "quote": quote}
            return None

        return None

    def verify_list(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        valid: List[Dict[str, Any]] = []
        seen = set()
        for item in items or []:
            checked = self.verify_item(item)
            if checked is None:
                continue
            sig = tuple(sorted(checked.items()))
            if sig not in seen:
                seen.add(sig)
                valid.append(checked)
        return valid

    @staticmethod
    def has_repo_evidence(items: List[Dict[str, Any]]) -> bool:
        return any(i.get("type") in REPO_EVIDENCE_TYPES for i in items)

    @staticmethod
    def has_answer_evidence(items: List[Dict[str, Any]]) -> bool:
        return any(i.get("type") == "answer" for i in items)

    @staticmethod
    def ensure_single_line(text: Optional[str]) -> Optional[str]:
        if text is None:
            return None
        s = one_line(text)
        return s if s else None