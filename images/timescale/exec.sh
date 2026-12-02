#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

docker exec --env-file ../../.env -it postgis-timescaledb-16 sh

# timescaledb-tune