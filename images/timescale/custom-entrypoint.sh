#!/bin/bash
set -e

# Path to the original entrypoint script
ORIGINAL_ENTRYPOINT="/usr/local/bin/docker-entrypoint.sh"

# Function to run timescaledb-tune
run_tune() {
    echo "Running timescaledb-tune..."
    timescaledb-tune --quiet --yes
    echo "timescaledb-tune completed."
}

# Check if PGDATA is initialized
if [ -z "$(ls -A "$PGDATA")" ]; then
    echo "First time startup detected. Running timescaledb-tune..."

    # Run timescaledb-tune before initializing the database
    run_tune

    # Initialize the database by calling the original entrypoint with 'postgres' command
    # This ensures that the standard initialization process occurs
    "$ORIGINAL_ENTRYPOINT" postgres &

    # Capture the PID of the original entrypoint process
    ORIGINAL_ENTRYPOINT_PID=$!

    # Wait for PostgreSQL to initialize
    until pg_isready -h localhost -p 5432; do
        echo "Waiting for PostgreSQL to start..."
        sleep 1
    done

    echo "PostgreSQL is ready. Stopping the temporary PostgreSQL process to apply new configurations."

    # Gracefully stop the PostgreSQL process to apply the new configurations
    kill -TERM "$ORIGINAL_ENTRYPOINT_PID"
    wait "$ORIGINAL_ENTRYPOINT_PID" || true

    echo "Temporary PostgreSQL process stopped."
fi

# Execute the original entrypoint script with all passed arguments
exec "$ORIGINAL_ENTRYPOINT" "$@"
