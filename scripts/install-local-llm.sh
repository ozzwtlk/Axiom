#!/usr/bin/env bash
# Install the pinned Linux x86-64 Vulkan runtime and Qwen4 model used by start-local-llm.sh.
set -euo pipefail
[[ $(uname -s)-$(uname -m) == Linux-x86_64 ]] || { echo 'This installer requires Linux x86-64.' >&2; exit 1; }
root="$HOME/.local/share/llm/models/Qwen4-35B-A3B"
opt="$HOME/.local/opt/llama.cpp-b13024"
base=https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/85a51187d937d87d799be9a10fa30732ee31432c
mkdir -p "$root/UD-Q4_K_XL" "$opt"
exec 9>"$root/.install.lock"
flock -n 9 || { echo 'The local model installer is already running.' >&2; exit 1; }

# Xet/CDN connections can reset during long transfers. Recalculate the resume offset on each attempt.
download() {
  local url=$1 part=$2 size=$3 before after failures=0
  while :; do
    before=$(stat -c %s "$part" 2>/dev/null || echo 0)
    [[ "$before" == "$size" ]] && return 0
    if curl -fLSs --speed-limit 1024 --speed-time 90 -C - -o "$part" "$url"; then return 0; fi
    after=$(stat -c %s "$part" 2>/dev/null || echo 0)
    if (( after > before )); then failures=0; else failures=$((failures + 1)); fi
    (( failures < 8 )) || return 1
    sleep 5
  done
}

if [[ ! -x "$opt/llama-b13024/llama-server" ]]; then
  curl -fLSs --retry 5 -C - -o "$opt/vulkan.tar.gz.part" \
    https://github.com/ggml-org/llama.cpp/releases/download/b13024/llama-b13024-bin-ubuntu-vulkan-x64.tar.gz
  tar xzf "$opt/vulkan.tar.gz.part" -C "$opt"
  rm "$opt/vulkan.tar.gz.part"
fi

fetch() {
  local rel=$1 sha=$2 target="$root/$1"
  if [[ -f "$target" ]] && printf '%s  %s\n' "$sha" "$target" | sha256sum --status -c -; then return; fi
  echo "Downloading $rel"
  download "$base/$rel?download=true" "$target.part" "$3" || return
  if ! printf '%s  %s\n' "$sha" "$target.part" | sha256sum --status -c -; then
    echo "Checksum mismatch for $target.part; move it aside before retrying." >&2
    return 1
  fi
  mv "$target.part" "$target"
  echo "Verified $rel"
}

fetch UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf c70ce391c1a6bb464837e52c5c5648292cb48b7ab38fb01b2238ed0676b97cb8 24719106144 & first=$!
fetch UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf 419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4 11520258240 & second=$!
fetch mmproj-F16.gguf 3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6 899283200 & vision=$!
status=0
for pid in "$first" "$second" "$vision"; do wait "$pid" || status=1; done
(( status == 0 )) || exit "$status"
echo "Qwen4-35B-A3B is installed in $root."
