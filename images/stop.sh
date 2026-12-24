#!/bin/bash
set -euo pipefail

# Compose finds the running services by project name, so stopping needs no
# environment file. The root directory and the cleared variable keep it from
# reading another Compose file.
cd /
unset COMPOSE_FILE
exec docker compose --project-name "${MOVING_MAP_PROJECT:-moving-map}" stop "$@"
