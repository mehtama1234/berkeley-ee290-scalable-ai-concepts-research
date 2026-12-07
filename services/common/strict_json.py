"""JSON decoding helpers for unambiguous service and evidence contracts."""
from __future__ import annotations

import json


def decode_unique_json(text: str) -> object:
    """Reject duplicate object keys and non-standard numeric constants."""
    def unique_object(pairs: list[tuple[str, object]]) -> dict:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON property: {key}")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError(f"non-standard JSON constant: {value}")

    return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)
