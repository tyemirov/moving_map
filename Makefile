PYTHON ?= python3
ENVIRONMENT := .venv
ENVIRONMENT_PYTHON := $(ENVIRONMENT)/bin/python
REQUIREMENTS := requirements.txt tests/unit/requirements.txt
# A dry run executes each recipe that names the MAKE variable. This name keeps
# "make --dry-run up" from starting the services.
INSTALL = $(MAKE) --no-print-directory install

.PHONY: install test test-python test-frontend test-integration ci up down

# Python libraries for the data commands and the tests.
install: $(ENVIRONMENT)/.installed

# Full unit suite. It needs no secrets, containers, or live services.
test: test-python test-frontend

test-python: $(ENVIRONMENT)/.installed
	PYTHONDONTWRITEBYTECODE=1 $(ENVIRONMENT_PYTHON) -m pytest -c tests/unit/pytest.ini tests/unit/python $(PYTEST_ARGS)

test-frontend:
	node --test tests/unit/frontend/*.test.mjs

$(ENVIRONMENT)/.installed: $(REQUIREMENTS)
	$(PYTHON) -m venv $(ENVIRONMENT)
	$(ENVIRONMENT_PYTHON) -m pip install --quiet --requirement tests/unit/requirements.txt
	touch $@

# Integration tests that TESTS selects, such as TESTS="imports refresh".
# Without TESTS, this is the complete suite. Run that only inside an authorized delivery.
test-integration: $(ENVIRONMENT)/.installed
	bash tests/smoke/run.sh $(TESTS)

# Full CI always runs the complete suite, whatever TESTS contains.
ci: override TESTS :=
ci: test test-integration

# The map tables are prepared before pg_tileserv reads them. After a failure, the
# other services still start, and the command reports the failure at the end.
up:
	git submodule update --init images/CrunchyData/pg_tileserv
	status=0; \
	bash images/start.sh --build --wait timescale && \
		$(INSTALL) && \
		$(ENVIRONMENT_PYTHON) data/refresh.py prepare || status=$$?; \
	bash images/start.sh --build --wait || status=$$?; \
	exit $$status

down:
	bash images/stop.sh
