#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

docker build --tag tyemirov/timescaledb:pg16-postgis -f Dockerfile.postgis.16 .