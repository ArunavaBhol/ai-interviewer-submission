"""Submission entrypoint for Docker (--docker-image), --cmd, and --class copilot.py:InterviewerCopilot.

Strict stdio isolation: stdout is reserved exclusively for one-line JSON-lines replies.
All diagnostics and library output go to stderr.
"""

import json
import os
import sys
import traceback

_ROOT = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from interviewer.engine import InterviewerCopilot  # noqa: E402

METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


def main() -> None:
    protocol_out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    copilot = InterviewerCopilot()
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            request = json.loads(raw.decode("utf-8"))
            method = request["method"]
            if method not in METHODS:
                raise ValueError(f"unknown method {method!r}")
            params = request.get("params") or {}
            result = getattr(copilot, method)(**params)
            reply = {"result": {} if result is None else result}
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            reply = {"error": {"message": f"{type(exc).__name__}: {exc}"}}
        line = json.dumps(reply, ensure_ascii=True, allow_nan=False).encode("ascii") + b"\n"
        protocol_out.write(line)
        protocol_out.flush()

    protocol_out.close()


if __name__ == "__main__":
    main()