from __future__ import annotations

import wave

from app.audio_engine import _collect_shots, _srt_time, _write_music_loop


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
