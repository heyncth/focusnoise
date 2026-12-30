import numpy as np


def _validate_sample_rate(sample_rate: int) -> int:
    if (
        isinstance(sample_rate, bool)
        or not isinstance(sample_rate, int)
        or not 16000 <= sample_rate <= 96000
    ):
        raise ValueError("sample_rate must be an integer in [16000, 96000]")
    return sample_rate


def _validate_blocksize(blocksize: int) -> int:
    if (
        isinstance(blocksize, bool)
        or not isinstance(blocksize, int)
        or blocksize <= 0
    ):
        raise ValueError("blocksize must be a positive integer")
    return blocksize


class SoundDeviceSink:
    def __init__(self, sample_rate: int, blocksize: int = 1024) -> None:
        self.sample_rate = _validate_sample_rate(sample_rate)
        self.blocksize = _validate_blocksize(blocksize)
        import sounddevice

        self.stream = sounddevice.OutputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=self.blocksize,
        )
        self._closed = False

    def start(self) -> None:
        self.stream.start()

    def write(self, samples) -> None:
        data = np.ascontiguousarray(samples, dtype=np.float32)
        self.stream.write(data)

    def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.stream.stop()
        finally:
            close = getattr(self.stream, "close", None)
            if callable(close):
                close()
