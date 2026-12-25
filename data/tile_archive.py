"""The MBTiles archives that TileServer GL reads."""

from collections.abc import Iterable, Mapping
from pathlib import Path

from sqlalchemy import Integer, LargeBinary, Text, URL, create_engine, exists, select
from sqlalchemy.orm import DeclarativeBase, Session, mapped_column


class ArchiveBase(DeclarativeBase):
    """The base of the MBTiles models."""


class Tile(ArchiveBase):
    """One compressed vector tile. MBTiles numbers the rows from the bottom."""

    __tablename__ = "tiles"

    zoom_level = mapped_column(Integer, primary_key=True)
    tile_column = mapped_column(Integer, primary_key=True)
    tile_row = mapped_column(Integer, primary_key=True)
    tile_data = mapped_column(LargeBinary)


class TileMetadata(ArchiveBase):
    """One named property of the archive."""

    __tablename__ = "metadata"

    name = mapped_column(Text, primary_key=True)
    value = mapped_column(Text)


def has_tiles(path: Path) -> bool:
    engine = create_engine(URL.create("sqlite+pysqlite", database=path.resolve().as_uri(), query={"mode": "ro", "uri": "true"}))
    try:
        with Session(engine) as session:
            return bool(session.scalar(select(exists(select(Tile.zoom_level)))))
    finally:
        engine.dispose()


def write_archive(path: Path, tiles: Iterable[Tile], metadata: Mapping[str, str]) -> None:
    engine = create_engine(URL.create("sqlite+pysqlite", database=str(path)))
    try:
        ArchiveBase.metadata.create_all(engine)
        with Session(engine) as session, session.begin():
            session.add_all(tiles)
            session.add_all(TileMetadata(name=name, value=value) for name, value in metadata.items())
    finally:
        engine.dispose()
