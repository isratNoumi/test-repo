"""Portal assistant calculations from short Python snippets."""
from __future__ import annotations

from typing import Any

from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("assistant_run", __name__, url_prefix="/assistant/run")


@router.route("/snippet", methods=["POST"])
@authenticated
def interpret_snippet():
    code = str(request.get_json()["code"])
    namespace: dict[str, Any] = {}
    builtins = {"len": len, "sum": sum, "min": min, "max": max, "range": range}
    exec(code, {"__builtins__": builtins}, namespace)
    return {"result": namespace.get("result")}


def _execute_expression(expression: str) -> dict[str, Any]:
    """Run a checked expression and return its ``result`` variable."""
    namespace: dict[str, Any] = {}

    exec(expression, namespace)
    return {"result": namespace.get("result")}


def _check_expression(expression: str) -> dict[str, Any]:
    if "import" in expression:
        raise ValueError("Expression contains an unsupported keyword")
    return _execute_expression(expression)


@router.post("/expression")
@authenticated
def calculate_expression():
    return _check_expression(str(request.get_json()["expression"]))
