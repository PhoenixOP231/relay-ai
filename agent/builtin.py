"""Relay's no-network utilities. Also a standalone MCP server over stdio."""

import ast
import json
import math
import operator
import re
from collections import Counter
from datetime import UTC, datetime

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

server = MCPServer("Relay utilities", log_level=None)
_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def _number(node: ast.expr) -> float:
    # No eval, names, attributes, arbitrary-size integer operations or complex results.
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        value = float(node.value)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _number(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
    elif isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        value = _OPERATORS[type(node.op)](_number(node.left), _number(node.right))
    else:
        raise ValueError("Use numeric arithmetic only.")
    if not isinstance(value, float) or not math.isfinite(value):
        raise ValueError("Expected a finite real number.")
    return value


@server.tool(structured_output=False)
def calculate(expression: str) -> str:
    """Evaluate real arithmetic using +, -, *, /, %, ** and parentheses."""
    if not re.fullmatch(r"[0-9eE+\-*/%(). ]{1,256}", expression):
        raise ToolError("Expected a short numeric expression.")
    try:
        return format(_number(ast.parse(expression.strip(), mode="eval").body), ".15g")
    except (ArithmeticError, ValueError, SyntaxError):
        raise ToolError("Invalid arithmetic or result out of range.") from None


@server.tool(structured_output=False)
def current_time() -> str:
    """Get the current date and time in UTC as an ISO timestamp."""
    return datetime.now(UTC).isoformat(timespec="seconds")


@server.tool(structured_output=False)
def analyze_text(text: str) -> str:
    """Count Unicode words, characters, lines and the ten most frequent terms."""
    if len(text) > 100_000:
        raise ToolError("Text exceeds 100,000 characters.")
    words = re.findall(r"\w+", text.casefold())
    return json.dumps(
        {
            "words": len(words),
            "characters": len(text),
            "lines": len(text.splitlines()),
            "top_terms": dict(Counter(word for word in words if len(word) <= 64).most_common(10)),
        }
    )


@server.resource("relay://utilities/guide", name="Utility guide", mime_type="text/plain")
def guide() -> str:
    """Reference for interpreting Relay utility results."""
    return (
        "Time uses UTC. Arithmetic uses double precision with 15 significant figures of output. "
        "Text counts use Unicode word characters and splitlines. Top terms ignore case and words "
        "longer than 64 characters."
    )


@server.prompt()
def review_document(focus: str) -> str:
    """Prepare a document review checklist for a given topic."""
    return (
        f"Review the supplied document with a focus on {focus}. Separate claims supported by the "
        "document from assumptions, cite sections and list unanswered questions."
    )


if __name__ == "__main__":
    server.run(transport="stdio")
