"""Connections to the core banking source: the local SQL Server stand-in or Azure SQL with an Entra token."""

import os
import struct
from pathlib import Path

import pyodbc

DRIVER = "{ODBC Driver 18 for SQL Server}"
SQL_COPT_SS_ACCESS_TOKEN = 1256  # msodbcsql pre-connect attribute for an Entra access token
DATABASE = "aml_source"


def connect(database: str | None = None, autocommit: bool = False) -> pyodbc.Connection:
    """Local when MSSQL_HOST is set (make mssql-up), otherwise Azure SQL as the `az login` identity (PLAN-002 D7)."""
    if host := os.environ.get("MSSQL_HOST"):
        password = Path(os.environ["MSSQL_SA_PASSWORD_FILE"]).read_text().strip()
        return pyodbc.connect(
            f"DRIVER={DRIVER};SERVER={host};DATABASE={database or 'master'};UID=sa;PWD={password};"
            "Encrypt=yes;TrustServerCertificate=yes",
            autocommit=autocommit,
        )
    from azure.identity import AzureCliCredential

    token = AzureCliCredential().get_token("https://database.windows.net/.default").token.encode("utf-16-le")
    return pyodbc.connect(
        f"DRIVER={DRIVER};SERVER={os.environ['AZURE_SQL_SERVER']};"
        f"DATABASE={database or os.environ['AZURE_SQL_DATABASE']};Encrypt=yes",
        attrs_before={SQL_COPT_SS_ACCESS_TOKEN: struct.pack(f"<I{len(token)}s", len(token), token)},
        autocommit=autocommit,
    )


def run_script(conn: pyodbc.Connection, path: Path) -> None:
    """Run a T-SQL file whose batches are separated by lines holding only GO, as sqlcmd does."""
    batch: list[str] = []
    for line in [*path.read_text().splitlines(), "GO"]:
        if line.strip().upper() == "GO":
            if "".join(batch).strip():
                conn.execute("\n".join(batch))
            batch = []
        else:
            batch.append(line)
