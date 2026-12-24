#!/bin/bash
set -euo pipefail

images_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
env_file=${MOVING_MAP_ENV_FILE:-$images_dir/../.env}
files=(-f "$images_dir/docker-compose.yml")

geocoder_image=${MOVING_MAP_NOMINATIM_IMAGE:-}
if [[ -z "$geocoder_image" && -f "$env_file" ]]; then
    geocoder_image=$(sed -n 's/^MOVING_MAP_NOMINATIM_IMAGE=//p' "$env_file" | tail -n 1)
fi
if [[ -n "$geocoder_image" ]]; then
    files+=(-f "$images_dir/docker-compose.geocoder-image.yml")
fi

exec docker compose --project-name "${MOVING_MAP_PROJECT:-moving-map}" \
    --env-file "$env_file" "${files[@]}" "$@"
