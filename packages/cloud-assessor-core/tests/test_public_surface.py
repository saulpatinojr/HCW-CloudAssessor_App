"""The part of the engine that the lab edition relies on may not change unnoticed.

The lab edition, HCW-CloudAssessor_AddOn, installs this engine from a public release and imports the
names in USED below. A release cannot be taken back, so a renamed function, a removed field or a
changed parameter must show up here, before the release, and not in the lab edition's own tests
afterwards. This test writes down that surface (names, parameters, fields, some fixed values and
the criterion ids) and compares it with the committed copy, snapshots/public-surface.json.

When it fails and the change is intended, write the copy again, review its diff, and commit it with
the change:

    uv run python packages/cloud-assessor-core/tests/test_public_surface.py

When the lab edition starts to import another name from the engine, add that name to USED here.
"""

from __future__ import annotations

import dataclasses
import enum
import importlib
import inspect
import json
import operator
import re
import typing
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel

ENGINE = "cloud_assessor_core"
SNAPSHOT = Path(__file__).parent / "snapshots" / "public-surface.json"
UPDATE = "uv run python packages/cloud-assessor-core/tests/test_public_surface.py"

# Module -> the names the lab edition imports from it, and the classes those return.
USED: dict[str, tuple[str, ...]] = {
    "cloud_assessor_core": ("__version__",),
    "cloud_assessor_core.assess": ("assess",),
    "cloud_assessor_core.catalog": (
        "CatalogError",
        "catalog_dir",
        "load_catalog",
        "load_scoring",
    ),
    "cloud_assessor_core.catalog.loader": (
        "CatalogError",
        "Scoring",
        "catalog_dir",
        "load_catalog",
        "load_scoring",
    ),
    "cloud_assessor_core.catalog.schema": ("schema_matches",),
    "cloud_assessor_core.ingestion": (
        "IngestionError",
        "ParsedRows",
        "normalize",
        "parse_arg_csv",
        "parse_arg_json",
    ),
    "cloud_assessor_core.ingestion.arg_json": (
        "TooManyRows",
        "parse_arg_document",
    ),
    "cloud_assessor_core.model": (
        "Assessment",
        "Catalog",
        "LEARN_URL_HOSTS",
        "Summary",
    ),
    "cloud_assessor_core.redaction": (
        "ALLOWED_WORDS",
        "VisitorDataError",
        "assert_no_visitor_data",
        "scrub",
    ),
    "cloud_assessor_core.report": (
        "BUNDLE_FILES",
        "make_bundle",
        "zip_bytes",
    ),
}
# Constants whose value is part of the promise, not only their type.
VALUES = ("BUNDLE_FILES", "LEARN_URL_HOSTS")


def ids() -> dict[str, list[str]]:
    """The ids that a stored result or an uploaded file may carry. An id is only ever added."""
    from cloud_assessor_core.catalog import load_catalog

    return {"criterion ids": sorted(criterion.id for criterion in load_catalog().criteria)}


def show(annotation: Any) -> str:
    """A type as text, without the engine's module paths, so that moving a class inside the engine changes nothing."""
    text = annotation if isinstance(annotation, str) else inspect.formatannotation(annotation)
    return re.sub(rf"\b(?:{ENGINE}|typing|datetime|collections\.abc)\.(?:\w+\.)*(?=\w)", "", text)


def signature(function: Any) -> str:
    found = inspect.signature(function)
    empty = inspect.Signature.empty
    shown = [
        p if p.annotation is empty else p.replace(annotation=show(p.annotation)) for p in found.parameters.values()
    ]
    returns = found.return_annotation
    text = inspect.Signature(shown).format(quote_annotation_strings=False)
    return text if returns is empty else f"{text} -> {show(returns)}"


def fields(cls: type) -> dict[str, str]:
    """Each field with its type, and whether a caller must give it."""
    if issubclass(cls, BaseModel):
        return {
            name: show(f.annotation)
            + (f" (as {f.alias})" if f.alias else "")
            + ("" if f.is_required() else ", optional")
            for name, f in cls.model_fields.items()
        }
    missing = dataclasses.MISSING
    return {
        f.name: show(f.type) + ("" if f.default is missing and f.default_factory is missing else ", optional")
        for f in dataclasses.fields(cls)
        if not f.name.startswith("_")
    }


