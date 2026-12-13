#!/usr/bin/env bash
# Downloads Llama 3.2 3B Instruct (Q4_K_M GGUF, 2.0 GB), checks its SHA-256 and serves it with
# llama.cpp's llama-server on 127.0.0.1:8081 (OpenAI-compatible API). CPU only, no GPU needed.
set -euo pipefail

MODEL_DIR="${MODEL_DIR:-$HOME/models/llama-3.2-3b}"
FILE=Llama-3.2-3B-Instruct-Q4_K_M.gguf
URL="https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/5ab33fa94d1d04e903623ae72c95d1696f09f9e8/$FILE"
SHA256=6c1a2b41161032677be168d354123594c0e6e67d2b9227c84f296ad037c728ff
IMAGE="ghcr.io/ggml-org/llama.cpp@sha256:1eef6a3a759a0c400eb31cd67ce1a2b881be9fb5f0e1d35368909d2f14fd3316"
THREADS="${THREADS:-8}"

mkdir -p "$MODEL_DIR"
if [ ! -f "$MODEL_DIR/$FILE" ]; then
  curl -fL --retry 5 -o "$MODEL_DIR/$FILE.part" "$URL"
  mv "$MODEL_DIR/$FILE.part" "$MODEL_DIR/$FILE"
fi
echo "$SHA256  $MODEL_DIR/$FILE" | shasum -a 256 -c -

docker run -d --rm --name t2sql-llm -p 127.0.0.1:8081:8081 -v "$MODEL_DIR":/models:ro "$IMAGE" \
  -m "/models/$FILE" --host 0.0.0.0 --port 8081 --jinja -c 8192 -t "$THREADS" --alias llama-3.2-3b-instruct
echo "llama-server starting on http://127.0.0.1:8081 (stop with: docker stop t2sql-llm)"
