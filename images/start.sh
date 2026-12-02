#!/bin/bash
set -euo pipefail

images_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
docker compose --project-name "${MOVING_MAP_PROJECT:-moving-map}" \
    --env-file "${MOVING_MAP_ENV_FILE:-$images_dir/../.env}" \
    -f "$images_dir/docker-compose.yml" up -d "$@"
