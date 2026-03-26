import duckdb
from src.config import DB_PATH


def get_connection() -> duckdb.DuckDBPyConnection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(DB_PATH))
    conn.execute("SET preserve_insertion_order = false")
    return conn


def table_exists(conn: duckdb.DuckDBPyConnection, name: str) -> bool:
    result = conn.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
    ).fetchone()
    return result[0] > 0


def parquet_has_column(conn: duckdb.DuckDBPyConnection, path: str, col: str) -> bool:
    result = conn.execute(
        f"SELECT name FROM parquet_schema('{path}') WHERE name = ?", [col]
    ).fetchone()
    return result is not None
