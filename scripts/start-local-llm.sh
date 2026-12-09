#!/usr/bin/env bash
# Launch Qwen4-35B-A3B via llama.cpp (Vulkan) as an OpenAI-compatible vision server.
set -euo pipefail
LLAMA_DIR="${AXIOM_LLAMA_DIR:-$HOME/.local/opt/llama.cpp-b13024/llama-b13024}"
MODEL_DIR="$HOME/.local/share/llm/models/Qwen4-35B-A3B"
DEFAULT_MODEL="$MODEL_DIR/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf"
MODEL="${AXIOM_MODEL:-$DEFAULT_MODEL}"
PORT="${AXIOM_LLM_PORT:-8081}"
CTX="${AXIOM_LLM_CTX:-32768}"
PAR="${AXIOM_LLM_PARALLEL:-2}"
ALIAS="${AXIOM_LOCAL_MODEL:-qwen4-35b-a3b-q4kxl}"
MMPROJ="${AXIOM_MMPROJ:-}"
EXTRA=()
installed() {
  [[ -x "$LLAMA_DIR/llama-server" && -f "$MODEL" ]] || return 1
  if [[ "$MODEL" == "$DEFAULT_MODEL" ]]; then
    [[ -f "${MODEL/-00001-of-/-00002-of-}" && -f "$MMPROJ" ]] || return 1
  fi
  [[ -z "$MMPROJ" || -f "$MMPROJ" ]]
}
if [[ "$MODEL" == "$DEFAULT_MODEL" ]]; then
  MMPROJ="${MMPROJ:-$MODEL_DIR/mmproj-F16.gguf}"
  # Keep the large per-layer token table on the CPU/SSD; leave VRAM for active weights and context.
  EXTRA+=(--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU)
fi
if [[ "${1:-}" == "--check" ]]; then
  installed
  exit
fi
installed || { echo 'Local model files incomplete. Run scripts/install-local-llm.sh (or check AXIOM_MODEL and AXIOM_LLAMA_DIR).' >&2; exit 1; }
[[ -z "$MMPROJ" ]] || EXTRA+=(--mmproj "$MMPROJ")
exec "$LLAMA_DIR/llama-server" -m "$MODEL" --host 127.0.0.1 --port "$PORT" \
  -c "$CTX" -np "$PAR" --fit on -fa on --jinja --alias "$ALIAS" "${EXTRA[@]}" "$@"
