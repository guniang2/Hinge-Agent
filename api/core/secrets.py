import os
from typing import Any


def resolve_secret_value(value: Any) -> Any:
    """Resolve supported secret references.

    Supported syntax:
    - env://NAME: read NAME from environment variables
    - secret://NAME: alias of env://NAME for future KMS/Vault integration

    Non-string values are returned unchanged.
    """
    if not isinstance(value, str):
        return value

    if value.startswith("env://"):
        name = value[len("env://"):]
        return os.getenv(name, "")

    if value.startswith("secret://"):
        name = value[len("secret://"):]
        return os.getenv(name, "")

    return value


def resolve_secret_mapping(mapping: dict[str, Any] | None) -> dict[str, Any]:
    """Resolve secret references in a shallow mapping."""
    if not mapping:
        return {}
    return {key: resolve_secret_value(value) for key, value in mapping.items()}
