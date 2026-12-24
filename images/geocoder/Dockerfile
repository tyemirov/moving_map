FROM mediagis/nominatim:4.4
RUN apt-get update && apt-get install -y --no-install-recommends btrfs-progs && rm -r /var/lib/apt/lists/*
COPY start.sh /geocoder/start.sh
ENTRYPOINT ["/bin/bash", "/geocoder/start.sh"]
