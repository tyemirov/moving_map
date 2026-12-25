#!/usr/bin/env bash
# Run Nominatim from volumes that hold a completed import.
set -euo pipefail

# The stock image starts a new import when the marker is missing.
if [[ ! -f /var/lib/postgresql/14/main/import-finished || ! -s /nominatim/flatnode/flatnode.file ]]; then
    printf 'The geocoder volumes do not hold a completed Nominatim import.\n' >&2
    exit 1
fi

# The stock scripts' xtrace would print the database password.
sed -i '1s/-ex/-e/' /app/start.sh /app/init.sh /app/config.sh
exec /app/start.sh
