"""Runs inside the demucs environment: python -I providers/demucs/tests/test_adapter.py"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile

import julius
import lameenc
import numpy as np
import sphn
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
ADAPTER = os.path.join(HERE, "..", "src", "adapter.py")
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SPEECH = os.path.join(ROOT, "conformance", "fixtures", "audio", "speech.flac")


def song(rate, seconds):
    """A voice over a drum beat and a bass line, each part also returned on its own."""
    speech, speech_rate = sphn.read(SPEECH)
    voice = julius.resample_frac(torch.from_numpy(speech[0]), speech_rate, rate).numpy()[: int(rate * seconds)]
    t = np.arange(len(voice)) / rate
    beat = t % 0.5
    kick = 0.6 * np.sin(2 * np.pi * 55 * beat * (1 - beat)) * np.exp(-beat * 18)
    hat = 0.15 * np.random.default_rng(1).normal(0, 1, len(t)) * np.exp(-((t + 0.25) % 0.5) * 60)
    bass = 0.3 * np.sign(np.sin(2 * np.pi * 41.2 * t)) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t))
    parts = {"vocals": 0.5 * voice / np.abs(voice).max(), "drums": kick + hat, "bass": bass}
    return sum(parts.values()), parts


def write(path, samples, rate, channels=1):
    frames = np.repeat(np.asarray(samples)[:, None], channels, axis=1) if np.ndim(samples) == 1 else samples
    with wave.open(path, "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(np.round(np.clip(frames, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def read(data):
    with wave.open(data) as file:
        frames = np.frombuffer(file.readframes(file.getnframes()), dtype="<i2").astype(np.float64) / 32768
        return frames.reshape(-1, file.getnchannels()), file.getframerate()


def match(a, b):
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


class DemucsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *requests):
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests))
        env = {**os.environ, "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=lines, capture_output=True, text=True,
                             encoding="utf-8", env=env).stdout
        return [json.loads(line) for line in out.splitlines()]

    def run_on(self, capability, path, **settings):
        return self.call({"method": "invoke", "params": {
            "capability": capability, "settings": settings,
            "inputs": {"audio": {"path": path}}, "output_dir": tempfile.mkdtemp(dir=self.tmp)}})[0]

    def stems(self, path):
        reply = self.run_on("audio.separate.stems@1", path)
        self.assertIn("result", reply, reply)
        with zipfile.ZipFile(reply["result"]["outputs"]["archive"]["path"]) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        return reply["result"]["outputs"]["archive"], files

    def test_negative_full_scale_is_not_silence(self):
        sys.path.insert(0, os.path.join(HERE, "..", "src"))
        try:
            import adapter
            data, peak = adapter._wav(torch.tensor([[-1.0, 0.0, 0.0]]), 16000)
        finally:
            sys.path.pop(0)
        self.assertEqual(peak, 0.0)
        samples, rate = read(io.BytesIO(data))
        self.assertEqual(rate, 16000)
        self.assertEqual(float(samples[0, 0]), -1.0)

    def test_describe(self):
        reply = self.call({"method": "describe"})[0]["result"]
        self.assertEqual(reply["bindings"], ["audio.separate.stems@1", "audio.separate.vocals@1"])
        self.assertEqual(reply["upstream_version"], "4.1.0")

    def test_each_part_of_a_song_gets_its_own_stem(self):
        mix, parts = song(16000, 8)
        archive, files = self.stems(write(os.path.join(self.tmp, "song.wav"), mix, 16000))
        self.assertEqual(list(files), ["vocals.wav", "drums.wav", "bass.wav", "other.wav", "manifest.json"])
        for name in ("vocals", "drums", "bass"):
            stem, rate = read(io.BytesIO(files[f"{name}.wav"]))
            self.assertEqual((rate, stem.shape), (16000, (len(mix), 1)))     # the input's rate, channels and length
            for other, part in parts.items():
                if other == name:
                    self.assertGreater(match(stem[:, 0], part), 0.9, f"{name} does not sound like the {name}")
                else:
                    self.assertLess(abs(match(stem[:, 0], part)), 0.2, f"the {other} leaks into {name}")
        manifest = json.loads(files["manifest.json"])
        self.assertEqual((manifest["sample_rate"], manifest["channels"], manifest["seconds"]), (16000, 1, 8.0))
        self.assertEqual([s["name"] for s in manifest["stems"]], ["vocals", "drums", "bass", "other"])
        self.assertLess(manifest["stems"][3]["peak_dbfs"], manifest["stems"][0]["peak_dbfs"] - 10)   # little is left over
        self.assertEqual(archive["props"], {"stems": 4, "seconds": 8.0, "sample_rate": 16000, "channels": 1})

    def test_vocals_alone_or_the_music_without_them(self):
        mix, parts = song(44100, 6)
        stereo = np.stack([mix, 0.9 * mix], axis=1)
        path = write(os.path.join(self.tmp, "song.wav"), stereo, 44100, channels=2)
        music = parts["drums"] + parts["bass"]
        for keep, wanted, unwanted in (("vocals", parts["vocals"], music), ("instrumental", music, parts["vocals"])):
            reply = self.run_on("audio.separate.vocals@1", path, keep=keep)
            self.assertIn("result", reply, reply)
            result = reply["result"]["outputs"]["audio"]
            self.assertEqual(os.path.basename(result["path"]), f"{keep}.wav")
            out, rate = read(result["path"])
            self.assertEqual((rate, out.shape), (44100, stereo.shape))
            self.assertGreater(match(out[:, 0], wanted), 0.9, keep)
            self.assertLess(abs(match(out[:, 0], unwanted)), 0.2, keep)
            self.assertAlmostEqual(np.abs(out[:, 1]).max() / np.abs(out[:, 0]).max(), 0.9, delta=0.05)  # stereo kept

    def test_mono_at_the_models_own_rate_and_mp3(self):
        mix, _ = song(44100, 2)
        reply = self.run_on("audio.separate.vocals@1", write(os.path.join(self.tmp, "mono.wav"), mix, 44100))
        self.assertIn("result", reply, reply)
        out, rate = read(reply["result"]["outputs"]["audio"]["path"])
        self.assertEqual((rate, out.shape), (44100, (len(mix), 1)))
        encoder = lameenc.Encoder()
        encoder.set_bit_rate(192)
        encoder.set_in_sample_rate(44100)
        encoder.set_channels(1)
        mp3 = os.path.join(self.tmp, "song.mp3")
        with open(mp3, "wb") as file:
            file.write(encoder.encode(np.round(mix * 32767).astype("<i2").tobytes()) + encoder.flush())
        reply = self.run_on("audio.separate.vocals@1", mp3, keep="instrumental")
        self.assertIn("result", reply, reply)
        self.assertEqual(reply["result"]["outputs"]["audio"]["props"]["sample_rate"], 44100)

    def test_same_song_same_bytes(self):
        mix, _ = song(22050, 3)
        path = write(os.path.join(self.tmp, "song.wav"), mix, 22050)
        first = self.run_on("audio.separate.stems@1", path)["result"]["outputs"]["archive"]["path"]
        second = self.run_on("audio.separate.stems@1", path)["result"]["outputs"]["archive"]["path"]
        with open(first, "rb") as a, open(second, "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_silence_stays_silent(self):
        _, files = self.stems(write(os.path.join(self.tmp, "quiet.wav"), np.zeros((44100, 2)), 44100, channels=2))
        self.assertEqual([s["peak_dbfs"] for s in json.loads(files["manifest.json"])["stems"]], [None] * 4)
        stem, _ = read(io.BytesIO(files["vocals.wav"]))
        self.assertEqual((stem.shape, np.abs(stem).max()), ((44100, 2), 0))

    def test_refusals(self):
        text = os.path.join(self.tmp, "notes.wav")
        with open(text, "w") as file:
            file.write("not a recording")
        long = os.path.join(self.tmp, "long.wav")
        with wave.open(long, "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(8000)
            file.writeframes(bytes(2 * 8000 * 60 * 11))
        surround = write(os.path.join(self.tmp, "surround.wav"), np.zeros((4800, 6)), 48000, channels=6)
        cases = ((text, "audio.format.convert"), (long, "audio.edit.split"), (surround, "audio.format.channels"))
        for path, fix in cases:
            error = self.run_on("audio.separate.stems@1", path)["error"]["data"]
            self.assertEqual(error["code"], "input.unsupported", path)
            self.assertIn(fix, error["fix"])
        self.assertIn("11.0 minutes", self.run_on("audio.separate.stems@1", long)["error"]["message"])
        mix, _ = song(16000, 1)
        error = self.run_on("audio.separate.vocals@1", write(os.path.join(self.tmp, "a.wav"), mix, 16000), keep="drums")
        self.assertEqual(error["error"]["data"]["code"], "input.unsupported")


if __name__ == "__main__":
    unittest.main(verbosity=2)
