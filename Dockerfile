# Pinned CUDA 12.4.1 runtime base image (tag + immutable digest) for T4 GPU inference.
FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04@sha256:517da2300c184c9999ec203c2665244bdebd3578d12fcc7065e83667932643d9

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    INTERVIEWER_MODEL_PATH=/app/models/qwen2.5-coder-7b-instruct-q4_k_m.gguf \
    INTERVIEWER_LLM_BACKEND=auto

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       python3.11 python3.11-venv python3-pip git curl ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/python3.11 /usr/bin/python3 \
    && git config --system --add safe.directory '*'

WORKDIR /app
COPY requirements.txt /app/requirements.txt

RUN python3 -m pip install --no-cache-dir --upgrade pip==24.3.1 \
    && python3 -m pip install --no-cache-dir \
       --extra-index-url [https://abetlen.github.io/llama-cpp-python/whl/cu124](https://abetlen.github.io/llama-cpp-python/whl/cu124) \
       llama-cpp-python==0.3.37 jsonschema==4.23.0 psutil==6.1.0

RUN mkdir -p /app/models \
    && curl -fSL --retry 3 \
       "[https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf)" \
       -o /app/models/qwen2.5-coder-7b-instruct-q4_k_m.gguf \
    && echo "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c  /app/models/qwen2.5-coder-7b-instruct-q4_k_m.gguf" | sha256sum -c -

COPY src /app/src
COPY copilot.py /app/copilot.py

ENTRYPOINT ["python3", "/app/copilot.py"]