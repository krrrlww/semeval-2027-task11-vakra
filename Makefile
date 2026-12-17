.DEFAULT_GOAL := help
export PYTHONPATH := $(CURDIR):$(CURDIR)/vakra
export PYTHONDONTWRITEBYTECODE := 1
export CUDA_VISIBLE_DEVICES :=
export MCP_VERIFY_CHECKSUMS := 1
export RUN
API ?= 1
export API
PY := .venv/bin/python

.PHONY: help setup check run eval
help:
	@printf '%s\n' 'make setup' 'make check [API=0]' 'make run [RUN=runs/...]' 'make eval RUN=runs/...'
setup:
	bash scripts/setup.sh
check:
	$(PY) -m scripts.check
run:
	$(PY) -m scripts.run
eval:
	@test -n "$$RUN" || { echo "make eval RUN=runs/<experiment>"; exit 2; }
	$(PY) -m scripts.evaluate
