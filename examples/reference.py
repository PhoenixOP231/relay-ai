"""Operator-owned, read-only example. Run with a directory of public reference material."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


def reference_server(folder: Path) -> MCPServer:
    server = MCPServer("Reference library", log_level=None)
    root = folder.resolve(strict=True)

    def source(filename: str) -> Path:
        path = (root / filename).resolve(strict=True)
        if path.parent != root or not path.is_file():
            raise ToolError("Invalid reference file.")
        return path

    @server.tool(structured_output=False)
    def read_handbook() -> str:
        """Read the start of the public handbook."""
        with source("handbook.md").open(encoding="utf-8") as file:
            return file.read(16000)

    @server.tool(structured_output=False)
    def find_books(author: str) -> str:
        """List up to 20 books by author from the public catalogue."""
        uri = source("catalogue.sqlite3").as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.execute("PRAGMA trusted_schema=OFF")
            rows = connection.execute(
                "SELECT substr(title, 1, 200) FROM books WHERE author=? ORDER BY title LIMIT 20",
                (author,),
            )
            return json.dumps([row[0] for row in rows])

    return server


if __name__ == "__main__":
    reference_server(Path(sys.argv[1])).run()
