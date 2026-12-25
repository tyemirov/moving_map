# Base image: alpine 3.21. The build stage uses golang 1.24.2.
# Source: the pg_tileserv submodule. VERSION names its release and source date.
# Compose builds this image as moving-map/pg-tileserv. No registry holds it.
FROM golang:1.24.2-alpine AS build
ARG VERSION
ENV GOTOOLCHAIN=local
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -X main.programVersion=${VERSION}" -o /pg_tileserv .

FROM alpine:3.21
RUN apk --no-cache add ca-certificates
WORKDIR /app
COPY --from=build /pg_tileserv /app/pg_tileserv
COPY --from=build /src/assets /app/assets
EXPOSE 7800
ENTRYPOINT ["/app/pg_tileserv"]
