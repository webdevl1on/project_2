"""Server-owned choices for Word controls. No database or HTTP dependencies."""

import re
from dataclasses import dataclass
from datetime import date

from app.name_cases import CASES, NAME_PARTS

from . import _INVALID_XML
from .fields import TRANSFORMS, Field, FieldRegistry

ROLES = ("Автор", "Адресат", "Погоджувач", "Підписант")
QUESTIONS = (
    "хто? що?",
    "кого? чого?",
    "кому? чому?",
    "кого? що?",
    "ким? чим?",
    "на кому? на чому?",
    "звертання",
)
CASE_LABELS = {
    key: f"{label} — {question}"
    for (key, label), question in zip(CASES.items(), QUESTIONS, strict=True)
}
REGISTERS = {
    "keep": "Як у джерелі",
    "upper": "ВЕЛИКІ ЛІТЕРИ",
    "lower": "малі літери",
    "first": "Перша літера велика",
}
MONTHS = [
    "січня",
    "лютого",
    "березня",
    "квітня",
    "травня",
    "червня",
    "липня",
    "серпня",
    "вересня",
    "жовтня",
    "листопада",
    "грудня",
]


def variant(label, *, cases=False, register=True):
    return {
        "label": label,
        "cases": list(CASES) if cases else [],
        "registers": list(REGISTERS) if register else ["keep"],
    }


def field(code, label, **formats):
    return Field(code, label, formats=formats)


REGISTRY = FieldRegistry(
    [
        field(
            "full_name",
            "ПІБ",
            full=variant("Петренко Іван Миколайович", cases=True),
            caps=variant("ПЕТРЕНКО Іван Миколайович", cases=True, register=False),
            last=variant("Іван Миколайович Петренко", cases=True),
            sign=variant("Іван ПЕТРЕНКО", cases=True, register=False),
            initials=variant("Петренко І. М.", cases=True),
            first=variant("І. М. Петренко", cases=True),
        ),
        *(
            field(
                key,
                label,
                full=variant("Повний запис", cases=True),
                **({} if key == "surname" else {"initial": variant("Ініціал", register=False)}),
            )
            for key, label in NAME_PARTS.items()
        ),
        field("rank", "Військове звання", full=variant("Повна назва", cases=True)),
        field(
            "position",
            "Посада",
            full=variant("Повна назва", cases=True),
            short=variant("Скорочена назва"),
        ),
        field("unit", "Підрозділ", short=variant("Скорочена назва")),
        field(
            "date",
            "Дата",
            digits=variant("12.03.2026", register=False),
            words=variant("12 березня 2026 року", register=False),
        ),
        field("text", "Довільний текст", plain=variant("Ручне введення")),
    ]
)
CATALOG = {item.code: {"label": item.description, "formats": item.formats} for item in REGISTRY}
OPTIONS = {"fields": CATALOG, "roles": ROLES, "cases": CASE_LABELS, "registers": REGISTERS}

# Explicit forms, in CASES order. Never derive missing cases from a base word.
EXAMPLES = {
    "surname": (
        "Петренко",
        "Петренка",
        "Петренкові",
        "Петренка",
        "Петренком",
        "Петренкові",
        "Петренку",
    ),
    "name": ("Іван", "Івана", "Іванові", "Івана", "Іваном", "Іванові", "Іване"),
    "patronymic": (
        "Миколайович",
        "Миколайовича",
        "Миколайовичу",
        "Миколайовича",
        "Миколайовичем",
        "Миколайовичу",
        "Миколайовичу",
    ),
    "rank": (
        "капітан",
        "капітана",
        "капітанові",
        "капітана",
        "капітаном",
        "капітанові",
        "капітане",
    ),
    "position": tuple(
        f"{word} першої роти"
        for word in (
            "командир",
            "командира",
            "командирові",
            "командира",
            "командиром",
            "командирові",
            "командире",
        )
    ),
}
ADDRESSEE = {
    "surname": ("Коваль", "Коваля", "Ковалеві", "Коваля", "Ковалем", "Ковалеві", "Ковалю"),
    "name": ("Олег", "Олега", "Олегові", "Олега", "Олегом", "Олегові", "Олеже"),
    "patronymic": (
        "Іванович",
        "Івановича",
        "Івановичу",
        "Івановича",
        "Івановичем",
        "Івановичу",
        "Івановичу",
    ),
}
SAMPLES = {
    "unit": "1 рота",
    "short": "ком. роти",
    "date": "2026-03-12",
    "text": "Текст для перевірки",
}


