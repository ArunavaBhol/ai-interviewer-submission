"""Benchmark script for start(), per-turn calls, rank(), peak RAM, and peak GPU VRAM.

Outputs real measured telemetry to doc/latency_report.json and doc/LATENCY.md.
Run from starter-kit/ root:
    python scripts/benchmark.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))

from harness import limits, rank, run  # noqa: E402
from interviewer.engine import InterviewerCopilot  # noqa: E402


def _read_gpu_vram_mb() -> float:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        vals = [float(x.strip()) for x in out.splitlines() if x.strip()]
        return max(vals) if vals else 0.0
    except Exception:
        return 0.0


class ResourceMonitor:
    def __init__(self, interval: float = 0.25):
        self.interval = interval
        self.peak_ram_mb = 0.0
        self.peak_vram_mb = 0.0
        self._stop = threading.Event()
        self._proc = psutil.Process(os.getpid())
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            ram = self._proc.memory_info().rss / (1024 * 1024)
            vram = _read_gpu_vram_mb()
            if ram > self.peak_ram_mb:
                self.peak_ram_mb = ram
            if vram > self.peak_vram_mb:
                self.peak_vram_mb = vram
            time.sleep(self.interval)

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 4)


def main():
    os.makedirs(os.path.join(ROOT, "doc"), exist_ok=True)
    cand_root = os.path.join(ROOT, "candidates")
    candidates = sorted(
        os.path.join(cand_root, d)
        for d in os.listdir(cand_root)
        if os.path.isdir(os.path.join(cand_root, d))
    )
    ranking_jd = os.path.join(ROOT, "ranking", "job_description.md")
    demo_script = os.path.join(ROOT, "examples", "scripts", "demo_script.json")

    tmp_base = tempfile.mkdtemp(prefix="bench-runs-")
    monitor = ResourceMonitor()
    monitor.start()

    per_candidate = []
    method_times = {m: [] for m in ("start", "suggest", "asked", "record", "notes", "report", "rank")}
    run_dirs = []

    try:
        for cdir in candidates:
            cid = os.path.basename(cdir)
            out_dir = os.path.join(tmp_base, cid)
            res = run(
                InterviewerCopilot(),
                candidate=cdir,
                script=demo_script,
                out_dir=out_dir,
                mode="copilot",
                job_description=ranking_jd,
            )
            run_dirs.append(out_dir)
            with open(os.path.join(out_dir, "latency.json"), encoding="utf-8") as f:
                lat = json.load(f)
            with open(os.path.join(out_dir, "transcript.json"), encoding="utf-8") as f:
                tr = json.load(f)
            for call in tr["calls"]:
                m = call["method"]
                if m in method_times:
                    method_times[m].append(call["seconds"])
            per_candidate.append({
                "candidate": cid,
                "exit_code": res.exit_code,
                "valid": res.valid,
                "start_seconds": lat["start_seconds"],
                "violations": len(res.limit_violations),
            })

        rank_out = os.path.join(tmp_base, "ranking")
        r_res = rank(InterviewerCopilot(), run_dirs, out_dir=rank_out)
        with open(os.path.join(rank_out, "transcript.json"), encoding="utf-8") as f:
            r_tr = json.load(f)
        for call in r_tr["calls"]:
            if call["method"] == "rank":
                method_times["rank"].append(call["seconds"])
    finally:
        monitor.stop()
        shutil.rmtree(tmp_base, ignore_errors=True)

    summary = {}
    for m, vals in method_times.items():
        lim = limits.START_LIMIT_SECONDS if m in ("start", "rank") else limits.CALL_LIMIT_SECONDS
        summary[m] = {
            "count": len(vals),
            "mean_s": round(sum(vals) / len(vals), 4) if vals else 0.0,
            "p95_s": percentile(vals, 95),
            "max_s": round(max(vals), 4) if vals else 0.0,
            "limit_s": lim,
            "pass": (max(vals) <= lim) if vals else True,
        }

    report = {
        "backend": os.environ.get("INTERVIEWER_LLM_BACKEND", "auto"),
        "peak_ram_mb": round(monitor.peak_ram_mb, 2),
        "peak_vram_mb": round(monitor.peak_vram_mb, 2),
        "ram_limit_mb": 30720,
        "vram_limit_mb": 16384,
        "within_hardware_limits": monitor.peak_ram_mb <= 30720 and monitor.peak_vram_mb <= 16384,
        "methods": summary,
        "per_candidate": per_candidate,
        "ranking_exit_code": r_res.exit_code,
    }

    json_path = os.path.join(ROOT, "doc", "latency_report.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    md_lines = [
        "# Latency & Resource Report",
        "",
        f"- Backend: `{report['backend']}`",
        f"- Peak System RAM: **{report['peak_ram_mb']} MB** (limit: 30,720 MB)",
        f"- Peak GPU VRAM: **{report['peak_vram_mb']} MB** (limit: 16,384 MB)",
        "",
        "| Method | Calls | Mean (s) | P95 (s) | Max (s) | Limit (s) | Status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for m, s in summary.items():
        md_lines.append(
            f"| `{m}` | {s['count']} | {s['mean_s']} | {s['p95_s']} | {s['max_s']} | {s['limit_s']} | {'PASS' if s['pass'] else 'FAIL'} |"
        )
    with open(os.path.join(ROOT, "doc", "LATENCY.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    print(json.dumps(report, indent=2))
    assert report["within_hardware_limits"]
    assert all(s["pass"] for s in summary.values())
    assert all(c["exit_code"] == 0 for c in per_candidate)
    assert r_res.exit_code == 0


if __name__ == "__main__":
    main()