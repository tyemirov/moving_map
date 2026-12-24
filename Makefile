PYTHON ?= python3
UNIT_ENVIRONMENT := .venv
UNIT_PYTHON := $(UNIT_ENVIRONMENT)/bin/python
UNIT_REQUIREMENTS := tests/unit/requirements.txt

.PHONY: test test-python test-frontend test-integration ci up down

# Full unit suite. It needs no secrets, containers, or live services.
test: test-python test-frontend

test-python: $(UNIT_ENVIRONMENT)/.installed
	PYTHONDONTWRITEBYTECODE=1 $(UNIT_PYTHON) -m pytest -c tests/unit/pytest.ini tests/unit/python $(PYTEST_ARGS)

test-frontend:
	node --test tests/unit/frontend/*.test.mjs

$(UNIT_ENVIRONMENT)/.installed: $(UNIT_REQUIREMENTS)
	$(PYTHON) -m venv $(UNIT_ENVIRONMENT)
	$(UNIT_PYTHON) -m pip install --quiet --requirement $(UNIT_REQUIREMENTS)
	touch $@

# Complete integration suite. Run it only inside an authorized delivery.
test-integration:
	git submodule update --init images/CrunchyData/pg_tileserv
	npm ci --prefix frontend
	cd frontend && npx --no-install playwright install --only-shell chromium
	bash tests/smoke/run.sh

ci: test test-integration

up:
	git submodule update --init images/CrunchyData/pg_tileserv
	bash images/start.sh --build --wait

down:
	bash images/stop.sh
