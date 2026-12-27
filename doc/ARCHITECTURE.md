# System Architecture

## High-Level Design

```text
                       +--------------------------------------------+
                       |      Harness (Docker stdio / Class API)    |
                       +---------------------+----------------------+
                                             |
                       +---------------------v----------------------+
                       |   copilot.py (Strict fd1 JSON-Lines I/O)   |
                       +---------------------+----------------------+
                                             |
         +-----------------------------------+-----------------------------------+
         |                                   |                                   |
+--------v---------+               +---------v----------+             +----------v---------+
| forensics.py     |               | security.py        |             | heuristics.py      |
| - git history    |               | - PII redaction    |             | - 8 auditable rules|
| - AST/regex syms |               | - injection filter |             | - conservative     |
| - build/run logs |               | - data delimiters  |             |   calibration      |
+--------+---------+               +---------+----------+             +----------+---------+
         |                                   |                                   |
         +--------------------+--------------+------------------+----------------+
                              |                                 |
                     +--------v--------+               +--------v--------+
                     | planner.py      |               | llm.py          |
                     | - JD matching   |               | Qwen2.5-Coder   |
                     | - claim checks  |               | 7B Q4_K_M GGUF  |
                     | - 10-Q plan     |               | greedy temp=0   |
                     +--------+--------+               +--------+--------+
                              |                                 |
                              +----------------+----------------+
                                               |
                                     +---------v---------+
                                     | engine.py         |
                                     | + verifier.py     |
                                     | (100% real cites) |
                                     +---------+---------+
                                               |
                                     +---------v---------+
                                     | ranker.py         |
                                     | (stateless rank)  |
                                     +-------------------+
```

## Pinned Dependencies & Model

- **Base Image:** `nvidia/cuda:12.4.1-runtime-ubuntu22.04@sha256:517da2300c184c9999ec203c2665244bdebd3578d12fcc7065e83667932643d9`
- **Local Model:** `Qwen/Qwen2.5-Coder-7B-Instruct-GGUF` (`qwen2.5-coder-7b-instruct-q4_k_m.gguf`, HF commit `13fb94bfda8c8cf22497dc57b78f391a9acb426a`, SHA-256 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`)
- **Python Packages:** `llama-cpp-python==0.3.37` (`cu124`), `nvidia-cuda-runtime-cu12==12.9.79`, `nvidia-cublas-cu12==12.9.2.10`, `jsonschema==4.23.0`, `psutil==6.1.0`, `pytest==8.3.4`
- **Decoding:** `temperature=0.0`, `top_k=1`, `top_p=1.0`, `seed=42`, `n_ctx=8192`, `n_gpu_layers=-1`
- **Runtime Guarantees:** Zero network calls during interview or ranking, read-only `/data`, OS fd 1 reserved exclusively for JSON-lines output, programmatic citation validation matching `harness/reference.py`.