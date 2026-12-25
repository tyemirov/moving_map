# Base image: mediagis/nominatim 4.4.
# Compose builds this image as moving-map/nominatim-image. No registry holds it.
FROM mediagis/nominatim:4.4
RUN apt-get update && apt-get install -y --no-install-recommends btrfs-progs && rm -r /var/lib/apt/lists/*
COPY start.sh /geocoder/start.sh
ENTRYPOINT ["/bin/bash", "/geocoder/start.sh"]
