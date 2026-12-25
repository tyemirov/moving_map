# syntax=docker/dockerfile:1
# Base images: alpine 3.21 for the local target and python 3.12 for the deployed one.
# The build stage uses golang 1.24.2.
# Source: the commit of September 17, 2025, after release 1.0.11 of pg_tileserv.
# Compose builds the tiles target as moving-map/pg-tileserv, which no registry holds.
# FWD publishes the deployed target as ghcr.io/tyemirov/moving-map-pg-tileserv.
FROM golang:1.24.2-alpine AS build
ENV GOTOOLCHAIN=local
WORKDIR /src
ADD https://github.com/CrunchyData/pg_tileserv.git#cc7f57f11c8249cb23e27a261f961a564b980613 ./
RUN go mod download
RUN CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -X main.programVersion=1.0.11-2025-09-17" -o /pg_tileserv .

FROM alpine:3.21 AS tiles
RUN apk --no-cache add ca-certificates
WORKDIR /app
COPY --from=build /pg_tileserv /app/pg_tileserv
COPY --from=build /src/assets /app/assets
EXPOSE 7800
ENTRYPOINT ["/app/pg_tileserv"]

# Applies the pending migrations of the map database before it serves the layers.
FROM python:3.12-slim AS deployed
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --requirement requirements.txt
COPY --from=build /pg_tileserv /app/pg_tileserv
COPY --from=build /src/assets /app/assets
COPY images/pg_tileserv.toml /config/config.toml
COPY data/serve_layers.py data/check_layers.py /app/
COPY data/map_database /app/map_database
EXPOSE 7800
# The check waits while the migrations run, which can take many minutes for all weather rows.
# It fails after a migration failed, so that the deployment stops.
HEALTHCHECK --interval=10s --timeout=2h --retries=3 CMD ["python", "/app/check_layers.py"]
ENTRYPOINT ["python", "-u", "/app/serve_layers.py"]
