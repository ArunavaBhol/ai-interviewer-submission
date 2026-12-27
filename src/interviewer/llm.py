import contextlib
import hashlib
import json
import os
import re
import sys
import time
from typing import Any, Dict, Optional

from . import config


@contextlib.contextmanager
def _suppress_c_stdout():
    """Redirect OS fd 1 -> fd 2 so llama.cpp C++ logs never pollute the harness JSON-lines stdout."""
    sys.stdout.flush()
    saved_fd1 = os.dup(1)
    try:
        os.dup2(2, 1)
        yield
    finally:
        os.dup2(saved_fd1, 1)
        os.close(saved_fd1)


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                return obj
        except ValueError:
            return None
    return None


class LocalLLMClient:
    """Deterministic local GGUF inference wrapper (llama-cpp-python) with offline heuristic fallback."""

    def __init__(self, model_path: Optional[str] = None, backend: Optional[str] = None):
        self.model_path = model_path or config.DEFAULT_MODEL_PATH
        self.backend = (backend or config.LLM_BACKEND).lower()
        self._llama = None
        self.available = False
        self._init_error: Optional[str] = None
        self._load_if_enabled()

    def _verify_model_hash(self) -> bool:
        if os.environ.get("INTERVIEWER_SKIP_SHA256") == "1":
            return True
        if not os.path.isfile(self.model_path):
            return False
        if os.environ.get("INTERVIEWER_VERIFY_SHA256_RUNTIME") != "1":
            return True
        h = hashlib.sha256()
        with open(self.model_path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest().lower() == config.MODEL_SHA256.lower()

    def _load_if_enabled(self) -> None:
        if self.backend == "heuristic":
            self.available = False
            return
        if not os.path.isfile(self.model_path):
            self._init_error = f"Model weights not found at {self.model_path}; using deterministic forensic engine."
            self.available = False
            return
        if not self._verify_model_hash():
            self._init_error = "Model SHA-256 mismatch; refusing unverified weights."
            self.available = False
            return
        try:
            from llama_cpp import Llama  # type: ignore
        except ImportError as exc:
            self._init_error = f"llama_cpp not installed ({exc}); using deterministic forensic engine."
            self.available = False
            return

        n_gpu_layers = -1
        if os.environ.get("INTERVIEWER_CPU_ONLY") == "1":
            n_gpu_layers = 0

        try:
            with _suppress_c_stdout():
                self._llama = Llama(
                    model_path=self.model_path,
                    n_ctx=config.LLM_N_CTX,
                    n_batch=config.LLM_N_BATCH,
                    n_gpu_layers=n_gpu_layers,
                    seed=config.LLM_SEED,
                    flash_attn=(n_gpu_layers != 0),
                    verbose=False,
                )
            self.available = True
        except Exception as exc:
            self._init_error = f"Failed to initialize local GGUF model: {exc}"
            self.available = False

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: Optional[Dict[str, Any]] = None,
        max_tokens: int = config.LLM_MAX_TOKENS_TURN,
    ) -> Optional[Dict[str, Any]]:
        if not self.available or self._llama is None:
            return None
        started = time.monotonic()
        response_format: Dict[str, Any] = {"type": "json_object"}
        if schema is not None:
            response_format["schema"] = schema
        try:
            with _suppress_c_stdout():
                out = self._llama.create_chat_completion(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=config.LLM_TEMPERATURE,
                    top_k=config.LLM_TOP_K,
                    top_p=config.LLM_TOP_P,
                    repeat_penalty=1.05,
                    seed=config.LLM_SEED,
                    max_tokens=max_tokens,
                    response_format=response_format,
                )
            if time.monotonic() - started > config.LLM_CALL_TIMEOUT_SECONDS:
                print(
                    f"[interviewer] warning: LLM call took {time.monotonic() - started:.2f}s",
                    file=sys.stderr,
                )
            content = out["choices"][0]["message"]["content"]
            return _extract_json_object(content)
        except Exception as exc:
            print(f"[interviewer] LLM JSON generation fallback ({exc})", file=sys.stderr)
            return None