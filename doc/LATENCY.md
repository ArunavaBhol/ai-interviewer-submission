# Latency & Resource Report (Measured on Kaggle NVIDIA Tesla T4 16GB)

- Hardware: 1x NVIDIA Tesla T4 (`CUDA_VISIBLE_DEVICES=0`, 15,360 MiB VRAM), 30 GB RAM
- Model: `Qwen2.5-Coder-7B-Instruct` (`Q4_K_M` GGUF via `llama-cpp-python==0.3.37`)
- Backend: `auto` (GPU inference active)
- Peak System RAM: **5,007.27 MB** (limit: 30,720 MB)
- Peak GPU VRAM: **5,083.00 MB** (limit: 16,384 MB)

| Method | Calls | Mean (s) | P95 (s) | Max (s) | Limit (s) | Status |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `start` | 6 | 1.8381 | 2.4386 | 2.4386 | 600 | PASS |
| `suggest` | 18 | 0.0002 | 0.0002 | 0.0002 | 20 | PASS |
| `asked` | 18 | 0.0001 | 0.0001 | 0.0001 | 20 | PASS |
| `record` | 18 | 5.8737 | 7.2647 | 7.8087 | 20 | PASS |
| `notes` | 18 | 0.0001 | 0.0001 | 0.0002 | 20 | PASS |
| `report` | 6 | 0.0009 | 0.0012 | 0.0012 | 20 | PASS |
| `rank` | 1 | 0.0003 | 0.0003 | 0.0003 | 600 | PASS |