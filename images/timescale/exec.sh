#!/bin/bash
set -euo pipefail

images_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
exec bash "$images_dir/compose.sh" exec timescale sh "$@"
