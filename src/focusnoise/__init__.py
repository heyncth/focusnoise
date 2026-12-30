__version__ = "1.0.0"

from .errors import FocusNoiseError, InvalidSelectionError, UnsupportedFormatError
from .mixer import (
    PRESETS,
    VOICES,
    MixConfig,
    NoiseMixer,
    clear_mix,
    load_mix,
    save_mix,
    volume_warning,
)
from .player import AudioSink, NullAudioSink, SoundDeviceSink, play_to_sink
from .trimmer import (
    DecodedAudio,
    Selection,
    clamp_selection,
    compute_peaks,
    export_wav,
    format_timecode,
    trim_wav,
)
from .timer import (
    POMODORO_PRESETS,
    Phase,
    PomodoroConfig,
    PomodoroState,
    SleepTimer,
    format_status,
    next_phase,
    remaining_seconds,
    render_chime,
)

__all__ = [
    "AudioSink",
    "DecodedAudio",
    "FocusNoiseError",
    "InvalidSelectionError",
    "MixConfig",
    "NoiseMixer",
    "NullAudioSink",
    "POMODORO_PRESETS",
    "PRESETS",
    "Phase",
    "PomodoroConfig",
    "PomodoroState",
    "Selection",
    "SleepTimer",
    "SoundDeviceSink",
    "UnsupportedFormatError",
    "VOICES",
    "__version__",
    "clamp_selection",
    "compute_peaks",
    "export_wav",
    "format_timecode",
    "trim_wav",
    "volume_warning",
    "save_mix",
    "load_mix",
    "clear_mix",
    "format_status",
    "next_phase",
    "remaining_seconds",
    "render_chime",
    "play_to_sink",
]
