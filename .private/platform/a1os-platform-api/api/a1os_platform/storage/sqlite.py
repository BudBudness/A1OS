"""SQLite connection construction for the A1OS platform API."""
from pathlib import Path
import sqlite3


def connect(database_path: str | Path, timeout: float = 30.0) -> sqlite3.Connection:
    """Open a platform SQLite connection with required connection invariants."""
    connection = sqlite3.connect(
        str(database_path), timeout=timeout, isolation_level=None
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection
