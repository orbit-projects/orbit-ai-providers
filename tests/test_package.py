"""Package-level smoke checks."""

from orbit_ai_providers import __version__


def test_package_version_is_declared() -> None:
    assert __version__ == "0.1.0a1"
