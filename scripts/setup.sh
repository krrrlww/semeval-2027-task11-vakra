#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -s) == Linux ]] || { echo "Use a Linux Docker host"; exit 1; }
for cmd in docker make git; do command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }; done
docker info --format '{{.ServerVersion}}'
docker compose version
df -h .
git submodule update --init --recursive
if ! command -v uv >/dev/null; then
    python3 -m venv .state/uv
    .state/uv/bin/python -m pip install uv
    export PATH="$PWD/.state/uv/bin:$PATH"
fi
test -x .venv/bin/python || uv venv --python 3.12 .venv
export VIRTUAL_ENV="$PWD/.venv" PATH="$PWD/.venv/bin:$PATH"
uv pip install --torch-backend cpu -r pyproject.toml -e './vakra[init]' -r vakra/requirements_benchmark.txt
uv pip check
sha=$(git -C vakra rev-parse HEAD)
work="$PWD/.state/ibm-$sha"
mkdir -p "$work"
git -C vakra archive "$sha" | tar -xf - -C "$work"
# Use the upstream Dockerfile in an exported copy. Keep REST server dependencies,
# omit optional training/example clients, constrain MCP to the 1.x server API.
sed -i '/^# LangChain Agent Examples/,/^# RAG /d' "$work/environment/m3/rest/requirements.txt"
printf '\nmcp>=1,<2\nsentence-transformers>=5.1,<6\ntransformers>=4.51,<5\n' >> "$work/environment/m3/rest/requirements.txt"
sed -i '/^RUN pip install --no-cache-dir /i RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch' "$work/docker/Dockerfile.unified"
tag=$(sha256sum scripts/setup.sh | cut -c1-10)
image="task11-vakra:${sha:0:12}-$tag"
if ! docker image inspect "$image" >/dev/null 2>&1; then
    make -C "$work" build DOCKER=docker IMAGE_NAME="$image"
fi
python -m scripts.check --prepare "$work"
cd "$work"
if ! cmp -s deployment.json ../deployed.json; then
    recreate=--force-recreate
fi
printf 'services:\n' > images.yaml
for service in $(docker compose -f docker-compose.yml config --services); do
    printf '  %s:\n    image: %s\n' "$service" "$image" >> images.yaml
done
docker compose -p task11 -f docker-compose.yml -f images.yaml up -d --pull never --wait ${recreate:-}
cp deployment.json ../deployed.json
cd - >/dev/null
python -m scripts.check --services
