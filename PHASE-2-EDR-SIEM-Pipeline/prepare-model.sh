#!/usr/bin/env bash
# Install the pinned CPU runtime and fetch only the upstream AOC-IDS source file.
set -euo pipefail

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
lab=${AOC_LAB_DIR:-"$HOME/aoc-phase2"}
upstream=${AOC_UPSTREAM_DIR:-"$lab/vendor/AOC-IDS"}
revision=41bfd75153df4c65d37be619385c25c422afb3c1
runtime=${AOC_RUNTIME_PYTHON:-python3.14}
umask 077

(cd "$project/model" && sha256sum -c inference.sha256)
mkdir -p "$upstream"
if [[ ! -e "$upstream/utils.py" ]]; then
  staging=$(mktemp -d "$upstream/source.XXXXXX")
  trap 'if [[ -f "$staging/utils.py" ]]; then unlink "$staging/utils.py"; fi; rmdir "$staging"' EXIT
  curl -fsSL "https://raw.githubusercontent.com/xinchen930/AOC-IDS/$revision/utils.py" \
    -o "$staging/utils.py"
  (cd "$staging" && sha256sum -c "$project/upstream-utils.sha256")
  mv -- "$staging/utils.py" "$upstream/utils.py"
  rmdir "$staging"
  trap - EXIT
fi
if ! git -C "$upstream" apply --no-index --reverse --check "$project/aoc_ids_evaluation.patch" 2>/dev/null; then
  (cd "$upstream" && sha256sum -c "$project/upstream-utils.sha256")
  git -C "$upstream" apply --no-index "$project/aoc_ids_evaluation.patch"
fi

"$runtime" -m venv "$lab/venv"
"$lab/venv/bin/python" -m pip install 'torch==2.14.1+cpu' --index-url https://download.pytorch.org/whl/cpu
"$lab/venv/bin/python" -m pip install -r "$project/requirements.txt"
"$lab/venv/bin/python" -m pip check
printf 'CPU runtime ready at %s\n' "$lab/venv/bin/python"
