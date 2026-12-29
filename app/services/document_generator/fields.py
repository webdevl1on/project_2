"""Field definitions and the data boundary for report-specific code."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Protocol

TRANSFORMS = {"upper": str.upper, "lower": str.lower, "trim": str.strip}


@dataclass(frozen=True)
class Field:
    code: str
    description: str
    type: str = "text"
    transforms: tuple[str, ...] = ()
    formats: Mapping[str, dict] = dataclass_field(default_factory=dict, hash=False)


class FieldRegistry:
    def __init__(self, fields: Iterable[Field]):
        self._fields: dict[str, Field] = {}
        for field in fields:
            if not field.code.strip() or "|" in field.code or field.code in self._fields:
                raise ValueError(f"Invalid or duplicate field code: {field.code!r}")
            if set(field.transforms).difference(TRANSFORMS):
                raise ValueError(f"Unknown transformation for {field.code!r}")
            self._fields[field.code] = field

    def __iter__(self):
        return iter(self._fields.values())

    def get(self, code: str) -> Field | None:
        return self._fields.get(code)


class ReportHandler(Protocol):
    def resolve(self, codes: frozenset[str]) -> Mapping[str, str]:
        """Provide automatic values for requested field codes."""
        ...
