import os

MODEL_REPO = "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF"
MODEL_REVISION = "13fb94bfda8c"
MODEL_FILENAME = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
MODEL_SHA256 = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
DEFAULT_MODEL_PATH = os.environ.get(
    "INTERVIEWER_MODEL_PATH",
    os.path.join("/app/models", MODEL_FILENAME),
)

# "auto" loads GGUF when present, else deterministic heuristic mode.
# Set INTERVIEWER_LLM_BACKEND=heuristic for fast CPU-only tests.
LLM_BACKEND = os.environ.get("INTERVIEWER_LLM_BACKEND", "auto")

LLM_N_CTX = 8192
LLM_N_BATCH = 512
LLM_SEED = 42
LLM_TEMPERATURE = 0.0
LLM_TOP_K = 1
LLM_TOP_P = 1.0
LLM_MAX_TOKENS_TURN = 320
LLM_CALL_TIMEOUT_SECONDS = 14.0

MAX_QUESTIONS = 10