FROM golang:1.24.2-alpine AS build
ARG VERSION=cc7f57f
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
USER 1001
EXPOSE 7800
ENTRYPOINT ["/app/pg_tileserv"]
