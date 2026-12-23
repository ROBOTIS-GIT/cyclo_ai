"""MCP tool declarations, input checks and defaults shared with Python callers."""

import json

from jsonschema import Draft202012Validator
from mcp import types

from .config import PACKAGE

TOOLS = types.ListToolsResult.model_validate_json((PACKAGE / "tools.json").read_bytes())
SCHEMAS = {t.name: Draft202012Validator(t.input_schema) for t in TOOLS.tools}


def normalize(schema, value):
    if isinstance(value, dict):
        if isinstance(schema.get("additionalProperties"), dict):
            return {k: normalize(schema["additionalProperties"], v) for k, v in value.items()}
        properties = schema.get("properties", {})
        return {
            k: normalize(s, value.get(k, s.get("default")))
            for k, s in properties.items()
            if k in value or "default" in s
        }
    if isinstance(value, list):
        return [normalize(schema.get("items", {}), v) for v in value]
    if type(value) is float and value.is_integer():
        return int(value)
    return value


def validation_message(error):
    """Keep the original tool client's paths, numeric types and bounds in errors."""
    rule = error.validator
    schema = error.schema
    path = list(error.path)
    actual = {
        str: "string",
        int: "number",
        float: "number",
        list: "array",
        dict: "object",
        bool: "boolean",
    }.get(type(error.instance), "null")
    if rule == "required":
        key = error.message.split("'")[1]
        path.append(key)
        schema = schema["properties"][key]
        actual = "undefined"
    if "enum" in schema:
        message = "Invalid option: expected one of " + "|".join(map(json.dumps, schema["enum"]))
    elif "anyOf" in schema:
        message = "Invalid input"
    elif rule in ("required", "type"):
        expected = schema["type"]
        if expected == "integer":
            expected = "int" if actual == "number" else "number"
        message = f"Invalid input: expected {expected}, received {actual}"
    elif rule == "additionalProperties":
        keys = [
            json.dumps(k, ensure_ascii=False)
            for k in error.instance
            if k not in schema["properties"]
        ]
        message = ("Unrecognized key: " if len(keys) == 1 else "Unrecognized keys: ") + ", ".join(
            keys
        )
    elif rule in ("minimum", "maximum", "minItems", "maxItems", "minLength", "maxLength"):
        limit = error.validator_value
        label, op = ("small", ">=") if rule.startswith("min") else ("big", "<=")
        numeric = "int" if abs(limit) == 9007199254740991 else "number"
        kind, suffix = {
            "array": ("array to have", " items"),
            "string": ("string to have", " characters"),
        }.get(actual, (numeric + " to be", ""))
        message = f"Too {label}: expected {kind} {op}{limit}{suffix}"
    else:
        message = error.message
    return (".".join(map(str, path)) + ": " if path else "") + message


def input_error(name, error):
    if name == "dynamixel_write":
        if error.validator == "oneOf":
            if error.path and error.path[0] == "items":
                return "Each item requires a raw integer or an ordered array of raw integers."
            return "Choose items with targets, ids or all=true, or swapIds with two targets or ids."
        if error.validator == "not":
            return "Use connection options only with ids or all=true. Choose either port or bus."
    if name == "dynamixel_read":
        messages = {
            "oneOf": "Supply items or both address and length. Only raw reads accept synchronized.",
            "not": "Choose targets or connection details. Specify at most one of port and bus.",
            "uniqueItems": "Each list must contain distinct names or IDs.",
        }
        if error.validator in messages:
            return messages[error.validator]
    return validation_message(error)


def validate(name, args):
    if name not in SCHEMAS:
        raise ValueError(f"Unknown tool: {name}")
    validator = SCHEMAS[name]
    if name in {"robotis_source", "dynamixel_device"}:
        error = next(validator.iter_errors(args), None)
        if not error:
            if name == "robotis_source":
                return args
            # Apply only defaults that belong to this action.
            action = args["action"]
            fields = next(
                branch["properties"]
                for branch in validator.schema["oneOf"]
                if branch["properties"]["action"]["const"] == action
            )
            return {k: v for k, v in normalize(validator.schema, args).items() if k in fields}
        errors = [
            "Check required fields and options for the selected action"
            if error.validator == "oneOf"
            else validation_message(error)
        ]
    else:
        errors = list(dict.fromkeys(input_error(name, e) for e in validator.iter_errors(args)))
    if errors:
        raise ValueError(
            f"Input validation error: Invalid arguments for tool {name}: " + ", ".join(errors)
        )
    return normalize(validator.schema, args)
