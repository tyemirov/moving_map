# Use the official TimescaleDB image as the base
FROM timescale/timescaledb:latest-pg16

# Install PostGIS and PostgreSQL contrib modules
RUN apk update && \
    apk add --no-cache postgis postgresql16-contrib

# Ensure the image has the latest updates and clean up to reduce size
RUN apk upgrade && \
    rm -rf /var/cache/apk/*
