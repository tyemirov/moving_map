#!/bin/bash

# Source the shared functions and variables
source "$(dirname "$0")/common.sh"

# Define variables
declare -A TABLES_AND_NAMES=(
    ["us_counties"]="namelsad"
    ["us_states"]="name"
    ["us_zipcodes"]="zcta5ce20"
    ["us_ca_unified_school_districts"]="name"
    ["us_ca_secondary_school_districts"]="name"
    ["us_ca_elementary_school_districts"]="name"
)

# Loop over the array and process each table
for TABLE in "${!TABLES_AND_NAMES[@]}"; do
    NAME_FIELD=${TABLES_AND_NAMES[$TABLE]}
    PK_FIELD=$NAME_FIELD
    MAIN_VIEW=${TABLE}_centroid
    GEOM_FIELD=geom

    echo "Processing table: $TABLE"
    echo "Name field: $NAME_FIELD"
    echo "Primary key field: $PK_FIELD"
    echo "Geometry field: $GEOM_FIELD"
    echo "Materialized view: $MAIN_VIEW"

    # Build the SQL statements
    RECREATE_MATERIALIZED_VIEW_SQL=$(
        cat <<EOF
DROP MATERIALIZED VIEW IF EXISTS $MAIN_VIEW;
CREATE MATERIALIZED VIEW $MAIN_VIEW AS
SELECT
    gid,
    ST_Centroid($GEOM_FIELD)::geometry(Point,4326) AS geom,
    $NAME_FIELD AS name
FROM
    $TABLE;
EOF
    )

    CREATE_INDICES=$(
        cat <<EOF
-- Create an index on $PK_FIELD
CREATE INDEX idx_${MAIN_VIEW}_${PK_FIELD} ON $MAIN_VIEW (name);

-- Create a spatial index on geom
CREATE INDEX idx_${MAIN_VIEW}_geom ON $MAIN_VIEW USING GIST (geom);
EOF
    )

    # Execute all SQL commands
    echo "Creating materialized view '$MAIN_VIEW'..."
    time_cmd execute_sql "$RECREATE_MATERIALIZED_VIEW_SQL"
    echo -e "Materialized view '$MAIN_VIEW' is ready.\n"

    echo "Creating indices on the materialized view '$MAIN_VIEW'..."
    time_cmd execute_sql "$CREATE_INDICES"
    echo -e "Indices created successfully on '$MAIN_VIEW'.\n"

    echo "Analyzing the materialized view '$MAIN_VIEW'..."
    time_cmd execute_sql "VACUUM ANALYZE $MAIN_VIEW;"
    echo "Materialized view '$MAIN_VIEW' has been analyzed and vacuumed."

    echo -e "Finished processing '$TABLE'.\n"
done
