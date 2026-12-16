"""docs/ is written for the frontend teams, so it must match the API exactly.

When one of these fails, update the docs file it names, then run:
    uv run python -m scripts.refresh_doc_examples
    uv run python -m scripts.export_openapi
"""

import ast
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from app.main import app
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.brands.models import ShippingMethod
from app.modules.brands.router import router as brands_router
from app.modules.categories.router import router as categories_router
from app.modules.products.models import ALLOWED_SIZES, Gender, MainCategory, Size
from app.modules.products.router import router as products_router
from app.modules.users.models import Role
from scripts.export_openapi import OPENAPI_PATH, render_openapi

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PREFIX = "/api/v1"

Operation = tuple[str, str]  # ("GET", "/api/v1/brands")

ROUTES: dict[Operation, APIRoute] = {
    (method, PREFIX + route.path): route
    for router in (auth_router, brands_router, categories_router, products_router, admin_router)
    for route in router.routes
    if isinstance(route, APIRoute)
    for method in route.methods
}
OPERATIONS = {
    (method.upper(), path): operation
    for path, operations in app.openapi()["paths"].items()
    for method, operation in operations.items()
}
HEALTH = ("GET", f"{PREFIX}/health")  # described in base-url-and-setup.txt


def read(name: str) -> str:
    return (DOCS / name).read_text("utf-8")


def endpoint_docs() -> dict[Operation, Path]:
    found: dict[Operation, Path] = {}
    for path in sorted(DOCS.rglob("*.txt")):
        match = re.search(r"^METHOD \+ URL\n  (\w+) (\S+)$", path.read_text("utf-8"), re.M)
        if match:
            operation = (match[1], match[2])
            assert operation not in found, f"{operation} is documented twice"
            found[operation] = path
    return found


ENDPOINT_DOCS = endpoint_docs()
each_endpoint = pytest.mark.parametrize(
    "operation", sorted(ENDPOINT_DOCS), ids=lambda operation: " ".join(operation)
)


def example(text: str, label: str) -> Any:
    match = re.search(rf"^Example {re.escape(label)}:\n((?:[^\n]+\n)+)", text, re.M)
    return json.loads(match[1]) if match else None


def test_openapi_json_is_current() -> None:
    assert OPENAPI_PATH.read_text("utf-8") == render_openapi()


def test_every_endpoint_has_one_docs_file() -> None:
    assert set(ENDPOINT_DOCS) == set(OPERATIONS) - {HEALTH}


def test_clients_txt_lists_every_endpoint() -> None:
    listed = re.findall(r"^    ([A-Z]+) +(/api\S+)$", read("00-start/clients.txt"), re.M)
    assert set(listed) == set(OPERATIONS)


@each_endpoint
def test_examples_match_the_schemas(operation: Operation) -> None:
    text = ENDPOINT_DOCS[operation].read_text("utf-8")
    route = ROUTES[operation]

    status = route.status_code or 200
    assert re.search(rf"^RESPONSE\n  {status} ", text, re.M)
    if route.response_model is not None:
        response = example(text, f"response ({status})")
        adapter = TypeAdapter(route.response_model)
        # Equal after a round trip: no field missing, added, renamed or of another type.
        assert adapter.dump_python(adapter.validate_python(response), mode="json") == response

    if route.body_field is not None:
        request = example(text, "request body")
        model = route.dependant.body_params[0].field_info.annotation
        model.model_validate(request)
        assert request.keys() <= model.model_fields.keys()


@each_endpoint
def test_request_fields_are_documented(operation: Operation) -> None:
    text = ENDPOINT_DOCS[operation].read_text("utf-8")
    documented = dict(re.findall(r"^    (\w+) +(required|optional)  ", text, re.M))

    expected = {
        parameter["name"]: parameter["required"]
        for parameter in OPERATIONS[operation].get("parameters", [])
    }
    if ROUTES[operation].body_field is not None:
        model = ROUTES[operation].dependant.body_params[0].field_info.annotation
        expected |= {name: field.is_required() for name, field in model.model_fields.items()}
    assert documented == {
        name: "required" if required else "optional" for name, required in expected.items()
    }


def api_messages() -> set[str]:
    """Every error text in the code. An f-string gives its fixed parts."""
    messages: set[str] = set()
    for path in (ROOT / "app").rglob("*.py"):
        if path.name == "config.py":  # startup errors, never sent to clients
            continue
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in {
                "HTTPException",
                "ValueError",
                "unauthorized",
                "unprocessable",
            }:
                sources: list[Any] = list(node.args)
            elif isinstance(node, ast.Dict) and any(
                str(getattr(key, "value", "")).startswith(("uq_", "fk_", "ix_"))
                for key in node.keys
            ):
                sources = list(node.values)
            else:
                continue
            for source in sources:
                for part in ast.walk(source):
                    if isinstance(part, ast.Constant) and isinstance(part.value, str):
                        if len(part.value.strip()) > 5 and " " in part.value.strip(" "):
                            messages.add(part.value.strip())
    return messages


def test_every_error_message_is_in_errors_txt() -> None:
    messages = api_messages()
    assert {"Brand is suspended", "Category name already exists"} <= messages
    errors = read("00-start/errors.txt")
    assert [message for message in sorted(messages) if message not in errors] == []


@each_endpoint
def test_endpoint_errors_are_in_errors_txt(operation: Operation) -> None:
    text = ENDPOINT_DOCS[operation].read_text("utf-8")
    messages = read("00-start/errors.txt").split("WHAT TO DO")[1]
    sections = re.split(r"^(40\d|422)\b.*$", messages, flags=re.M)
    for status, message in re.findall(r'^  (\d{3})  "(.*)"$', text, re.M):
        assert any(
            code == status and f'"{message}"' in section
            for code, section in zip(sections[1::2], sections[2::2], strict=True)
        ), f"{status} {message}"


def test_enums_txt_has_every_value() -> None:
    text = read("00-start/enums.txt")
    for enum in (Role, Gender, MainCategory, ShippingMethod):
        for member in enum:
            assert re.search(rf"^  {member.value}\b", text, re.M), member
    for main_category, allowed in ALLOWED_SIZES.items():
        sizes = ", ".join(size for size in Size if size in allowed)
        assert f"  {main_category}: {sizes}\n" in text
