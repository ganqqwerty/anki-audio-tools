"""Validated defaults for the three bundled speech de-reverb engines."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

DEREVERB_ALGORITHMS = frozenset({"localvqe", "nara_wpe", "cathar"})


def bounded_number(value: object, default: float, minimum: float, maximum: float) -> float:
    """Accept finite numeric settings and clamp them to the supported range."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return default
    try:
        number = float(value)
    except ValueError:
        return default
    return min(maximum, max(minimum, number)) if math.isfinite(number) else default


def dereverb_overrides(values: object) -> dict[str, str | int | float]:
    """Validate only supplied settings, preserving unspecified saved defaults."""
    if not isinstance(values, Mapping):
        return {}
    normalized = DereverbSettings.from_mapping(values).to_mapping()
    return {key: value for key, value in normalized.items() if key in values and values[key] is not None}


@dataclass(frozen=True)
class DereverbSettings:
    """Natural-voice defaults, shared by editor, batch, and preset operations."""

    algorithm: str = "nara_wpe"
    mix: float = 0.5
    taps: int = 10
    delay: int = 3
    iterations: int = 3
    cathar_strength: float = 1.0

    @classmethod
    def from_mapping(cls, values: Mapping[str, object]) -> DereverbSettings:
        """Read schema-backed de-reverb keys without trusting bridge payloads."""
        algorithm = str(values.get("dereverb_algorithm", cls.algorithm))
        return cls(
            algorithm=algorithm if algorithm in DEREVERB_ALGORITHMS else cls.algorithm,
            mix=bounded_number(values.get("dereverb_mix"), cls.mix, 0, 1),
            taps=int(bounded_number(values.get("dereverb_taps"), cls.taps, 2, 30)),
            delay=int(bounded_number(values.get("dereverb_delay"), cls.delay, 1, 10)),
            iterations=int(bounded_number(values.get("dereverb_iterations"), cls.iterations, 1, 10)),
            cathar_strength=bounded_number(values.get("dereverb_cathar_strength"), cls.cathar_strength, 0, 5),
        )

    def to_mapping(self) -> dict[str, str | int | float]:
        """Return persisted and batch parameter keys."""
        return {
            "dereverb_algorithm": self.algorithm, "dereverb_mix": self.mix,
            "dereverb_taps": self.taps, "dereverb_delay": self.delay,
            "dereverb_iterations": self.iterations,
            "dereverb_cathar_strength": self.cathar_strength,
        }
