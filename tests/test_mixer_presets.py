import pytest

from focusnoise import PRESETS, VOICES, MixConfig

EXPECTED = {
    "classic_pink": {"pink": 0.40},
    "rainy_focus": {"rain": 0.45, "pink": 0.20},
    "ocean_sleep": {"ocean": 0.50, "brown": 0.20},
    "windy_study": {"wind": 0.35, "pink": 0.25},
    "office_shield": {"pink": 0.50, "white": 0.20},
    "all_max": {name: 1.0 for name in VOICES},
}


def test_presets_have_exact_gains_and_master() -> None:
    assert set(PRESETS) == set(EXPECTED)
    for name, gains in EXPECTED.items():
        config = PRESETS[name]
        assert isinstance(config, MixConfig)
        assert config.gains == {
            voice: gains.get(voice, 0.0) for voice in VOICES
        }
        assert config.master_volume == 0.40


def test_all_max_sets_all_seven_voices_to_one() -> None:
    assert PRESETS["all_max"].gains == {name: 1.0 for name in VOICES}


def test_partial_gains_are_filled_with_zero() -> None:
    config = MixConfig(gains={"rain": 0.3, "fan": 1})
    assert config.gains == {
        "white": 0.0,
        "pink": 0.0,
        "brown": 0.0,
        "rain": 0.3,
        "ocean": 0.0,
        "wind": 0.0,
        "fan": 1.0,
    }
    assert config.master_volume == 0.40
    assert MixConfig().gains == {name: 0.0 for name in VOICES}


@pytest.mark.parametrize(
    "make_config",
    [
        lambda: MixConfig(gains=[]),
        lambda: MixConfig(gains="pink"),
        lambda: MixConfig(gains={"bogus": 0.5}),
        lambda: MixConfig(gains={"white": -0.01}),
        lambda: MixConfig(gains={"white": 1.01}),
        lambda: MixConfig(gains={"white": float("nan")}),
        lambda: MixConfig(gains={"white": float("inf")}),
        lambda: MixConfig(gains={"white": True}),
        lambda: MixConfig(gains={"white": "0.5"}),
        lambda: MixConfig(master_volume=-0.01),
        lambda: MixConfig(master_volume=1.01),
        lambda: MixConfig(master_volume=float("nan")),
        lambda: MixConfig(master_volume=float("inf")),
        lambda: MixConfig(master_volume=True),
    ],
)
def test_mix_config_rejects_invalid_gains(make_config) -> None:
    with pytest.raises(ValueError):
        make_config()
