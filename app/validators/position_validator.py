import re
from datetime import date, time, timedelta


class PositionValidator:

    @staticmethod
    def validate_position_number(num: str | int | None) -> int:
        if num is None or not str(num).strip():
            raise ValueError("Position number cannot be empty")

        try:
            num = int(num)
        except (ValueError, TypeError):
            raise ValueError("Position number must be an integer")

        if num <= 0:
            raise ValueError("Position number must be greater than 0")

        return num

    @staticmethod
    def validate_required_text(value):
        value = value.strip().lower() if value else ""

        if not value:
            raise ValueError("Field cannot be empty")

        return value

    @staticmethod
    def validate_optional_text(value):
        value = value.strip().lower() if value else None

        return value

POSITION_ATTRIBUTES = ("position_number", "code", "unit_short", "name_short", "name_nominative",
                       "name_genitive", "name_dative", "name_accusative", "name_instrumental",
                       "name_locative", "name_vocative")
# Optional staffing details. Files without these columns keep the stored values.
POSITION_EXTRA = ("shpk", "vos", "tariff")
POSITION_FIELDS = POSITION_ATTRIBUTES + POSITION_EXTRA
# The technical code is generated from the position number when it is not supplied.
POSITION_REQUIRED = tuple(key for key in POSITION_ATTRIBUTES if key != "code")
EXTRA_LABELS = {"shpk": "ШПК", "vos": "ВОС", "tariff": "Тарифний розряд"}
HEADER_ALIASES = {"шпк": "shpk", "вос": "vos", "тариф": "tariff", "тарифний_розряд": "tariff"}


def header_key(value):
    name = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return HEADER_ALIASES.get(name, name)


def has_code(row):
    return bool(str(row.get("code") or "").strip())


def missing_extra_warnings(header, positions):
    """Blank optional cells are allowed but should be visible before confirmation."""
    result = []
    for key in POSITION_EXTRA:
        numbers = [str(row["position_number"]) for row in positions if row.get(key) is None]
        if key in header and numbers:
            shown = ", ".join(numbers[:10]) + (" та інші" if len(numbers) > 10 else "")
            result.append(f"{EXTRA_LABELS[key]} не заповнено, кількість посад: {len(numbers)} (№ {shown}).")
    return result


def _title(value):
    """Lowercase ordinary words but keep abbreviations such as БпЛА or ОС."""
    words = str(value if value is not None else "").split()
    if all(word.upper() == word for word in words):
        return " ".join(words).lower()
    return " ".join(word if sum(char.isupper() for char in word) > 1 else word.lower() for word in words)


def _extra_text(value, label, limit):
    if isinstance(value, (date, time, timedelta)):
        raise ValueError(f"{label}: Excel перетворив значення на дату. Задайте клітинці формат «Текстовий» і впишіть його ще раз.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value if value is not None else "").split())
    if len(text) > limit:
        raise ValueError(f"{label}: до {limit} символів.")
    return text or None


def _tariff(value):
    text = _extra_text(value, EXTRA_LABELS["tariff"], 20)
    return re.sub(r"\s*/\s*", "/", text) if text else None


def validate_position(row):
    """The existing worksheet and historical-position correction share rules."""
    result = {"position_number": PositionValidator.validate_position_number(row["position_number"])}
    for key in POSITION_REQUIRED[1:]:
        PositionValidator.validate_required_text(str(row.get(key) or ""))
    result["code"] = (str(row["code"]).strip().upper() if has_code(row)
                      else f"POS-{result['position_number']:03d}")
    result["unit_short"] = " ".join(str(row["unit_short"]).split())
    for key in POSITION_ATTRIBUTES[3:]:
        result[key] = _title(row[key])
    if "shpk" in row:
        result["shpk"] = (_extra_text(row["shpk"], EXTRA_LABELS["shpk"], 100) or "").lower() or None
    if "vos" in row:
        result["vos"] = (_extra_text(row["vos"], EXTRA_LABELS["vos"], 30) or "").upper() or None
    if "tariff" in row:
        result["tariff"] = _tariff(row["tariff"])
    return result
