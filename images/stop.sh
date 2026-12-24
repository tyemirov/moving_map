#!/bin/bash
set -euo pipefail

# Compose finds the running services by project name, so stopping needs no
# environment file. The root directory keeps it from reading a local Compose file.
cd /
exec docker compose --project-name "${MOVING_MAP_PROJECT:-moving-map}" stop "$@"
