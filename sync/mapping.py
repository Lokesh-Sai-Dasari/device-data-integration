"""Turn a source record into a target record, following mapping.yaml."""
from pathlib import Path

import yaml

RULES_FILE = Path(__file__).resolve().parent.parent / "mapping.yaml"


class MappingError(ValueError):
    """The record cannot be sent as it is. A person has to look at it."""


def text(value):
    return " ".join(str(value).split()) or None if value is not None else None


def yes_no(value):
    return {"true": True, "false": False}.get(str(value).lower())


def number(value):
    return int(value)


def is_sold(value):
    return value == "In Commercial Distribution" if value else None


def check_digit_ok(code: str) -> bool:
    """The last digit of a GS1 barcode number is computed from the others, so typing mistakes show up."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(code[:-1])))
    return (10 - total % 10) % 10 == int(code[-1])


def primary_id(identifiers):
    primary = [i for i in identifiers or [] if i.get("type") == "Primary"]
    if len(primary) != 1:
        raise MappingError(f"expected one primary identifier, found {len(primary)}")
    code = primary[0]["id"]
    if primary[0].get("issuing_agency") == "GS1" and not (code.isdigit() and len(code) == 14 and check_digit_ok(code)):
        raise MappingError(f"{code} is not a valid GS1 number")
    return code


FUNCTIONS = {f.__name__: f for f in (text, yes_no, number, is_sold, primary_id)}


def load_rules(path: Path = RULES_FILE) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def apply(record: dict, rules: list[dict]) -> dict:
    out = {}
    for rule in rules:
        try:
            value = FUNCTIONS[rule["rule"]](record.get(rule["from"]))
        except (TypeError, ValueError) as error:
            raise MappingError(f"{rule['to']}: {error}") from error
        if value is None and rule["required"]:
            raise MappingError(f"{rule['to']} is missing")
        out[rule["to"]] = value
    return out
