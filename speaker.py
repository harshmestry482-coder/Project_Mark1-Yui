"""Voice ID: learns your voice so Yui can ignore other people. It is a filter, not security."""
import urllib.request

import numpy as np

import bus
import config
from memory import data_folder

MODEL = "wespeaker_en_voxceleb_resnet34.onnx"
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"


def profile_file():
    return data_folder() / "voice_profile.npy"


class VoiceID:
    def __init__(self, required=False):
        """required=True is used while learning your voice."""
        self.extractor, self.profiles = None, None
        if not config.VOICE_ID and not required:
            return
        if not profile_file().exists() and not required:
            bus.notice("I haven't learned your voice yet. Close me and run: python enroll_voice.py")
            return
        try:
            self._load()
        except Exception as error:
            if required:
                raise
            bus.notice(f"Voice ID is off: {error}")

    def _load(self):
        import sherpa_onnx
        folder = config.FOLDER / "models"
        folder.mkdir(exist_ok=True)
        (folder / ".gitignore").write_text("*\n")
        path = folder / MODEL
        if not path.exists():
            print("Downloading the voice ID model (first time only)...")
            part = folder / (MODEL + ".part")
            urllib.request.urlretrieve(URL + MODEL, part)
            part.replace(path)
        settings = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(path))
        self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(settings)
        if profile_file().exists():
            self.profiles = np.load(profile_file(), allow_pickle=False)

    def fingerprint(self, audio):
        """Numbers that describe how a voice sounds (16 kHz audio)."""
        stream = self.extractor.create_stream()
        stream.accept_waveform(sample_rate=16000, waveform=audio)
        stream.input_finished()
        vector = np.array(self.extractor.compute(stream), dtype=np.float32)
        return vector / (np.linalg.norm(vector) or 1)

    def matches(self, audio):
        if self.extractor is None or self.profiles is None:
            return True, 1.0
        score = float(np.max(self.profiles @ self.fingerprint(audio)))
        # very short words like "yes" are harder to recognise
        needed = config.VOICE_MATCH * (0.75 if len(audio) < 16000 * 1.2 else 1.0)
        return score >= needed, score
