#!/usr/bin/env bash
# Downloads a 4-bit GGUF model, checks its SHA-256 and serves it with llama.cpp's llama-server on
# 127.0.0.1:8081 (OpenAI-compatible API; port 8080 inside the container, where the image's own
# health check looks). CPU only, no GPU needed.
#
#   ./scripts/serve_model.sh                                  # Llama 3.2 3B Instruct (2.0 GB), the default
#   MODEL_NAME=qwen2.5-coder-7b ./scripts/serve_model.sh      # Qwen2.5-Coder 7B Instruct (4.7 GB)
#   MODEL_NAME=qwen2.5-coder-1.5b ./scripts/serve_model.sh    # Qwen2.5-Coder 1.5B Instruct (1.1 GB)
#   THREADS=4 CPUS=4 ./scripts/serve_model.sh                 # limit CPU use
#
# Files are pinned to a Hugging Face commit and checked against their SHA-256.
set -euo pipefail

MODEL_NAME="${MODEL_NAME:-llama-3.2-3b}"
case "$MODEL_NAME" in
  llama-3.2-3b)
    FILE=Llama-3.2-3B-Instruct-Q4_K_M.gguf
    URL="https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/5ab33fa94d1d04e903623ae72c95d1696f09f9e8/$FILE"
    SHA256=6c1a2b41161032677be168d354123594c0e6e67d2b9227c84f296ad037c728ff
    ALIAS=llama-3.2-3b-instruct ;;
  qwen2.5-coder-7b)
    FILE=qwen2.5-coder-7b-instruct-q4_k_m.gguf
    URL="https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/$FILE"
    SHA256=509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c
    ALIAS=qwen2.5-coder-7b-instruct ;;
  qwen2.5-coder-1.5b)
    FILE=qwen2.5-coder-1.5b-instruct-q4_k_m.gguf
    URL="https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/f86cb2c1fa58255f8052cc32aeede1b7482d4361/$FILE"
    SHA256=cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046
    ALIAS=qwen2.5-coder-1.5b-instruct ;;
  *) echo "unknown MODEL_NAME=$MODEL_NAME" >&2; exit 2 ;;
esac

MODEL_DIR="${MODEL_DIR:-$HOME/models/$MODEL_NAME}"
IMAGE="ghcr.io/ggml-org/llama.cpp@sha256:1eef6a3a759a0c400eb31cd67ce1a2b881be9fb5f0e1d35368909d2f14fd3316"
THREADS="${THREADS:-8}"
CPUS="${CPUS:-}"
CTX="${CTX:-8192}"
CONTAINER="${CONTAINER:-t2sql-llm}"

mkdir -p "$MODEL_DIR"
if [ ! -f "$MODEL_DIR/$FILE" ]; then
  curl -fL --retry 5 -o "$MODEL_DIR/$FILE.part" "$URL"
  mv "$MODEL_DIR/$FILE.part" "$MODEL_DIR/$FILE"
fi
echo "$SHA256  $MODEL_DIR/$FILE" | shasum -a 256 -c -

docker run -d --rm --name "$CONTAINER" ${CPUS:+--cpus "$CPUS"} -p 127.0.0.1:8081:8080 -v "$MODEL_DIR":/models:ro "$IMAGE" \
  -m "/models/$FILE" --host 0.0.0.0 --port 8080 --jinja -c "$CTX" -t "$THREADS" --alias "$ALIAS"
echo "llama-server ($MODEL_NAME) starting on http://127.0.0.1:8081 (stop with: docker stop $CONTAINER)"
