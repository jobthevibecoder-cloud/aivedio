from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

import requests

SAMPLE_RATE = 22050
DEFAULT_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"
TTS_MODEL = os.getenv("ELEVENLABS_TTS_MODEL", "eleven_multilingual_v2")


def _speech_model(language: str) -> str:
    """Use v3 for Swahili, which multilingual v2 does not support."""
    configured = os.getenv("ELEVENLABS_TTS_MODEL", "").strip()
    if configured:
        return configured
    value = (language or "").lower()
    if "swahili" in value or "kiswahili" in value:
        return "eleven_v3"
    return TTS_MODEL
SFX_MODEL = "eleven_text_to_sound_v3"


def _runtime_secrets() -> dict[str, Any]:
    home = Path(os.getenv(
        "VIDEO_PRODUCER_HOME",
        "/kaggle/working/.video_producer" if Path("/kaggle/working").exists()
        else str(Path.home() / ".video_producer"),
    ))
    try:
        value = json.loads((home / "secrets.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _secret(name: str) -> str:
    return str(os.getenv(name.upper()) or _runtime_secrets().get(name.lower()) or "").strip()


def _run(command: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        detail = (result.stderr or result.stdout or "Command failed.")[-1800:]
        raise RuntimeError(detail)
    return result


def _duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is required for audio/video timing.")
    result = _run([
        ffprobe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ], timeout=60)
    try:
        return max(0.0, float(result.stdout.strip()))
    except ValueError:
        return 0.0


def _normalise_wav(source: Path, target: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required to normalise generated speech.")
    _run([
        ffmpeg, "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
        "-c:a", "pcm_s16le", str(target),
    ], timeout=180)


def _language_code(language: str) -> str:
    value = (language or "English").lower()
    if "swahili" in value or "kiswahili" in value:
        return "sw"
    if "french" in value:
        return "fr"
    if "spanish" in value:
        return "es"
    return "en"


def _voice_mapping(project: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    raw = _secret("ELEVENLABS_VOICE_MAP")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                mapping = {str(k).casefold(): str(v).strip() for k, v in parsed.items() if str(v).strip()}
        except json.JSONDecodeError:
            pass
    for character in project.get("characters", []):
        if isinstance(character, dict) and character.get("voice_id"):
            mapping[str(character.get("name", "")).casefold()] = str(character["voice_id"]).strip()
    return mapping


def _speech_to_file(text: str, voice_id: str, language: str, output_dir: Path, index: int) -> tuple[Path, str]:
    safe_text = str(text or "").strip()
    if not safe_text:
        raise ValueError("Dialogue text cannot be empty.")
    if len(safe_text) > 2400:
        raise ValueError("A dialogue line exceeds the 2,400-character production limit.")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"dialogue_{index:04d}.wav"
    api_key = _secret("ELEVENLABS_API_KEY")
    if api_key and voice_id:
        response = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128",
            headers={"xi-api-key": api_key, "Content-Type": "application/json"},
            json={
                "text": safe_text,
                "model_id": _speech_model(language),
                **({"language_code": "sw"} if _speech_model(language) == "eleven_v3" and _language_code(language) == "sw" else {}),
            },
            timeout=180,
        )
        if response.ok:
            mp3 = output_dir / f"dialogue_{index:04d}.mp3"
            mp3.write_bytes(response.content)
            _normalise_wav(mp3, target)
            return target, "ElevenLabs " + _speech_model(language)
        raise RuntimeError(f"ElevenLabs speech generation failed ({response.status_code}): {response.text[:500]}")

    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak:
        raise RuntimeError("No speech engine is available. Add ELEVENLABS_API_KEY or install espeak-ng.")
    voice = _language_code(language)
    result = subprocess.run(
        [espeak, "-w", str(target), "-s", "148", "-v", voice, safe_text],
        capture_output=True, text=True, timeout=90,
    )
    if result.returncode:
        # Some espeak-ng builds omit Swahili. Keep the voice fallback explicit.
        result = subprocess.run(
            [espeak, "-w", str(target), "-s", "148", "-v", "en", safe_text],
            capture_output=True, text=True, timeout=90,
        )
    if result.returncode or not target.exists() or target.stat().st_size < 44:
        raise RuntimeError("Offline speech synthesis failed: " + (result.stderr or "no WAV output")[-500:])
    _normalise_wav(target, target.with_name(target.stem + "_normalised.wav"))
    normalised = target.with_name(target.stem + "_normalised.wav")
    normalised.replace(target)
    return target, "eSpeak offline fallback"


def _collect_shots(episode: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for scene_index, scene in enumerate(episode.get("scenes", []), 1):
        shots = scene.get("shots") if isinstance(scene.get("shots"), list) else []
        scene_dialogue = scene.get("dialogue") if isinstance(scene.get("dialogue"), list) else []
        unassigned = [d for d in scene_dialogue if isinstance(d, dict) and str(d.get("line", "")).strip()]
        for shot_index, source in enumerate(shots, 1):
            shot = dict(source) if isinstance(source, dict) else {}
            own = shot.get("dialogue") if isinstance(shot.get("dialogue"), list) else []
            if not own and unassigned and shots:
                start = round((shot_index - 1) * len(unassigned) / len(shots))
                end = round(shot_index * len(unassigned) / len(shots))
                own = unassigned[start:end]
            result.append({
                "shot": shot,
                "scene_index": scene_index,
                "scene": scene,
                "dialogue": [d for d in own if isinstance(d, dict) and str(d.get("line", "")).strip()],
            })
    return result


def _write_music_loop(path: Path, duration_seconds: float, mood: str) -> None:
    """Create an original, low-volume harmonic underscore without using third-party music."""
    duration_seconds = max(1.0, min(float(duration_seconds), 1800.0))
    loop_seconds = 8
    count = SAMPLE_RATE * loop_seconds
    progression = (110.00, 130.81, 146.83, 98.00)
    mood_scale = 0.82 if any(x in (mood or "").lower() for x in ("tense", "thriller", "suspense", "dark")) else 1.0
    samples = array_s16 = bytearray()
    for index in range(count):
        t = index / SAMPLE_RATE
        chord = progression[int(t // 2) % len(progression)]
        phase = (t % 2) / 2
        swell = min(1.0, phase * 3.0, (1.0 - phase) * 3.0)
        value = (
            math.sin(2 * math.pi * chord * t)
            + 0.48 * math.sin(2 * math.pi * chord * 1.5 * t)
            + 0.28 * math.sin(2 * math.pi * chord * 2.0 * t)
        ) * 0.055 * mood_scale * max(0.12, swell)
        packed = int(max(-1.0, min(1.0, value)) * 32767)
        samples.extend(struct.pack("<h", packed))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        repeats = max(1, math.ceil(duration_seconds / loop_seconds))
        for _ in range(repeats):
            handle.writeframesraw(samples)
        handle.writeframes(b"")


def _generate_sfx(prompt: str, target: Path, duration_seconds: float = 4.0) -> bool:
    api_key = _secret("ELEVENLABS_API_KEY")
    if not api_key:
        return False
    response = requests.post(
        "https://api.elevenlabs.io/v1/sound-generation?output_format=mp3_44100_128",
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
        json={
            "text": prompt[:900],
            "model_id": SFX_MODEL,
            "duration_seconds": max(0.5, min(30.0, float(duration_seconds))),
            "prompt_influence": 0.45,
        },
        timeout=180,
    )
    if not response.ok:
        raise RuntimeError(f"ElevenLabs sound generation failed ({response.status_code}): {response.text[:400]}")
    mp3 = target.with_suffix(".mp3")
    mp3.parent.mkdir(parents=True, exist_ok=True)
    mp3.write_bytes(response.content)
    _normalise_wav(mp3, target)
    return True


def prepare_episode_audio(project: dict[str, Any], episode: dict[str, Any], output_dir: Path,
                          progress_callback=None) -> dict[str, Any]:
    """Create per-line speech, timed shot lengths, Foley and an original music bed."""
    output_dir = Path(output_dir)
    speech_dir = output_dir / "speech"
    effects_dir = output_dir / "effects"
    speech_dir.mkdir(parents=True, exist_ok=True)
    effects_dir.mkdir(parents=True, exist_ok=True)
    characters = {str(c.get("name", "")).casefold(): c for c in project.get("characters", []) if isinstance(c, dict)}
    voices = _voice_mapping(project)
    default_voice = _secret("ELEVENLABS_DEFAULT_VOICE_ID") or DEFAULT_VOICE_ID
    tracks = []
    shot_durations = []
    warnings = []
    speech_index = 0

    flattened = _collect_shots(episode)
    if not flattened:
        raise ValueError("The screenplay has no storyboard shots to produce.")
    total_dialogue = sum(len(item["dialogue"]) for item in flattened)
    if progress_callback:
        progress_callback(f"AUDIO STEP 1/4 — Found {total_dialogue} dialogue lines across {len(flattened)} shots.")
    for shot_number, item in enumerate(flattened, 1):
        planned = max(1.5, min(14.0, float(item["shot"].get("duration_seconds", 4) or 4)))
        cursor = 0.15
        for line in item["dialogue"]:
            speaker = str(line.get("character") or "Narrator").strip()
            text_value = str(line.get("line") or "").strip()
            if not text_value:
                continue
            speech_index += 1
            profile = characters.get(speaker.casefold(), {})
            voice_id = str(profile.get("voice_id") or voices.get(speaker.casefold()) or default_voice)
            if progress_callback:
                progress_callback(f"AUDIO STEP 2/4 — Generating dialogue {speech_index}/{total_dialogue} for {speaker}.")
            file_path, engine = _speech_to_file(
                text_value, voice_id, project.get("language", "English"), speech_dir, speech_index,
            )
            line_duration = _duration(file_path)
            if line_duration <= 0:
                raise RuntimeError(f"Could not measure dialogue audio for {speaker}.")
            tracks.append({
                "kind": "dialogue",
                "speaker": speaker,
                "text": text_value,
                "file": str(file_path),
                "shot_index": shot_number,
                "start_in_shot": round(cursor, 3),
                "duration": round(line_duration, 3),
                "engine": engine,
            })
            cursor += line_duration + 0.22
            if "eSpeak" in engine:
                warnings.append("Offline eSpeak voice used for " + speaker + ". Add ElevenLabs credentials and voice IDs for studio voices.")
            if progress_callback:
                progress_callback(f"AUDIO — Dialogue {speech_index}/{total_dialogue} ready for {speaker} ({engine}).")
        shot_durations.append(round(min(14.0, max(planned, cursor + 0.25 if item["dialogue"] else planned)), 3))

    # Use explicit scene sound-design prompts when present. Limit API usage to one effect per scene.
    sfx = []
    first_shot_by_scene = {}
    for shot_number, item in enumerate(flattened, 1):
        first_shot_by_scene.setdefault(item["scene_index"], shot_number)
    if _secret("ELEVENLABS_API_KEY") and os.getenv("ENABLE_SFX_GENERATION", "1") != "0":
        for scene_index, scene in enumerate(episode.get("scenes", []), 1):
            if progress_callback:
                progress_callback(f"AUDIO STEP 3/4 — Designing sound effect for scene {scene_index}/{len(episode.get('scenes', []))}.")
            design = scene.get("sound_design") if isinstance(scene.get("sound_design"), list) else []
            prompt = next((str(entry.get("prompt", "")).strip() for entry in design
                           if isinstance(entry, dict) and str(entry.get("prompt", "")).strip()), "")
            if not prompt:
                location = str(scene.get("location") or "story setting")
                prompt = f"Subtle cinematic ambience for {location}: room tone, distant environmental movement, natural atmosphere, no speech, no music."
            target = effects_dir / f"scene_{scene_index:03d}.wav"
            try:
                if _generate_sfx(prompt, target, 7.0):
                    sfx.append({"kind": "foley", "file": str(target), "shot_index": first_shot_by_scene.get(scene_index, 1),
                                "start_in_shot": 0.0, "duration": _duration(target), "prompt": prompt})
            except Exception as exc:
                warnings.append("Sound effect skipped for scene " + str(scene_index) + ": " + str(exc)[:220])

    planned_total = sum(shot_durations)
    music_file = output_dir / "original_underscore.wav"
    if progress_callback:
        progress_callback("AUDIO STEP 4/4 — Creating the original music underscore and assembling timed audio tracks.")
    _write_music_loop(music_file, planned_total + 1.0, project.get("genre", "drama"))
    manifest = {
        "version": 1,
        "shot_durations": shot_durations,
        "tracks": tracks,
        "sound_effects": sfx,
        "music_file": str(music_file),
        "music_description": "Original synthesized ambient underscore generated in the production runtime.",
        "warnings": warnings,
        "speech_count": len(tracks),
        "sfx_count": len(sfx),
        "engine": "ElevenLabs with eSpeak fallback",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "audio_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    if progress_callback:
        progress_callback(f"AUDIO COMPLETE — Saved {len(tracks)} dialogue tracks, {len(sfx)} sound effects and subtitle timing data.")
    return manifest


def _srt_time(seconds: float) -> str:
    millis = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def assemble_final_video(
    video_path: Path,
    output_path: Path,
    audio_manifest_path: Path,
    timeline_path: Path,
    aspect_ratio: str = "9:16",
) -> dict[str, Any]:
    """Mix dialogue, Foley and original underscore, add captions, and master final H.264 MP4."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    video_path = Path(video_path)
    output_path = Path(output_path)
    audio = json.loads(Path(audio_manifest_path).read_text(encoding="utf-8"))
    timeline = json.loads(Path(timeline_path).read_text(encoding="utf-8"))
    shots = timeline.get("shots", [])
    shot_by_index = {int(item["index"]): item for item in shots}
    total_duration = max((float(item["offset"]) + float(item["duration"]) for item in shots), default=1.0)
    if not shots or total_duration <= 0:
        raise RuntimeError("The Blender render did not produce a valid shot timeline.")

    # Each input is delayed to the start of its shot/action. Audio stays in the project for editing.
    inputs = []
    filters = []
    labels = []
    captions = []
    caption_number = 0
    for track in audio.get("tracks", []):
        shot = shot_by_index.get(int(track.get("shot_index", 0)))
        source = Path(track.get("file", ""))
        if not shot or not source.is_file():
            continue
        start = float(shot["offset"]) + float(track.get("start_in_shot", 0))
        delay_ms = max(0, int(round(start * 1000)))
        input_index = len(inputs) + 1
        inputs.append(source)
        label = f"voice{input_index}"
        filters.append(f"[{input_index}:a]adelay={delay_ms}|{delay_ms},volume=1.0[{label}]")
        labels.append(f"[{label}]")
        caption_number += 1
        end = min(total_duration, start + float(track.get("duration", 1.0)))
        if end > start:
            speaker = str(track.get("speaker", "")).strip()
            text_value = str(track.get("text", "")).replace("\n", " ").strip()
            caption = (speaker + ": " if speaker else "") + text_value
            captions.append((start, end, caption))

    for effect in audio.get("sound_effects", []):
        shot = shot_by_index.get(int(effect.get("shot_index", 0)))
        source = Path(effect.get("file", ""))
        if not shot or not source.is_file():
            continue
        start = float(shot["offset"]) + float(effect.get("start_in_shot", 0))
        delay_ms = max(0, int(round(start * 1000)))
        input_index = len(inputs) + 1
        inputs.append(source)
        label = f"sfx{input_index}"
        filters.append(f"[{input_index}:a]adelay={delay_ms}|{delay_ms},volume=0.32[{label}]")
        labels.append(f"[{label}]")

    music = Path(audio.get("music_file", ""))
    if music.is_file():
        input_index = len(inputs) + 1
        inputs.append(music)
        label = f"music{input_index}"
        filters.append(f"[{input_index}:a]volume=0.18,atrim=duration={total_duration:.3f}[{label}]")
        labels.append(f"[{label}]")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if labels:
        filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0,alimiter=limit=0.95[outa]")
        filter_graph = ";".join(filters)
    else:
        raise RuntimeError("No speech, Foley or music track was available to master.")
    args = [ffmpeg, "-y", "-i", str(video_path)]
    for source in inputs:
        args.extend(["-i", str(source)])

    width, height = (1280, 720) if aspect_ratio == "16:9" else ((1080, 1080) if aspect_ratio == "1:1" else (720, 1280))
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p"
    )
    srt_path = output_path.with_suffix(".srt")
    srt_text = []
    for index, (start, end, caption) in enumerate(sorted(captions, key=lambda x: x[0]), 1):
        safe = caption.replace("-->", "→")
        srt_text.extend([str(index), f"{_srt_time(start)} --> {_srt_time(end)}", safe, ""])
    srt_path.write_text("\n".join(srt_text), encoding="utf-8")
    if srt_text:
        args.extend(["-i", str(srt_path)])
    args.extend([
        "-filter_complex", filter_graph, "-map", "0:v:0", "-map", "[outa]",
        "-vf", video_filter, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-t", f"{total_duration:.3f}",
        "-movflags", "+faststart", "-metadata", "title=AI Video Producer final episode",
    ])
    if srt_text:
        args.extend(["-map", f"{len(inputs) + 1}:s:0", "-c:s", "mov_text"])
    args.append(str(output_path))
    _run(args, timeout=max(900, int(total_duration * 30)))
    return {
        "video": str(output_path),
        "captions": str(srt_path),
        "duration_seconds": round(total_duration, 2),
        "size_bytes": output_path.stat().st_size,
        "speech_count": int(audio.get("speech_count", 0)),
        "sound_effect_count": int(audio.get("sfx_count", 0)),
        "audio_warnings": audio.get("warnings", []),
    }
