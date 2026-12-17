"""Small strict JSON boundary shared by local files, HTTP input and model output."""
from __future__ import annotations

import json
import math


def strict_json_loads(raw: str | bytes) -> object:
    """Reject ambiguous keys, non-finite numbers and invalid Unicode; accept UTF-8 only."""
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8')
    if not isinstance(raw, str):
        raise ValueError('JSON input must be text or UTF-8 bytes')

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON object keys are not allowed')
            result[key] = value
        return result

    def constant(_value):
        raise ValueError('Non-finite JSON numbers are not allowed')

    def decimal(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('Non-finite JSON numbers are not allowed')
        return number

    parsed = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant, parse_float=decimal)
    pending = [(parsed, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > 64:
            raise ValueError('JSON nesting exceeds the supported depth')
        if isinstance(value, str):
            value.encode('utf-8')
        elif isinstance(value, dict):
            pending.extend((item, depth + 1) for pair in value.items() for item in pair)
        elif isinstance(value, list):
            pending.extend((item, depth + 1) for item in value)
    return parsed
