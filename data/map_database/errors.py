"""Failures that the map database reports to its commands."""


class MapDatabaseError(RuntimeError):
    """An operation on the map database cannot continue."""