def describe(name: str, value: Any) -> Any:
    if not inspect.isclass(value):
        if callable(value):
            return signature(value)
        if name not in VALUES:
            return f"a {type(value).__name__}"
        return sorted(value) if isinstance(value, (set, frozenset)) else value
    if issubclass(value, enum.Enum):
        return [member.value for member in value]
    if issubclass(value, Exception):
        own = signature(value) if "__init__" in vars(value) else ""
        return f"exception {value.__name__}({', '.join(b.__name__ for b in value.__bases__)}){own}"
    if issubclass(value, BaseModel):
        return fields(value)
    described: dict[str, str] = fields(value) if dataclasses.is_dataclass(value) else {}
    for method, function in inspect.getmembers(value, inspect.isfunction):
        if not method.startswith("_") and function.__module__.startswith(ENGINE):
            described[f"{method}()"] = signature(function)
    return described


# Where a field's type is followed: the engine's own classes.
FOLLOWED = (ENGINE,)


def nested(annotation: Any) -> Iterator[type]:
    """The engine's own classes inside a field's type, for example Summary in `list[Summary] | None`."""
    if inspect.isclass(annotation) and annotation.__module__.startswith(FOLLOWED):
        yield annotation
    for part in typing.get_args(annotation):
        yield from nested(part)


def surface() -> dict[str, Any]:
    found: dict[str, Any] = {}
    described: set[type] = set()
    waiting = []
    for module, names in USED.items():
        for name in names:
            try:
                value = operator.attrgetter(name)(importlib.import_module(module))
            except AttributeError, ModuleNotFoundError:
                continue  # gone: the comparison reports it as removed
            waiting.append((f"{module}.{name}", name, value))
    while waiting:
        key, name, value = waiting.pop(0)
        found[key] = describe(name, value)
        if not inspect.isclass(value) or value in described:
            continue
        described.add(value)
        if issubclass(value, BaseModel):
            for field in value.model_fields.values():
                waiting += [
                    (f"{c.__module__}.{c.__name__}", c.__name__, c)
                    for c in nested(field.annotation)
                    if c not in described
                ]
    return json.loads(json.dumps({**found, **ids()}, sort_keys=True))


def differences(old: dict[str, Any], new: dict[str, Any], at: str = "") -> list[str]:
    lines = []
    for key in sorted(old.keys() | new.keys()):
        where = f"{at}{key}"
        if key not in new:
            lines.append(f"  removed: {where}")
        elif key not in old:
            lines.append(f"  added:   {where}")
        elif isinstance(old[key], dict) and isinstance(new[key], dict):
            lines += differences(old[key], new[key], f"{where} -> ")
        elif isinstance(old[key], list) and isinstance(new[key], list):
            lines += [f"  removed: {where} -> {item}" for item in old[key] if item not in new[key]]
            lines += [f"  added:   {where} -> {item}" for item in new[key] if item not in old[key]]
        elif old[key] != new[key]:
            lines.append(f"  changed: {where}\n    was {old[key]}\n    now {new[key]}")
    return lines


def test_the_surface_the_lab_edition_relies_on_is_the_committed_one():
    changed = differences(json.loads(SNAPSHOT.read_text(encoding="utf-8")), surface())
    assert not changed, (
        "The engine's public surface changed, and the lab edition (HCW-CloudAssessor_AddOn) relies on it:\n"
        + "\n".join(changed)
        + "\n\nSomething removed or changed can break the lab edition as soon as the next release is public."
        "\nIf that is not intended, change the engine back. If it is, run this from the top of the"
        f"\nrepository, review the diff of {SNAPSHOT.name}, and commit it with your change:"
        f"\n\n    {UPDATE}\n"
    )


def test_a_removed_name_a_changed_parameter_and_a_new_field_are_each_named():
    old = {"m.f": "(a: int)", "m.g": "()", "m.M": {"x": "str"}, "rule ids": ["A-1", "A-2"]}
    new = {"m.f": "(a: str)", "m.M": {"x": "str", "y": "int"}, "rule ids": ["A-1"]}
    assert differences(old, new) == [
        "  added:   m.M -> y",
        "  changed: m.f\n    was (a: int)\n    now (a: str)",
        "  removed: m.g",
        "  removed: rule ids -> A-2",
    ]
    assert differences(old, old) == []


if __name__ == "__main__":
    SNAPSHOT.parent.mkdir(exist_ok=True)
    SNAPSHOT.write_text(json.dumps(surface(), indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {SNAPSHOT}; review its diff before you commit it")
