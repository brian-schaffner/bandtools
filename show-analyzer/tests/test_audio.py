import numpy as np
import pytest

from conftest import SR, _chord
from show_analyzer import audio

SHAPE = [0, 12, 16, 19]
MINOR_SHAPE = [0, 12, 15, 19]


def _progression(tonic: int, minor: bool) -> np.ndarray:
    steps = [(0, MINOR_SHAPE), (5, MINOR_SHAPE), (7, SHAPE), (0, MINOR_SHAPE)] if minor else \
        [(0, SHAPE), (5, SHAPE), (7, SHAPE), (0, SHAPE), (9, MINOR_SHAPE), (5, SHAPE), (7, SHAPE), (0, SHAPE)]
    return np.concatenate([_chord([36 + tonic + root + n for n in shape], 2.0) for root, shape in steps * 2])


@pytest.mark.parametrize("tonic", [0, 3, 7, 10])
@pytest.mark.parametrize("minor", [False, True])
def test_estimate_key_across_keys(tonic, minor):
    y = _progression(tonic, minor)
    resampled = np.interp(np.arange(0, y.size, SR / audio.KEY_SAMPLE_RATE), np.arange(y.size), y).astype(np.float32)
    estimate = audio.estimate_key(audio.chroma(resampled))
    assert estimate.key == audio.key_name(tonic, minor)
    assert estimate.confidence in ("high", "medium")


def test_relative_key_and_silence():
    assert audio.relative_of(9, True) == (0, False)
    assert audio.relative_of(7, False) == (4, True)
    assert audio.estimate_key(np.zeros(12)) is None
    assert audio.chroma(np.zeros(100, dtype=np.float32)).sum() == 0
