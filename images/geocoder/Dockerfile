# Base image: mediagis/nominatim 4.4, which includes release 4.4.1.
# Compose builds the btrfs target as moving-map/nominatim-image, which no registry holds.
# FWD publishes the deployed target as ghcr.io/tyemirov/moving-map-nominatim.
FROM mediagis/nominatim:4.4 AS btrfs
RUN apt-get update && apt-get install -y --no-install-recommends btrfs-progs && rm -r /var/lib/apt/lists/*
COPY start.sh /geocoder/start.sh
ENTRYPOINT ["/bin/bash", "/geocoder/start.sh"]

# Serves a completed import from two mounted volumes, and never starts a new import.
FROM mediagis/nominatim:4.4 AS deployed
# A deployed container has only 64 MB of shared memory, so parallel queries use files.
RUN echo "dynamic_shared_memory_type = mmap" > /etc/postgresql/14/main/conf.d/shared-memory.conf
COPY start-volumes.sh /geocoder/start-volumes.sh
HEALTHCHECK --start-period=30m --start-interval=2s --interval=30s --timeout=10s \
    CMD ["curl", "--fail", "--silent", "--output", "/dev/null", "http://127.0.0.1:8080/status"]
ENTRYPOINT ["/bin/bash", "/geocoder/start-volumes.sh"]
