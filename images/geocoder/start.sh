#!/usr/bin/env bash
# Run Nominatim from a compressed Btrfs image that holds postgres/ and flatnode/.
set -euo pipefail

image=/volume/geocoder.btrfs
data=/var/lib/postgresql/14/main
flatnode=/nominatim/flatnode
child=
loop=

finish() {
    local status=$?
    trap - EXIT
    if [[ -n "$child" ]] && kill -0 "$child" 2>/dev/null; then
        kill -TERM "$child" || true
        # Bash runs the stock script's stop handler only once its current command
        # ends, and warming the caches takes minutes.
        pkill -TERM -f 'nominatim admin --warm' || true
        wait "$child" || true
    fi
    if mountpoint -q "$data"; then
        pg_ctlcluster --skip-systemctl-redirect --mode fast 14 main stop >/dev/null 2>&1 || true
        umount "$data" || true
    fi
    if mountpoint -q "$flatnode"; then umount "$flatnode" || true; fi
    if mountpoint -q /store; then umount /store || true; fi
    if [[ -n "$loop" ]]; then losetup -d "$loop" || true; fi
    exit "$status"
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

# Docker's private /dev needs device nodes for the loop driver.
for number in $(seq 0 127); do
    test -e "/dev/loop$number" || mknod -m 600 "/dev/loop$number" b 7 "$number"
done

mkdir -p /store "$data" "$flatnode"
# Direct I/O avoids caching the backing file as well as the mounted filesystem.
loop=$(losetup --find --show --direct-io=on "$image")
mount -t btrfs -o noatime,compress-force=zstd:3 "$loop" /store

# The stock image starts a new import when the marker is missing.
if [[ ! -f /store/postgres/import-finished || ! -s /store/flatnode/flatnode.file ]]; then
    printf 'The geocoder image does not hold a completed Nominatim import.\n' >&2
    exit 1
fi
mount --bind /store/postgres "$data"
mount --bind /store/flatnode "$flatnode"

# The stock scripts' xtrace would print the database password.
sed -i '1s/-ex/-e/' /app/start.sh /app/init.sh /app/config.sh
setpriv --bounding-set=-sys_admin,-mknod /app/start.sh &
child=$!
wait "$child"
