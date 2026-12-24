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

# Integration tests that TESTS selects, such as TESTS="imports refresh".
# Without TESTS, this is the complete suite. Run that only inside an authorized delivery.
test-integration:
	bash tests/smoke/run.sh $(TESTS)

# Full CI always runs the complete suite, whatever TESTS contains.
ci: override TESTS :=
ci: test test-integration

up:
	git submodule update --init images/CrunchyData/pg_tileserv
	bash images/start.sh --build --wait

down:
	bash images/stop.sh
