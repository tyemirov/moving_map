# Base image: maptiler/tileserver-gl v5.7.0. The font stage uses node 22.
# Compose builds this image as moving-map/tileserver.
# FWD publishes it as ghcr.io/tyemirov/moving-map-tileserver.
FROM node:22-bookworm AS font-conversion

# Install fontnik for TTF to PBF conversion
RUN npm install -g fontnik

# Create the /fonts directory
RUN mkdir -p /fonts

# Copy the font download script
COPY download-fonts.sh /usr/local/bin/download-fonts.sh
RUN chmod +x /usr/local/bin/download-fonts.sh

# Copy the font conversion script
COPY convert-fonts.sh /usr/local/bin/convert-fonts.sh
RUN chmod +x /usr/local/bin/convert-fonts.sh

# Download and convert fonts
RUN /usr/local/bin/download-fonts.sh && /usr/local/bin/convert-fonts.sh

# Stage 2: TileServer GL
FROM maptiler/tileserver-gl:v5.7.0

# Copy converted fonts from the first stage
COPY --from=font-conversion /fonts /fonts
