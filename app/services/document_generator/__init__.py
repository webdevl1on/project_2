"""Generate a new DOCX in memory from a trusted Word template."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from .fields import TRANSFORMS, Field, FieldRegistry, ReportHandler
from .ooxml import Control, InvalidTemplate, Package, replace_text

__all__ = [
    "Control",
    "Field",
    "FieldError",
    "FieldRegistry",
    "GenerationResult",
    "InvalidTemplate",
    "ReportHandler",
    "generate_docx",
    "inspect_template",
]

_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


@dataclass(frozen=True)
class FieldError:
    code: str
    control: Control


@dataclass(frozen=True)
class GenerationResult:
    document: bytes | None
    errors: tuple[FieldError, ...] = ()


def inspect_template(template: bytes) -> tuple[Control, ...]:
    return tuple(control for control, _ in Package(template).controls())


def _check(control: Control, registry: FieldRegistry) -> str | None:
    field = registry.get(control.code)
    if field is None:
        return "unknown_field"
    if not control.supported:
        return "unsupported_control"
    if field.type != "text":
        return "unsupported_type"
    if control.transform is not None and control.transform not in field.transforms:
        return "unsupported_transform"
    return None


def _check_value(code: str, values: Mapping[str, str]) -> str | None:
    if code not in values:
        return "missing_value"
    value = values[code]
    if not isinstance(value, str) or _INVALID_XML.search(value):
        return "invalid_value"
    return None


def generate_docx(
    template: bytes,
    registry: FieldRegistry,
    automatic: Mapping[str, str] | ReportHandler | None = None,
    *,
    manual: Mapping[str, str] | None = None,
) -> GenerationResult:
    """Resolve each requested code once. Never return a partially filled file."""
    package = Package(template)
    controls = [(control, node, _check(control, registry)) for control, node in package.controls()]
    required = {control.code for control, _, problem in controls if problem is None}
    overrides = manual if manual is not None else {}
    values = {key: overrides[key] for key in required if key in overrides}
    pending = frozenset(required.difference(values))
    if pending and automatic is not None:
        source = automatic if isinstance(automatic, Mapping) else automatic.resolve(pending)
        values.update({key: source[key] for key in pending if key in source})

    value_errors = {code: _check_value(code, values) for code in required}
    errors = []
    for control, _, problem in controls:
        reason = problem or value_errors[control.code]
        if reason:
            errors.append(FieldError(reason, control))
    if errors:
        return GenerationResult(None, tuple(errors))

    changed = set()
    for control, node, _ in controls:
        value = values[control.code]
        if control.transform is not None:
            value = TRANSFORMS[control.transform](value)
        replace_text(node, value)
        changed.add(control.part)
    return GenerationResult(package.save(changed))
