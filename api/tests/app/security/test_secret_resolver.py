from core.secrets import resolve_secret_mapping, resolve_secret_value


def test_resolve_secret_value_from_env(monkeypatch) -> None:
    """env:// references are read from environment variables."""
    monkeypatch.setenv("HINGE_AGENT_TEST_SECRET", "test-value")

    assert resolve_secret_value("env://HINGE_AGENT_TEST_SECRET") == "test-value"


def test_resolve_secret_value_from_secret_alias(monkeypatch) -> None:
    """secret:// is kept as a future KMS/Vault alias and currently maps to env."""
    monkeypatch.setenv("HINGE_AGENT_TEST_SECRET", "test-value")

    assert resolve_secret_value("secret://HINGE_AGENT_TEST_SECRET") == "test-value"


def test_resolve_secret_mapping_is_shallow(monkeypatch) -> None:
    """Mappings are resolved only for direct values, matching config use cases."""
    monkeypatch.setenv("HINGE_AGENT_TEST_SECRET", "token")

    resolved = resolve_secret_mapping({
        "Authorization": "env://HINGE_AGENT_TEST_SECRET",
        "nested": {"value": "env://HINGE_AGENT_TEST_SECRET"},
        "timeout": 30,
    })

    assert resolved["Authorization"] == "token"
    assert resolved["nested"] == {"value": "env://HINGE_AGENT_TEST_SECRET"}
    assert resolved["timeout"] == 30
