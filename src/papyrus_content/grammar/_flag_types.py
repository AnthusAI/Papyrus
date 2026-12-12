"""The flag rules the wrapped operator verbs share when they declare the flags their function takes (PPY-97e49f)."""

TEXT = {"type": "string"}
SWITCH = {"type": "boolean"}
WHOLE_NUMBER = {"type": "integer"}
COUNT = {"type": "integer", "minimum": 0}
POSITIVE_COUNT = {"type": "integer", "minimum": 1}
NUMBER = {"type": "number"}
REPEATED_TEXT = {"type": "string", "repeatable": True}
TRUE_OR_FALSE = {"type": "string", "enum": ["1", "true", "yes", "on", "0", "false", "no", "off"]}
