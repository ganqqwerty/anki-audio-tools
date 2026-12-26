"""Shared settings for mouth de-click operations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .audio_dereverb_settings import bounded_number

DECLICK_ALGORITHMS = frozenset({"speech", "decrackle", "declicker", "izotope"})


@dataclass(frozen=True)
class DeclickSettings:
    """Sensitivity and strength use percentages. Max click uses milliseconds."""

    algorithm: str = "speech"
    sensitivity: int = 50
    strength: int = 100
    max_click_ms: float = 5.0

    @classmethod
    def from_mapping(cls, values: Mapping[str, object]) -> DeclickSettings:
        """Validate saved settings or overrides before passing them to an engine."""
        algorithm = str(values.get("declick_algorithm", cls.algorithm))
        return cls(
            algorithm=algorithm if algorithm in DECLICK_ALGORITHMS else cls.algorithm,
            sensitivity=int(bounded_number(values.get("declick_sensitivity"), cls.sensitivity, 0, 100)),
            strength=int(bounded_number(values.get("declick_strength"), cls.strength, 0, 100)),
            max_click_ms=bounded_number(values.get("declick_max_click_ms"), cls.max_click_ms, 0.1, 5),
        )

    def to_mapping(self) -> dict[str, str | int | float]:
        """Return the keys used by the config, editor and batch commands."""
        return {
            "declick_algorithm": self.algorithm,
            "declick_sensitivity": self.sensitivity,
            "declick_strength": self.strength,
            "declick_max_click_ms": self.max_click_ms,
        }


def declick_overrides(values: object) -> dict[str, str | int | float]:
    """Keep saved defaults for any parameters the caller omitted."""
    if not isinstance(values, Mapping):
        return {}
    normalized = DeclickSettings.from_mapping(values).to_mapping()
    return {key: value for key, value in normalized.items() if values.get(key) is not None}
