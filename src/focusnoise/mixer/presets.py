import math
from dataclasses import dataclass, field
from typing import Mapping

VOICES = ("white", "pink", "brown", "rain", "ocean", "wind", "fan")


def _validate_unit_value(label: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number in [0, 1]")
    if not math.isfinite(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{label} must be a finite number in [0, 1]")
    return float(value)


@dataclass(frozen=True)
class MixConfig:
    gains: Mapping[str, float] = field(default_factory=dict)
    master_volume: float = 0.40

    def __post_init__(self) -> None:
        if not isinstance(self.gains, Mapping):
            raise ValueError("gains must be a mapping")
        unknown = set(self.gains) - set(VOICES)
        if unknown:
            raise ValueError(f"unknown voice(s): {', '.join(sorted(unknown))}")

        normalized = {name: 0.0 for name in VOICES}
        for name, gain in self.gains.items():
            normalized[name] = _validate_unit_value(f"gain for {name}", gain)

        object.__setattr__(self, "gains", normalized)
        object.__setattr__(
            self,
            "master_volume",
            _validate_unit_value("master_volume", self.master_volume),
        )


HIGH_VOLUME_WARNING = (
    "Master volume above 0.75 may be unsafe for prolonged listening"
)


def volume_warning(master_volume: float) -> str | None:
    if (
        isinstance(master_volume, (int, float))
        and math.isfinite(master_volume)
        and master_volume <= 0.75
    ):
        return None
    return HIGH_VOLUME_WARNING


PRESETS = {
    "classic_pink": MixConfig(gains={"pink": 0.40}),
    "rainy_focus": MixConfig(gains={"rain": 0.45, "pink": 0.20}),
    "ocean_sleep": MixConfig(gains={"ocean": 0.50, "brown": 0.20}),
    "windy_study": MixConfig(gains={"wind": 0.35, "pink": 0.25}),
    "office_shield": MixConfig(gains={"pink": 0.50, "white": 0.20}),
    "all_max": MixConfig(gains={name: 1.0 for name in VOICES}),
}
