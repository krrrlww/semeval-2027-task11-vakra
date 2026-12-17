#!/usr/bin/env bash
# Use a clean archive for the upstream Docker context; never include team data.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
sha=$(python3 -c 'import json; print(json.load(open("configs/st2.json"))["upstream"])')
work="$root/.state/official/$sha"
export VIRTUAL_ENV="$root/.venv"
export PATH="$VIRTUAL_ENV/bin:$PATH"
export PYTHONPATH="$work"
export DOCKER=docker
export PYTHON="$VIRTUAL_ENV/bin/python"
export MCP_VERIFY_CHECKSUMS=1
export COMPOSE_PROJECT_NAME=task11-official

if [[ $1 == install ]]; then
    test "$(git -C vakra rev-parse HEAD)" = "$sha"
    mkdir -p "$work"
    git -C vakra archive "$sha" | tar -xf - -C "$work"
    python3 -m venv "$VIRTUAL_ENV"
    cd "$work"
    "$PYTHON" -m pip install -e '.[init]'
    "$PYTHON" -m pip install --index-url https://download.pytorch.org/whl/cpu torch
    "$PYTHON" -m pip install -r requirements_benchmark.txt 'mcp>=1,<2'
    "$PYTHON" -m pip check
    exit
fi
cd "$work"
case "$1" in
    download)
        # Keep personal HF credentials out of the public training workflow.
        unset HF_TOKEN HUGGING_FACE_HUB_TOKEN HF_TOKEN_PATH
        export HF_HOME="$root/.state/hf-public" HF_HUB_DISABLE_IMPLICIT_TOKEN=1
        make download
        ;;
    build|test) make "$1" ;;
    up) make start ;;
    validate)
        export CAPABILITY_1_DIR="$work/data/train/capability_1_bi_apis"
        export CAPABILITY_2_DIR="$work/data/train/capability_2_dashboard_apis"
        export CAPABILITY_3_DIR="$work/data/train/capability_3_multihop_reasoning"
        export CAPABILITY_4_DIR="$work/data/train/capability_4_multiturn"
        make validate
        ;;
    stop) docker compose stop ;;
    *) exit 2 ;;
esac
