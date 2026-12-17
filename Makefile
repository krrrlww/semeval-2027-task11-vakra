PYTHON ?= python3
.DEFAULT_GOAL := help

.PHONY: help init doctor data build smoke live test verify official-install official-download official-build official-up official-test official-validate official-stop
help:
	@printf '%s\n' 'init         Initialize the pinned IBM submodule' \
	  'doctor       Check Docker, Compose and the upstream checkout' \
	  'test         Run offline unit tests without Docker' \
	  'data         Fetch and verify public ST2 input and database' \
	  'build        Build the isolated ST2 images' \
	  'plan         Preview the task x model x harness matrix' \
	  'batch        Run the matrix, mock by default; pass ARGS="--live" to bill' \
	  'smoke        Run one task with a mock model (no provider call)' \
	  'live         Run one task with a real provider (billable)' \
	  'verify       Check and build, then run the offline smoke test' \
	  'official-*   Full IBM environment; see docs/official.md before use'
init:
	git submodule update --init --recursive
doctor data build smoke live:
	$(PYTHON) scripts/experiment.py $@
test:
	$(PYTHON) -m unittest discover -s tests -v
verify:
	$(MAKE) doctor
	$(MAKE) test
	$(MAKE) build
	$(MAKE) smoke

official-install official-download official-build official-up official-test official-validate official-stop:
	@bash scripts/official.sh $(@:official-%=%)

.PHONY: batch plan
batch:
	$(PYTHON) -m scripts.batch $(ARGS)
plan:
	$(PYTHON) -m scripts.batch --plan $(ARGS)
