from __future__ import annotations

import math
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from app.audio_engine import (
    _collect_shots,
    _srt_time,
    _write_music_loop,
    assemble_final_video,
)


def test_shot_dialogue_is_assigned_without_repeating_scene_lines():
    episode = {
        "scenes": [{
            "location": "Home",
            "dialogue": [
                {"character": "Achieng", "line": "The bill is overdue."},
                {"character": "Malik", "line": "I will call them."},
            ],
            "shots": [
                {"duration_seconds": 3},
                {"duration_seconds": 4},
            ],
        }]
    }
    rows = _collect_shots(episode)
    assert len(rows) == 2
    assert [len(item["dialogue"]) for item in rows] == [1, 1]
    assert rows[0]["dialogue"][0]["character"] == "Achieng"
    assert rows[1]["dialogue"][0]["character"] == "Malik"


def test_shot_specific_dialogue_takes_precedence_over_scene_dialogue():
    episode = {
        "scenes": [{
            "dialogue": [{"character": "Achieng", "line": "Canonical script line."}],
            "shots": [{"dialogue": [{"character": "Achieng", "line": "Shot-specific spoken line."}]}],
        }]
    }
    rows = _collect_shots(episode)
    assert rows[0]["dialogue"][0]["line"] == "Shot-specific spoken line."


def test_srt_time_formats_hour_minute_second_and_milliseconds():
    assert _srt_time(0) == "00:00:00,000"
    assert _srt_time(65.432) == "00:01:05,432"
    assert _srt_time(3661.007) == "01:01:01,007"


def test_original_music_generator_writes_valid_pcm_wav(tmp_path):
    target = tmp_path / "underscore.wav"
    _write_music_loop(target, 2.0, "tense suspense")
    with wave.open(str(target), "rb") as audio:
        assert audio.getnchannels() == 1
        assert audio.getsampwidth() == 2
        assert audio.getframerate() == 22050
        assert audio.getnframes() > 0


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                    reason="FFmpeg/FFprobe are required for the mastering integration test")
def test_ffmpeg_masters_video_with_dialogue_music_and_embedded_captions(tmp_path):
    video = tmp_path / "silent-video.mp4"
    dialogue = tmp_path / "dialogue.wav"
    music = tmp_path / "underscore.wav"
    audio_manifest = tmp_path / "audio_manifest.json"
    timeline = tmp_path / "timeline.json"
    output = tmp_path / "episode_final.mp4"

    subprocess.run([
        shutil.which("ffmpeg"), "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=1:r=12",
        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video),
    ], check=True, capture_output=True)

    sample_rate = 22050
    with wave.open(str(dialogue), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)
        samples = bytearray()
        for n in range(sample_rate):
            sample = int(6000 * math.sin(2 * math.pi * 330 * n / sample_rate))
            samples.extend(sample.to_bytes(2, "little", signed=True))
        audio.writeframes(samples)

    _write_music_loop(music, 2.0, "warm ambient")
    audio_manifest.write_text(__import__("json").dumps({
        "tracks": [{
            "kind": "dialogue",
            "speaker": "Achieng",
            "text": "The power bill has arrived.",
            "file": str(dialogue),
            "shot_index": 1,
            "start_in_shot": 0.0,
            "duration": 1.0,
        }],
        "sound_effects": [],
        "music_file": str(music),
        "speech_count": 1,
        "sfx_count": 0,
        "warnings": [],
    }), encoding="utf-8")
    timeline.write_text(__import__("json").dumps({
        "shots": [{"index": 1, "offset": 0.0, "duration": 1.0}],
    }), encoding="utf-8")

    result = assemble_final_video(video, output, audio_manifest, timeline, "1:1")
    assert output.is_file() and output.stat().st_size > 1000
    assert result["speech_count"] == 1
    assert Path(result["captions"]).is_file()
    assert "Achieng: The power bill has arrived." in Path(result["captions"]).read_text(encoding="utf-8")

    probe = subprocess.run([
        shutil.which("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type",
        "-of", "csv=p=0", str(output),
    ], check=True, capture_output=True, text=True)
    assert "video" in probe.stdout
    assert "audio" in probe.stdout
    assert "subtitle" in probe.stdout
