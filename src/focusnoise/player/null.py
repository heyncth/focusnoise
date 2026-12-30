class NullAudioSink:
    def __init__(self) -> None:
        self.blocks: list[list[float]] = []
        self.start_count = 0
        self.stop_count = 0

    def start(self) -> None:
        self.start_count += 1

    def write(self, samples) -> None:
        self.blocks.append([float(sample) for sample in samples])

    def stop(self) -> None:
        self.stop_count += 1
