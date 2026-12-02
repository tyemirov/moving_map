#!/bin/bash

## Source the shared functions and variables
# Adjust the path to common.sh based on your directory structure
source "$(dirname "$0")/common.sh"

# override .env file location
ENV_FILE="../../.postgis-timescale.env"
check_file_exists "$ENV_FILE"

# Check if at least one argument is provided
if [ "$#" -lt 1 ]; then
    echo "Usage: dpsql 'SQL_COMMAND'"
    exit 1
fi

# Combine all arguments into a single SQL command
sql_command="$*"

# For simplicity, directly call execute_sql
time_cmd execute_sql "$sql_command"
