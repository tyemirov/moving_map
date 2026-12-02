"""Package one synthetic county tile for TileServer GL."""

import gzip
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


data = Path(sys.argv[1])
tile = bytes.fromhex(sys.stdin.read().strip())
if not tile:
    raise SystemExit("The county fixture returned an empty tile")

vector_layers = [{"id": "us_counties", "fields": {"namelsad": "String"}}]
with closing(sqlite3.connect(data / "county.mbtiles")) as connection, connection:
    connection.execute("CREATE TABLE metadata (name TEXT PRIMARY KEY, value TEXT)")
    connection.execute("""
        CREATE TABLE tiles (
            zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB,
            PRIMARY KEY (zoom_level, tile_column, tile_row)
        )
    """)
    connection.executemany("INSERT INTO metadata VALUES (?, ?)", {
        "name": "Fixture counties",
        "format": "pbf",
        "bounds": "-98.60,39.43,-98.40,39.57",
        "center": "-98.50,39.50,4",
        "minzoom": "4",
        "maxzoom": "4",
        "json": json.dumps({"vector_layers": vector_layers}),
    }.items())
    # MBTiles numbers rows from the bottom.
    connection.execute("INSERT INTO tiles VALUES (4, 3, 9, ?)", (gzip.compress(tile, mtime=0),))

(data / "config.json").write_text(json.dumps({
    "options": {"serveAllFonts": True, "paths": {"root": "/data", "fonts": "/fonts"}},
    "data": {"us-counties": {"mbtiles": "county.mbtiles"}},
}))
for filename in ("config.json", "county.mbtiles"):
    (data / filename).chmod(0o644)