class ChoiceError(ValueError):
    """Safe feedback for a single invalid choice or missing source."""


@dataclass(frozen=True)
class Choice:
    role: str
    field: str
    format: str
    case: str
    register: str

    def __post_init__(self):
        if not all(isinstance(value, str) for value in vars(self).values()):
            raise ChoiceError("Перевірте параметри поля.")
        if (
            not self.role[:1].isalnum()
            or not re.fullmatch(r"[\w][\w ’'ʼ.()-]{0,21}", self.role)
            or self.role.strip() != self.role
        ):
            raise ChoiceError(
                "Назва учасника має містити від 1 до 22 символів і починатися з літери або цифри."
            )
        formats = CATALOG.get(self.field, {}).get("formats", {})
        item = formats.get(self.format)
        if (
            not item
            or self.case not in (item["cases"] or [""])
            or self.register not in item["registers"]
        ):
            raise ChoiceError("Цей формат, відмінок або регістр недоступний для вибраного поля.")

    @property
    def tag(self):
        return f"dg1:{self.role}:{self.field}:{self.format}:{self.case}:{self.register}"

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict) or data.keys() != cls.__annotations__.keys():
            raise ChoiceError("Некоректний набір параметрів поля.")
        return cls(**data)

    @classmethod
    def from_tag(cls, tag):
        parts = tag.split(":")
        if len(parts) != 6 or parts[0] != "dg1":
            raise ChoiceError("Невідомий тег. Виберіть поле заново.")
        return cls(*parts[1:])

    def sources(self, slot):
        parts = [self.field]
        if self.field == "full_name":
            parts = ["surname", "name"]
            if self.format != "sign":
                parts.append("patronymic")
        for part in parts:
            label = CATALOG[part]["label"]
            if part in EXAMPLES and self.format != "short":
                case = self.case or "nominative"
                if part != "surname" and self.format in ("initials", "first"):
                    case = "nominative"
                forms = (
                    ADDRESSEE.get(part, EXAMPLES[part])
                    if self.role == "Адресат"
                    else EXAMPLES[part]
                )
                example = forms[list(CASES).index(case)]
                label += " · " + CASES[case].lower()
                key = f"{part}:{case}"
            else:
                key = "short" if part == "position" else part
                example = SAMPLES[key]
                if part == "text":
                    key += ":" + slot
                if part == "position":
                    label += " · скорочена"
            yield {"key": f"{self.role}:{key}", "label": label, "example": example, "part": part}

    def render(self, slot, values, demo):
        data = {}
        for source in self.sources(slot):
            value = values.get(source["key"], source["example"] if demo else "")
            if not value.strip() and source["part"] != "text":
                raise ChoiceError("Заповніть поле «" + source["label"] + "».")
            data[source["part"]] = value.strip() if source["part"] != "text" else value
        if self.field == "full_name":
            surname, name, middle = data["surname"], data["name"], data.get("patronymic", "")
            if self.format in ("initials", "first"):
                initials = f"{name[0].upper()}. {middle[0].upper()}."
                result = (
                    f"{initials} {surname}" if self.format == "first" else f"{surname} {initials}"
                )
            elif self.format == "sign":
                result = f"{name} {surname.upper()}"
            elif self.format == "last":
                result = f"{name} {middle} {surname}"
            else:
                result = f"{surname.upper() if self.format == 'caps' else surname} {name} {middle}"
        elif self.field == "date":
            result = format_date(data["date"], self.format)
        else:
            result = data[self.field]
            if self.format == "initial":
                result = result[0].upper() + "."
        if self.register == "first":
            return result[:1].upper() + result[1:]
        return result if self.register == "keep" else TRANSFORMS[self.register](result)


def validate_values(values):
    if not isinstance(values, dict) or any(
        not isinstance(value, str) or len(value) > 4000 or _INVALID_XML.search(value)
        for value in values.values()
    ):
        raise ChoiceError("Перевірте текстові значення. Ліміт одного значення — 4000 символів.")


def format_date(value, fmt):
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ChoiceError("Введіть чинну дату.") from None
    return (
        day.strftime("%d.%m.%Y")
        if fmt == "digits"
        else f"{day.day} {MONTHS[day.month - 1]} {day.year} року"
    )
