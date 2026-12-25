# The published page. FWD copies the pages target to the gh-pages branch.
# Base image: alpine 3.21 for the build stage. No registry holds this image.
FROM alpine:3.21 AS build
COPY public /site
# The page and its services have different origins in a deployment.
RUN set -eu; \
    sed -i 's#<meta name="service-origin" content="/"#<meta name="service-origin" content="https://movingmap-api.tyemirov.net"#' /site/index.html; \
    grep -q 'content="https://movingmap-api.tyemirov.net"' /site/index.html

FROM scratch AS pages
COPY --from=build /site/ /
