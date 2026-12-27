from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import base64
import zipfile
from contextlib import asynccontextmanager
import hmac
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from openai import OpenAI
from pydantic import BaseModel, Field
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from app.scene_studio import SceneSpecError, validate_scene_spec
from app.audio_engine import assemble_final_video, prepare_episode_audio

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.getenv("VIDEO_PRODUCER_HOME", "/kaggle/working/.video_producer" if Path("/kaggle/working").exists() else str(Path.home() / ".video_producer")))
PROJECTS = HOME / "projects"
STATE = HOME / "state"
EXPORTS = HOME / "exports"
SECRETS = HOME / "secrets.json"
MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
JOBS: dict[str, dict[str, Any]] = {}
# Job producers can be invoked from FastAPI sync handlers or MCP worker threads.
# A dedicated executor gives each queued job its own asyncio event loop and
# serializes heavy production work on a single Kaggle runtime.
JOB_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="producer-job")
JOB_LOCK = threading.RLock()

def ensure_dirs():
    for path in (HOME, PROJECTS, STATE, EXPORTS):
        path.mkdir(parents=True, exist_ok=True)

def secrets():
    data = {
        "nvidia_api_key": os.getenv("NVIDIA_API_KEY", ""),
        "ngrok_authtoken": os.getenv("NGROK_AUTHTOKEN", ""),
        "elevenlabs_api_key": os.getenv("ELEVENLABS_API_KEY", ""),
        "elevenlabs_voice_map": os.getenv("ELEVENLABS_VOICE_MAP", ""),
    }
    try:
        saved = json.loads(SECRETS.read_text(encoding="utf-8"))
        for key in data:
            if not data[key]:
                data[key] = saved.get(key, "")
    except (OSError, json.JSONDecodeError):
        pass
    return data

def llm():
    key = secrets()["nvidia_api_key"]
    if not key:
        raise RuntimeError("NVIDIA API key is missing. Re-run the Kaggle launch cell and enter it at the hidden prompt.")
    return OpenAI(api_key=key, base_url=BASE_URL, timeout=180, max_retries=2)

def utc():
    return datetime.now(timezone.utc).isoformat()

def write_json(path: Path, data: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)

def pid(value: str):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value or ""):
        raise ValueError("Invalid project ID")
    return value

def project_path(project_id: str):
    return PROJECTS / pid(project_id)

def load_project(project_id: str):
    path = project_path(project_id) / "project.json"
    if not path.exists():
        raise FileNotFoundError(project_id)
    return json.loads(path.read_text(encoding="utf-8"))

def save_project(project: dict[str, Any]):
    project["updated_at"] = utc()
    write_json(project_path(project["id"]) / "project.json", project)
    return project

def list_projects():
    ensure_dirs()
    result = []
    for path in PROJECTS.glob("*/project.json"):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            result.append({k: item.get(k) for k in ("id", "title", "status", "updated_at", "episode_count")})
        except Exception:
            continue
    return sorted(result, key=lambda x: x.get("updated_at") or "", reverse=True)

def skill(name: str):
    path = ROOT / "skills" / name / "SKILL.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""

def make_json(system: str, user: str):
    client = llm()
    messages = [
        {"role": "system", "content": system + "\nReturn one valid JSON object only, without Markdown fences."},
        {"role": "user", "content": user},
    ]
    try:
        response = client.chat.completions.create(
            model=MODEL, messages=messages, temperature=0.35,
            response_format={"type": "json_object"},
        )
    except Exception as error:
        # Some OpenAI-compatible model endpoints do not implement response_format.
        if "response_format" not in str(error).lower() and "json_object" not in str(error).lower():
            raise
        response = client.chat.completions.create(model=MODEL, messages=messages, temperature=0.25)
    raw = response.choices[0].message.content or "{}"
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("The model did not return valid JSON. Try again or choose another model.")
        value = json.loads(raw[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("The model returned an unexpected response.")
    return value

def create_series_plan(project: dict[str, Any]):
    system = (
        "You are the showrunner and story editor of a professional short-drama studio. "
        "Build original stories with cause-and-effect, character motivation, escalation and earned episode hooks. "
        + skill("drama_writer") + "\n" + skill("continuity_supervisor")
    )
    user = f"""
Create a production-ready series bible and episode outline from this creative brief.
MODE: {project['mode']}
TITLE: {project['title']}
GENRE: {project['genre']}
VISUAL STYLE: {project['visual_style']}
LANGUAGE: {project['language']}
EPISODES: {project['episode_count']}
TARGET LENGTH: {project['target_minutes']} minutes per episode
FORMAT: {project['aspect_ratio']}
STORY / IDEA:
{project['story']}

Return this JSON structure:
{{
 "title":"...", "logline":"...", "premise":"...", "themes":["..."], "tone":"...",
 "series_bible":{{"world":"...","central_conflict":"...","season_arc":"...","visual_language":"...","continuity_rules":["..."]}},
 "characters":[{{"name":"...","role":"...","age_range":"...","visual_description":"...","body_type":"...","skin_tone":"...","hairstyle":"...","hair_color":"...","facial_features":"...","personality":"...","motivation":"...","voice_notes":"...","wardrobe":{{"top_color":"...","bottom_color":"...","shoes_color":"...","accent_color":"..."}},"signature_accessory":"...","continuity_rules":["..."]}}],
 "locations":[{{"name":"...","environment_type":"home|gym|shop|school|office|medical|street|warehouse|interior","description":"Detailed, physically buildable set description: architecture, floor and wall materials, layout, doors, windows, fixed furniture, background and foreground zones.","lighting_mood":"time of day, practical light sources, colour temperature and emotional atmosphere","reusable_elements":["5-8 specific, story-relevant objects or architectural details that should recur consistently"]}}],
 "episodes":[{{"number":1,"title":"...","logline":"...","summary":"...","key_beats":["..."],"cliffhanger":"..."}}]
}}
Return exactly {project['episode_count']} episodes. Preserve names and character designs. Give every main character a production-ready visual profile: a clear body type, skin tone, hairstyle and hair colour, distinctive facial features, specific wardrobe colours, and one signature accessory where appropriate. Use stable descriptive values rather than vague phrases, and keep the profile consistent through the season. Make location descriptions visually specific and consistent; avoid generic phrases such as 'a room' or 'a street'. Each location must have a stable environment_type, 5-8 identifiable reusable elements, a clear floor plan, architectural details and a motivated lighting mood. Each episode must advance the overall season arc. Do not copy existing films, shows or protected characters.
"""
    plan = make_json(system, user)
    eps = plan.get("episodes")
    if not isinstance(eps, list) or len(eps) != project["episode_count"]:
        raise ValueError("The model returned an incomplete episode outline. Retry series planning.")
    plan["episodes"] = sorted(eps, key=lambda e: int(e.get("number", 0)))
    plan["model"] = MODEL
    return plan

def create_episode(project: dict[str, Any], number: int):
    plan = project.get("plan") or {}
    outline = next((e for e in plan.get("episodes", []) if int(e.get("number", 0)) == number), None)
    if not outline:
        raise ValueError("Episode outline not found. Generate the series plan first.")
    system = (
        "You are a short-drama screenwriter and storyboard director. Create filmable scenes, speakable dialogue, "
        "emotional subtext and purposeful camera coverage. " + skill("drama_writer") + "\n" + skill("animation_director")
    )
    user = f"""
Write the complete screenplay and shot plan for episode {number}.
SERIES BIBLE: {json.dumps(plan.get('series_bible', {}), ensure_ascii=False)}
CAST: {json.dumps(plan.get('characters', []), ensure_ascii=False)}
LOCATIONS: {json.dumps(plan.get('locations', []), ensure_ascii=False)}
SEASON OUTLINE: {json.dumps(plan.get('episodes', []), ensure_ascii=False)}
CURRENT EPISODE: {json.dumps(outline, ensure_ascii=False)}
SETTINGS: {project['language']}; {project['visual_style']}; {project['target_minutes']} minutes; {project['aspect_ratio']}.
Return JSON:
{{
 "number":{number},"title":"...","opening_hook":"...","closing_hook":"...",
 "scenes":[{{
   "scene_number":1,"slugline":"INT./EXT. PLACE - TIME","location":"approved location name",
   "characters":["..."],"purpose":"...","action":"filmable action",
   "dialogue":[{{"character":"...","line":"...","emotion":"...","delivery":"..."}}],
   "shots":[{{"shot_number":1,"shot_type":"wide|medium|close-up|over-the-shoulder|insert",
     "camera_movement":"static|push-in|pan|tracking|handheld","camera_angle":"...",
     "visual_description":"...","character_action":"...","performances":[{{"character":"...","action":"idle|talk|walk|sit|point|reach|wave|react|listen|pick up|put down|carry|phone|turn|kneel","gesture":"...","facial_expression":"neutral|happy|sad|angry|surprised|worried|determined","gaze":"...","intensity":0.7}}],
     "dialogue":[{{"character":"...","line":"Exact dialogue spoken during this shot","emotion":"...","delivery":"..."}}],
     "props":[{{"name":"...","type":"paper|phone|cup|backpack|book|box|ball|generic","position":[1.1,-0.15,0.78],"color":"..."}}],
     "interactions":[{{"character":"...","prop":"...","action":"pick_up|put_down|hold|read|use_phone|hand_over|open|close|throw","hand":"R","start_frame":6,"end_frame":26,"end_position":[1.0,0.0,0.7]}}],
     "blocking":[{{"character":"...","position":[0.0,0.0,0.0],"rotation":0}}],
     "camera_path":[{{"frame":1,"position":[0,-9,3.4],"target":[0,0,1.35]}}],
     "duration_seconds":4,"mood":"..."}}]
   ,"sound_design":[{{"type":"ambience|foley|transition","prompt":"One concise original sound-design cue for this scene."}}]
 }}],
 "continuity_notes":["..."]
}}
Create enough material for the target duration. Include 2-5 shots per scene. In each shot, describe the set details visible in frame and how characters use furniture and props. Respect approved environments and reusable elements. Add one performance per visible character. Name props explicitly whenever anyone touches or carries one, and use the interactions array for pick-ups, putting objects down, reading, phone use, handoffs, opening and closing. Keep prop names identical between props and interactions. Use positions in metres relative to the shot staging area and keep props near the actors. Put exact spoken lines in shot.dialogue while preserving scene.dialogue as canonical screenplay dialogue. Add one original ambience or Foley cue in sound_design; never reference existing songs or copyrighted recordings. Use a few deliberate camera key positions. Match actions and dialogue to character performance. Do not invent recurring characters or locations without a story reason.
"""
    episode = make_json(system, user)
    if not isinstance(episode.get("scenes"), list) or not episode["scenes"]:
        raise ValueError("No screenplay scenes were returned.")
    episode["number"] = number
    episode["model"] = MODEL
    return episode

def save_episode(project: dict[str, Any], number: int, episode: dict[str, Any]):
    folder = project_path(project["id"]) / "episodes"
    path = folder / f"episode_{number:02d}.json"
    write_json(path, episode)
    items = project.get("episodes", [])
    summary = {"number": number, "title": episode.get("title", f"Episode {number}"), "status": "scripted",
               "file": f"episodes/{path.name}", "scene_count": len(episode.get("scenes", []))}
    found = False
    for i, item in enumerate(items):
        if int(item.get("number", 0)) == number:
            items[i] = {**item, **summary}; found = True; break
    if not found:
        items.append(summary)
    items.sort(key=lambda x: int(x.get("number", 0)))
    project["episodes"] = items
    save_project(project)
    return path

def update_job(job: dict[str, Any], status=None, progress=None, stage=None, message=None, result=None, error=None):
    # Audio callbacks, the job event loop and status polling can all touch one job.
    with JOB_LOCK:
        if status: job["status"] = status
        if progress is not None: job["progress"] = max(0, min(100, int(progress)))
        if stage: job["stage"] = stage
        if message:
            job["detail"] = str(message)[:1200]
            job.setdefault("logs", []).append({
                "at": utc(), "message": str(message)[:1200],
                "stage": job.get("stage"), "progress": job.get("progress"),
                "status": job.get("status"),
            })
            job["logs"] = job["logs"][-250:]
        if result is not None: job["result"] = result
        if error: job["error"] = str(error)[:3000]
        job["updated_at"] = utc()
        JOBS[job["id"]] = job
        write_json(STATE / "jobs" / (job["id"] + ".json"), job)


async def run_observed(job: dict[str, Any], stage: str, progress: int, label: str,
                       function, *args, wait_hint: str = "", heartbeat_seconds: int = 12, **kwargs):
    """Run blocking work without making the live job look frozen while it is waiting."""
    update_job(job, "running", progress, stage, "STARTED — " + label)
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    started = time.monotonic()
    while not task.done():
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=heartbeat_seconds)
        except asyncio.TimeoutError:
            elapsed = int(time.monotonic() - started)
            suffix = (" " + wait_hint.strip()) if wait_hint else ""
            update_job(job, "running", progress, stage,
                       f"STILL WORKING — {label} ({elapsed}s elapsed).{suffix}")
    return await task


async def render_with_live_progress(job: dict[str, Any], project: dict[str, Any],
                                    episode_path: Path, audio_manifest_path: Path,
                                    progress_base: int, progress_span: int):
    number = int(episode_path.stem.split("_")[-1])
    progress_file = project_path(project["id"]) / "renders" / f"episode_{number:02d}" / "render_progress.json"
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    progress_file.unlink(missing_ok=True)
    stage = "Animation & rendering"
    update_job(job, "running", progress_base + max(3, int(progress_span * 0.28)),
               stage, f"STEP 5/6 — Starting Blender for episode {number}. The renderer will report each shot as it completes.")
    task = asyncio.create_task(asyncio.to_thread(
        render_previs, project, episode_path, audio_manifest_path, progress_file
    ))
    last_signature = None
    last_heartbeat = time.monotonic()
    while not task.done():
        state = None
        try:
            if progress_file.is_file():
                state = json.loads(progress_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            state = None
        if isinstance(state, dict):
            total = max(1, int(state.get("total_shots") or 1))
            completed = max(0, min(total, int(state.get("completed_shots") or 0)))
            current = max(1, min(total, int(state.get("current_shot") or min(completed + 1, total))))
            signature = (state.get("status"), completed, current, state.get("location"))
            if signature != last_signature:
                fraction = 0.28 + 0.48 * (completed / total)
                percentage = progress_base + int(progress_span * fraction)
                if state.get("status") == "completed":
                    message = f"BLENDER COMPLETE — Episode {number}: rendered {total} of {total} shots across the planned scenes."
                else:
                    location = str(state.get("location") or "story location")[:100]
                    description = str(state.get("description") or "")[:180]
                    message = f"BLENDER — Episode {number}, shot {current}/{total} at {location}. {description}".strip()
                update_job(job, "running", percentage, stage, message)
                last_signature = signature
                last_heartbeat = time.monotonic()
        if time.monotonic() - last_heartbeat >= 15:
            update_job(job, "running", job.get("progress", progress_base), stage,
                       "RENDER HEARTBEAT — Blender is still rendering on Kaggle; the next shot update appears when this shot finishes.")
            last_heartbeat = time.monotonic()
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=3)
        except asyncio.TimeoutError:
            pass
    return await task

async def run_job(job: dict[str, Any]):
    try:
        project = load_project(job["project_id"])
        if job["kind"] == "series_plan":
            update_job(job, "running", 5, "Story development", "STEP 1/6 — Reading the brief, genre, format and episode requirements.")
            plan = await run_observed(
                job, "Story development", 7, "NVIDIA is developing the series premise, season arc and episode slate",
                create_series_plan, project,
                wait_hint="The model runs remotely; Kaggle CPU/GPU can remain mostly idle while the response is pending."
            )
            project["title"] = plan.get("title") or project["title"]
            project["plan"] = plan
            project["series_bible"] = plan.get("series_bible", {})
            project["characters"] = plan.get("characters", [])
            project["locations"] = plan.get("locations", [])
            project["episodes"] = [
                {"number": int(ep.get("number", i + 1)), "title": ep.get("title", f"Episode {i+1}"),
                 "status": "outlined", "logline": ep.get("logline", ""), "cliffhanger": ep.get("cliffhanger", "")}
                for i, ep in enumerate(plan.get("episodes", []))
            ]
            project["status"] = "planned"
            save_project(project)
            update_job(job, "running", 9, "Characters & worlds",
                       f"STEP 2/6 — Saved {len(project['characters'])} character profiles and {len(project['locations'])} reusable locations.")
            update_job(job, "running", 11, "Screenplay & storyboard",
                       f"STEP 3/6 — Episode slate ready: {len(plan['episodes'])} outlines saved. Preparing the next production stage.")
            update_job(job, "completed", 100, "Series plan ready", "Series bible, characters, locations and episode outlines saved.",
                       {"title": project["title"], "episode_count": len(plan["episodes"])})
        elif job["kind"] == "episode_draft":
            number = int(job["episode_number"])
            update_job(job, "running", 15, "Screenplay & storyboard", f"STEP 3/6 — Preparing the screenplay prompt for episode {number}.")
            episode = await run_observed(
                job, "Screenplay & storyboard", 15,
                f"NVIDIA is drafting episode {number}: scenes, shot descriptions, dialogue, performances and props",
                create_episode, project, number,
                wait_hint="Waiting for the remote model response. During this request, Kaggle CPU/GPU utilization can be near zero."
            )
            path = save_episode(project, number, episode)
            update_job(job, "completed", 100, "Screenplay ready",
                       f"Episode {number} saved with {len(episode['scenes'])} scenes.",
                       {"episode_number": number, "file": str(path), "scene_count": len(episode["scenes"])})
        elif job["kind"] == "previs":
            episode_path = project_path(project["id"]) / "episodes" / f"episode_{int(job['episode_number']):02d}.json"
            if not episode_path.exists():
                raise ValueError("Draft the episode screenplay first.")
            update_job(job, "running", 10, "Animation & rendering", "STEP 5/6 — Launching Blender in background mode on Kaggle.")
            result = await run_observed(
                job, "Animation & rendering", 10, "Blender is building and rendering the episode preview",
                render_previs, project, episode_path,
                wait_hint="Blender is working in the Kaggle runtime; render duration depends on shot count and CPU/GPU."
            )
            result = record_preview(project, int(job["episode_number"]), result)
            update_job(job, "completed", 100, "Previs ready", "Blender previs video assembled.", result)
        elif job["kind"] == "full_production":
            if not project.get("plan"):
                update_job(job, "running", 5, "Story development", "STEP 1/6 — Reading the brief and defining the story world.")
                plan = await run_observed(
                    job, "Story development", 7, "NVIDIA is building the series bible and episode slate",
                    create_series_plan, project,
                    wait_hint="This is a remote NVIDIA API request. Kaggle CPU/GPU may remain idle until the response arrives."
                )
                project["title"] = plan.get("title") or project["title"]
                project["plan"] = plan
                project["series_bible"] = plan.get("series_bible", {})
                project["characters"] = plan.get("characters", [])
                project["locations"] = plan.get("locations", [])
                project["episodes"] = [
                    {"number": int(ep.get("number", i + 1)), "title": ep.get("title", f"Episode {i+1}"),
                     "status": "outlined", "logline": ep.get("logline", ""), "cliffhanger": ep.get("cliffhanger", "")}
                    for i, ep in enumerate(plan.get("episodes", []))
                ]
                project["status"] = "planned"
                save_project(project)
                update_job(job, "running", 10, "Characters & worlds",
                           f"STEP 2/6 — Saved {len(project['characters'])} character designs and {len(project['locations'])} environment profiles.")
                update_job(job, "running", 11, "Screenplay & storyboard",
                           f"STEP 3/6 — Saved {len(project['episodes'])} episode outlines. Starting episode production.")
            else:
                update_job(job, "running", 9, "Story development", "STEP 1/6 — Reusing the saved series bible and season plan.")
                update_job(job, "running", 10, "Characters & worlds",
                           "STEP 2/6 — Reusing saved character profiles and locations.")
            start_number = int(job["episode_number"]) if job.get("episode_number") else 1
            end_number = start_number if job.get("episode_number") else int(project["episode_count"])
            total = max(1, end_number - start_number + 1)
            results = []
            for offset, number in enumerate(range(start_number, end_number + 1)):
                base = 12 + int(offset * 82 / total)
                span = max(5, int(82 / total))
                project = load_project(job["project_id"])
                existing = next((item for item in project.get("final_videos", [])
                                 if int(item.get("episode_number", 0)) == number
                                 and (project_path(project["id"]) / item.get("relative_path", "")).is_file()), None)
                if existing:
                    update_job(job, "running", min(94, base + span), "Checkpoint recovered",
                               f"Episode {number} already has a final render; reusing its checkpoint.")
                    results.append({"episode_number": number, "final_video": existing, "reused_checkpoint": True})
                    continue
                project, result = await produce_episode_end_to_end(project, number, job, base, span)
                results.append(result)
            project = load_project(job["project_id"])
            project["status"] = "completed"
            save_project(project)
            update_job(job, "completed", 100, "Production complete",
                       f"Finished end-to-end production for {len(results)} episode(s): screenplay, animation, voice, sound and final edit.",
                       {"project_id": project["id"], "episodes": results, "final_videos": project.get("final_videos", [])})
        elif job["kind"] == "scene_build":

            scene_id = str(job.get("scene_id") or "")
            for index, item in enumerate(project.get("scene_builds", [])):
                if item.get("scene_id") == scene_id:
                    project["scene_builds"][index] = {**item, "status": "building", "updated_at": utc()}
                    break
            save_project(project)
            update_job(job, "running", 12, "Designing 3D scene", "Starting the controlled Blender scene builder in the Kaggle workspace.")
            result = await asyncio.to_thread(render_scene_build, project, scene_id)
            scenes = project.get("scene_builds", [])
            for index, item in enumerate(scenes):
                if item.get("scene_id") == scene_id:
                    scenes[index] = {**item, **result, "status": "completed", "completed_at": utc()}
                    break
            project["scene_builds"] = scenes
            save_project(project)
            update_job(job, "completed", 100, "Scene built and rendered",
                       f"Blender built {result['asset_count']} assets with {result['component_count']} components.", result)
        else:
            raise ValueError("Unknown production job.")
    except Exception as exc:
        if job.get("kind") == "scene_build" and job.get("scene_id"):
            try:
                failed_project = load_project(job["project_id"])
                failed_scenes = failed_project.get("scene_builds", [])
                for index, item in enumerate(failed_scenes):
                    if item.get("scene_id") == job["scene_id"]:
                        failed_scenes[index] = {**item, "status": "failed", "error": str(exc)[:1000], "updated_at": utc()}
                        break
                failed_project["scene_builds"] = failed_scenes
                save_project(failed_project)
            except Exception:
                pass
        update_job(job, "failed", stage="Needs attention", error=str(exc), message=f"Job failed: {type(exc).__name__}: {exc}")

def start_job(project_id: str, kind: str, episode_number: int | None = None, scene_id: str | None = None):
    job = {"id": uuid.uuid4().hex[:12], "project_id": project_id, "kind": kind, "episode_number": episode_number,
           "scene_id": scene_id, "status": "queued", "progress": 0, "stage": "Queued", "logs": [], "created_at": utc(), "updated_at": utc()}
    update_job(job, message="Production job created.")
    JOB_EXECUTOR.submit(asyncio.run, run_job(job))
    return job

def render_previs(project: dict[str, Any], episode_path: Path, audio_manifest_path: Path | None = None,
                  progress_file: Path | None = None):
    blender, ffmpeg = shutil.which("blender"), shutil.which("ffmpeg")
    if not blender: raise RuntimeError("Blender is not installed in this Kaggle runtime.")
    if not ffmpeg: raise RuntimeError("FFmpeg is not installed in this Kaggle runtime.")
    out = project_path(project["id"]) / "renders" / f"episode_{int(episode_path.stem.split('_')[-1]):02d}"
    out.mkdir(parents=True, exist_ok=True)
    episode = json.loads(episode_path.read_text(encoding="utf-8"))
    manifest = out / "render_manifest.json"
    audio_timing = {}
    if audio_manifest_path and Path(audio_manifest_path).is_file():
        audio_timing = json.loads(Path(audio_manifest_path).read_text(encoding="utf-8"))
    write_json(manifest, {
        "episode": episode,
        "aspect_ratio": project.get("aspect_ratio", "9:16"),
        "locations": project.get("locations", []),
        "characters": project.get("characters", []),
        "audio_timing": {"shot_durations": audio_timing.get("shot_durations", [])},
    })
    script = ROOT / "blender" / "render_previs.py"
    command = [blender, "--background", "--python-exit-code", "1", "--python", str(script),
               "--", "--manifest", str(manifest), "--output", str(out)]
    if progress_file is not None:
        command.extend(["--progress-file", str(progress_file)])
    proc = subprocess.run(command, capture_output=True, text=True, timeout=3600)
    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout)[-4000:] or "Blender failed.")
    clips = sorted(out.glob("clip_*.mp4"))
    if not clips: raise RuntimeError("Blender produced no video clips.")
    concat = out / "clips.txt"
    concat.write_text("".join("file '" + p.as_posix() + "'\n" for p in clips), encoding="utf-8")
    video = out / "previs.mp4"
    merge = subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(video)],
                           capture_output=True, text=True, timeout=900)
    if merge.returncode: raise RuntimeError((merge.stderr or merge.stdout)[-3000:] or "FFmpeg failed.")
    timeline = out / "render_timeline.json"
    if not timeline.is_file():
        raise RuntimeError("Blender did not save the rendered shot timeline.")
    return {"video": str(video), "relative_path": video.relative_to(project_path(project["id"])).as_posix(),
            "size_bytes": video.stat().st_size, "clips": len(clips), "timeline_path": str(timeline)}



def record_final_video(project: dict[str, Any], number: int, result: dict[str, Any]):
    relative = Path(result["video"]).relative_to(project_path(project["id"])).as_posix()
    record = {
        "episode_number": number,
        "relative_path": relative,
        "media_url": "/api/projects/" + project["id"] + "/media/" + relative,
        "captions_url": "/api/projects/" + project["id"] + "/media/" + Path(result["captions"]).relative_to(project_path(project["id"])).as_posix(),
        "duration_seconds": result.get("duration_seconds", 0),
        "size_bytes": result.get("size_bytes", 0),
        "speech_count": result.get("speech_count", 0),
        "sound_effect_count": result.get("sound_effect_count", 0),
        "audio_warnings": result.get("audio_warnings", []),
        "created_at": utc(),
    }
    finals = [item for item in project.get("final_videos", []) if int(item.get("episode_number", 0)) != number]
    finals.append(record)
    project["final_videos"] = sorted(finals, key=lambda item: int(item.get("episode_number", 0)))
    for item in project.get("episodes", []):
        if int(item.get("number", 0)) == number:
            item["status"] = "completed"
            item["final_video_url"] = record["media_url"]
    save_project(project)
    return record


async def produce_episode_end_to_end(project: dict[str, Any], number: int, job: dict[str, Any], progress_base: int, progress_span: int):
    episode_path = project_path(project["id"]) / "episodes" / f"episode_{number:02d}.json"
    script_progress = progress_base
    if not episode_path.is_file():
        update_job(job, "running", script_progress, "Screenplay & storyboard",
                   f"STEP 3/6 — Preparing episode {number}'s story bible, cast, location and shot instructions.")
        episode = await run_observed(
            job, "Screenplay & storyboard", script_progress,
            f"NVIDIA is writing episode {number}'s complete screenplay and storyboard",
            create_episode, project, number,
            wait_hint="The request is being processed by NVIDIA remotely. Kaggle CPU/GPU can remain mostly idle while it waits."
        )
        scenes = episode.get("scenes", [])
        shot_count = sum(len(scene.get("shots", [])) for scene in scenes if isinstance(scene, dict))
        dialogue_count = sum(len(scene.get("dialogue", [])) for scene in scenes if isinstance(scene, dict))
        update_job(job, "running", progress_base + max(1, int(progress_span * 0.10)),
                   "Screenplay & storyboard",
                   f"SCREENPLAY RECEIVED — Episode {number}: {len(scenes)} scenes, {shot_count} storyboard shots and {dialogue_count} dialogue lines. Validating and saving.")
        save_episode(project, number, episode)
        project = load_project(project["id"])
        update_job(job, "running", progress_base + max(1, int(progress_span * 0.11)),
                   "Screenplay & storyboard", f"SCREENPLAY SAVED — Episode {number}'s script and shot plan are now on disk.")
    else:
        episode = json.loads(episode_path.read_text(encoding="utf-8"))
        scenes = episode.get("scenes", [])
        shot_count = sum(len(scene.get("shots", [])) for scene in scenes if isinstance(scene, dict))
        dialogue_count = sum(len(scene.get("dialogue", [])) for scene in scenes if isinstance(scene, dict))
        update_job(job, "running", progress_base + max(1, int(progress_span * 0.11)),
                   "Screenplay & storyboard",
                   f"RESUME — Found the saved screenplay for episode {number}: {len(scenes)} scenes, {shot_count} shots and {dialogue_count} dialogue lines.")

    render_dir = project_path(project["id"]) / "renders" / f"episode_{number:02d}"
    audio_dir = render_dir / "audio"
    audio_progress = progress_base + max(2, int(progress_span * 0.12))
    update_job(job, "running", audio_progress, "Voice & sound preparation",
               f"STEP 4/6 — Extracting dialogue for episode {number}, assigning voices, measuring speech and preparing captions.")
    def report_audio(message: str):
        update_job(job, "running", audio_progress, "Voice & sound preparation", str(message))
    audio_manifest = await run_observed(
        job, "Voice & sound preparation", audio_progress,
        f"Preparing dialogue, Foley, soundtrack and subtitle timings for episode {number}",
        prepare_episode_audio, project, episode, audio_dir,
        wait_hint="Voice or sound-effect providers may process requests remotely; the local CPU can be idle while waiting.",
        progress_callback=report_audio,
    )
    audio_manifest_path = audio_dir / "audio_manifest.json"
    update_job(job, "running", progress_base + max(2, int(progress_span * 0.26)),
               "Voice & sound preparation",
               f"AUDIO READY — {audio_manifest.get('speech_count', 0)} dialogue tracks, "
               f"{audio_manifest.get('sfx_count', 0)} sound effects and an original music bed prepared.")

    render_result = await render_with_live_progress(
        job, project, episode_path, audio_manifest_path, progress_base, progress_span
    )
    update_job(job, "running", progress_base + max(3, int(progress_span * 0.78)),
               "Animation & rendering",
               f"BLENDER COMPLETE — Episode {number}: {render_result.get('clips', 0)} rendered clips and the shot timeline are ready.")

    final_progress = progress_base + max(4, int(progress_span * 0.82))
    update_job(job, "running", final_progress, "Final edit & export",
               f"STEP 6/6 — FFmpeg is assembling episode {number}: shot sequence, dialogue, effects, music and subtitles.")
    final_path = render_dir / f"episode_{number:02d}_final.mp4"
    final_result = await run_observed(
        job, "Final edit & export", final_progress,
        f"FFmpeg is mastering the final MP4 for episode {number}",
        assemble_final_video,
        Path(render_result["video"]), final_path, audio_manifest_path,
        Path(render_result["timeline_path"]), project.get("aspect_ratio", "9:16"),
        wait_hint="This is local media processing on Kaggle; CPU use should rise while FFmpeg encodes and mixes."
    )
    project = load_project(project["id"])
    record_preview(project, number, render_result)
    project = load_project(project["id"])
    final_record = record_final_video(project, number, final_result)
    update_job(job, "running", progress_base + max(5, int(progress_span * 0.99)),
               "Final edit & export",
               f"EPISODE {number} VERIFIED — Final MP4, audio streams, embedded captions and SRT sidecar have been saved.")
    return project, {"episode_number": number, "final_video": final_record, "audio": audio_manifest,
                     "render": render_result}


def scene_build_folder(project_id: str, scene_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{10,16}", scene_id or ""):
        raise ValueError("Invalid scene build identifier.")
    return project_path(project_id) / "scene_studio" / scene_id

def queue_scene_build(project_id: str, raw_spec: dict[str, Any], scene_id: str | None = None):
    project = load_project(project_id)
    incoming = json.loads(json.dumps(raw_spec))
    reuse = incoming.pop("reuse_assets", []) or []
    if not isinstance(reuse, list) or len(reuse) > 20:
        raise SceneSpecError("reuse_assets must be a list with at most 20 asset IDs.")
    new_assets = incoming.get("assets", [])
    if not isinstance(new_assets, list):
        raise SceneSpecError("assets must be a list.")
    existing_names = {str(asset.get("name", "")).casefold() for asset in new_assets if isinstance(asset, dict)}
    library = project.get("asset_library", [])
    library_by_id = {item.get("asset_id"): item for item in library}
    for entry in reuse:
        if isinstance(entry, str):
            asset_id, override = entry, {}
        elif isinstance(entry, dict):
            asset_id, override = str(entry.get("asset_id", "")), entry
        else:
            raise SceneSpecError("Each reused asset must be an asset ID or object.")
        if not re.fullmatch(r"[a-f0-9]{10,16}", asset_id) or asset_id not in library_by_id:
            raise SceneSpecError("A requested reusable asset does not exist in this production.")
        stored = library_by_id[asset_id]
        asset_path = (project_path(project_id) / stored.get("spec_path", "")).resolve()
        try:
            asset_path.relative_to(project_path(project_id).resolve())
        except ValueError:
            raise SceneSpecError("Reusable asset path is invalid.") from None
        if not asset_path.is_file():
            raise SceneSpecError(f"Reusable asset file is missing: {stored.get('name', asset_id)}.")
        asset_spec = json.loads(asset_path.read_text(encoding="utf-8"))
        clone = json.loads(json.dumps(asset_spec))
        if override.get("position") is not None:
            clone["position"] = override["position"]
        if override.get("rotation") is not None:
            clone["rotation"] = override["rotation"]
        base_name = str(clone.get("name") or "Reusable asset")
        clone_name, suffix = base_name, 2
        while clone_name.casefold() in existing_names:
            clone_name = f"{base_name} copy {suffix}"
            suffix += 1
        clone["name"] = clone_name
        existing_names.add(clone_name.casefold())
        new_assets.append(clone)
    incoming["assets"] = new_assets
    spec = validate_scene_spec(incoming)
    scene_id = scene_id or uuid.uuid4().hex[:12]
    folder = scene_build_folder(project_id, scene_id)
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / "scene_spec.json", spec)

    # Newly designed assets become reusable, project-scoped library entries.
    library = project.get("asset_library", [])
    for asset in spec["assets"]:
        existing_entry = next((item for item in library if item.get("name", "").casefold() == asset["name"].casefold() and item.get("scene_id") == scene_id), None)
        if existing_entry:
            asset_rel = existing_entry["spec_path"]
            write_json(project_path(project_id) / asset_rel, asset)
            existing_entry["description"] = asset.get("description", "")
            existing_entry["updated_at"] = utc()
            continue
        asset_id = uuid.uuid4().hex[:12]
        asset_rel = f"assets/asset_library/{asset_id}.json"
        write_json(project_path(project_id) / asset_rel, asset)
        library.append({
            "asset_id": asset_id, "name": asset["name"],
            "description": asset.get("description", ""), "spec_path": asset_rel,
            "scene_id": scene_id, "created_at": utc(),
        })
    project["asset_library"] = library
    scenes = project.get("scene_builds", [])
    existing_scene = next((item for item in scenes if item.get("scene_id") == scene_id), None)
    metadata = {
        "scene_id": scene_id, "title": spec["title"], "status": "queued",
        "asset_count": len(spec["assets"]),
        "component_count": sum(len(asset["components"]) for asset in spec["assets"]),
        "created_at": existing_scene.get("created_at") if existing_scene else utc(),
        "updated_at": utc(), "preview_url": None, "blend_url": None,
    }
    if existing_scene:
        scenes = [metadata if item.get("scene_id") == scene_id else item for item in scenes]
    else:
        scenes.append(metadata)
    project["scene_builds"] = scenes
    save_project(project)
    job = start_job(project_id, "scene_build", scene_id=scene_id)
    return {"queued": True, "scene_id": scene_id, "scene_title": spec["title"], "asset_count": len(spec["assets"]), "job": job,
            "message": "The scene specification was validated and queued for Blender execution."}

def revise_scene_build(project_id: str, arguments: dict[str, Any]):
    scene_id = str(arguments.get("scene_id", ""))
    folder = scene_build_folder(project_id, scene_id)
    spec_path = folder / "scene_spec.json"
    if not spec_path.is_file():
        raise ValueError("Scene build not found in this production.")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    remove_names = arguments.get("remove_asset_names") or []
    if not isinstance(remove_names, list) or len(remove_names) > 36:
        raise SceneSpecError("remove_asset_names must be a list of asset names.")
    removed = {str(name).casefold() for name in remove_names}
    assets = [asset for asset in spec["assets"] if asset["name"].casefold() not in removed]
    replacements = arguments.get("replace_assets") or []
    additions = arguments.get("add_assets") or []
    if not isinstance(replacements, list) or not isinstance(additions, list):
        raise SceneSpecError("replace_assets and add_assets must be lists.")
    for replacement in replacements:
        if not isinstance(replacement, dict) or not replacement.get("name"):
            raise SceneSpecError("Each replacement asset must include its original name and full new specification.")
        key = str(replacement["name"]).casefold()
        index = next((i for i, item in enumerate(assets) if item["name"].casefold() == key), None)
        if index is None:
            raise SceneSpecError(f"Cannot replace missing asset: {replacement['name']}.")
        assets[index] = replacement
    assets.extend(additions)
    revised = {
        "title": arguments.get("title") or spec["title"],
        "creative_brief": ((arguments.get("creative_brief") or spec["creative_brief"])[:3200] + "\nRevision requested: " + str(arguments.get("revision_instruction", ""))[:700])[:4000],
        "environment": arguments.get("environment") or spec["environment"],
        "assets": assets,
        "camera": arguments.get("camera") or spec["camera"],
    }
    return queue_scene_build(project_id, revised, scene_id=scene_id)

def render_scene_build(project: dict[str, Any], scene_id: str):
    blender = shutil.which("blender")
    if not blender:
        raise RuntimeError("Blender is not installed in this Kaggle runtime.")
    folder = scene_build_folder(project["id"], scene_id)
    manifest = folder / "scene_spec.json"
    if not manifest.is_file():
        raise FileNotFoundError("Scene specification is missing.")
    script = ROOT / "blender" / "scene_builder.py"
    proc = subprocess.run(
        [blender, "--background", "--python-exit-code", "1", "--python", str(script), "--", "--manifest", str(manifest), "--output", str(folder)],
        capture_output=True, text=True, timeout=1800,
        cwd=str(project_path(project["id"])),
    )
    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout)[-5000:] or "Blender scene build failed.")
    report_path = folder / "scene_report.json"
    preview_path = folder / "preview.png"
    blend_path = folder / "scene.blend"
    if not report_path.is_file() or not preview_path.is_file() or not blend_path.is_file():
        raise RuntimeError("Blender did not produce the expected scene report, preview and .blend file.")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    spec = json.loads(manifest.read_text(encoding="utf-8"))
    visual_review = review_scene_preview(spec, preview_path)
    preview_rel = preview_path.relative_to(project_path(project["id"])).as_posix()
    blend_rel = blend_path.relative_to(project_path(project["id"])).as_posix()
    return {
        "scene_id": scene_id, "title": report.get("title"),
        "asset_count": report.get("asset_count", 0),
        "component_count": report.get("component_count", 0),
        "object_count": report.get("object_count", 0),
        "asset_names": report.get("asset_names", []),
        "preview_url": f"/api/projects/{project['id']}/media/{preview_rel}",
        "blend_url": f"/api/projects/{project['id']}/media/{blend_rel}",
        "preview_path": preview_rel, "blend_path": blend_rel,
        "preview_size_bytes": preview_path.stat().st_size,
        "blend_size_bytes": blend_path.stat().st_size,
        "visual_review": visual_review,
    }

def review_scene_preview(spec: dict[str, Any], preview_path: Path) -> dict[str, Any]:
    """Ask the configured vision model for an advisory review of the rendered frame."""
    if not secrets().get("nvidia_api_key"):
        return {"status": "skipped", "summary": "Vision review skipped because no NVIDIA API key is configured."}
    try:
        encoded = base64.b64encode(preview_path.read_bytes()).decode("ascii")
        prompt = (
            "Review this generated Blender scene preview against the creative brief. "
            "Only report visible evidence. Evaluate whether the requested assets are recognisable, "
            "whether any major object is missing or visibly clipped, whether scale and placement feel coherent, "
            "and whether the camera and lighting communicate the brief. Be concise and practical. "
            "Return JSON with keys summary (string), issues (array of strings), suggested_fixes (array of strings), "
            "and confidence (low, medium or high). This is an advisory visual review, not a guarantee."
        )
        user_content = [
            {"type": "text", "text": prompt + "\nCREATIVE BRIEF: " + str(spec.get("creative_brief", ""))[:2500] + "\nASSETS: " + json.dumps([a.get("name") for a in spec.get("assets", [])])},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded, "detail": "low"}},
        ]
        client = llm()
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": user_content}],
                temperature=0.15,
                response_format={"type": "json_object"},
            )
        except Exception as error:
            if "response_format" not in str(error).lower() and "json_object" not in str(error).lower():
                raise
            response = client.chat.completions.create(
                model=MODEL, messages=[{"role": "user", "content": user_content}], temperature=0.15
            )
        raw = response.choices[0].message.content or "{}"
        try:
            review = json.loads(raw)
        except json.JSONDecodeError:
            review = {"summary": raw[:1200], "issues": [], "suggested_fixes": [], "confidence": "low"}
        if not isinstance(review, dict):
            return {"status": "unavailable", "summary": "Vision model returned an unsupported review format."}
        issues = review.get("issues", []) if isinstance(review.get("issues", []), list) else []
        fixes = review.get("suggested_fixes", []) if isinstance(review.get("suggested_fixes", []), list) else []
        return {
            "status": "completed",
            "summary": str(review.get("summary", ""))[:1600],
            "issues": [str(x)[:300] for x in issues[:8]],
            "suggested_fixes": [str(x)[:300] for x in fixes[:8]],
            "confidence": str(review.get("confidence", "low"))[:20],
        }
    except Exception as exc:
        return {"status": "unavailable", "summary": "Vision review could not run: " + str(exc)[:350]}

def inspect_scene_build(project_id: str, scene_id: str):
    folder = scene_build_folder(project_id, scene_id)
    spec_path = folder / "scene_spec.json"
    if not spec_path.is_file():
        raise ValueError("Scene build not found in this production.")
    project = load_project(project_id)
    metadata = next((item for item in project.get("scene_builds", []) if item.get("scene_id") == scene_id), None)
    if metadata is None:
        raise ValueError("Scene build metadata not found in this production.")
    return {"scene": metadata, "specification": json.loads(spec_path.read_text(encoding="utf-8"))}

def scene_workspace(project_id: str):
    project = load_project(project_id)
    return {
        "scenes": project.get("scene_builds", []),
        "asset_library": [{key: item.get(key) for key in ("asset_id", "name", "description", "scene_id", "created_at")} for item in project.get("asset_library", [])],
    }

def record_preview(project: dict[str, Any], number: int, result: dict[str, Any]):
    previews = project.get("previews", [])
    preview = {
        "episode_number": number,
        "media_url": "/api/projects/" + project["id"] + "/media/" + result["relative_path"],
        "relative_path": result["relative_path"],
        "size_bytes": result["size_bytes"],
        "clips": result["clips"],
        "created_at": utc(),
    }
    previews = [item for item in previews if int(item.get("episode_number", 0)) != number]
    previews.append(preview)
    project["previews"] = sorted(previews, key=lambda x: int(x.get("episode_number", 0)))
    save_project(project)
    result["media_url"] = preview["media_url"]
    return result

def engine_status():
    try:
        import torch
        gpu = {"available": torch.cuda.is_available(), "name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    except Exception:
        gpu = {"available": False, "name": None}
    return {"gpu": gpu, "blender": shutil.which("blender"), "ffmpeg": shutil.which("ffmpeg"),
            "piper": shutil.which("piper"), "espeak": shutil.which("espeak-ng") or shutil.which("espeak")}

def trend_items(geo="KE"):
    url = "https://trends.google.com/trending/rss?geo=" + re.sub("[^A-Z]", "", (geo or "KE").upper())[:2]
    req = __import__("urllib.request", fromlist=["Request"]).Request(url, headers={"User-Agent": "AI-Video-Producer/0.1"})
    with __import__("urllib.request", fromlist=["urlopen"]).urlopen(req, timeout=15) as response:
        root = ET.fromstring(response.read(1500000))
    items = []
    for item in root.findall(".//item")[:15]:
        title = item.findtext("title", "").strip()
        if title:
            items.append({"title": title, "url": item.findtext("link", ""), "published": item.findtext("pubDate", ""), "source": "Google Trends"})
    return items

class ProjectCreate(BaseModel):
    title: str = Field(default="Untitled production", max_length=120)
    mode: str = Field(default="story", pattern="^(story|idea)$")
    story: str = Field(min_length=1, max_length=12000)
    genre: str = Field(default="Drama", max_length=80)
    visual_style: str = Field(default="Stylized cinematic 3D", max_length=120)
    language: str = Field(default="English", max_length=40)
    episode_count: int = Field(default=3, ge=1, le=30)
    target_minutes: int = Field(default=2, ge=1, le=20)
    aspect_ratio: str = Field(default="9:16", pattern="^(9:16|16:9|1:1)$")

class ChatRequest(BaseModel):
    project_id: str | None = None
    message: str = Field(min_length=1, max_length=8000)
    history: list[dict[str, str]] = Field(default_factory=list)

AGENT_TOOL_DEFINITIONS = [
    {"type": "function", "function": {"name": "inspect_current_production",
      "description": "Read the current production bible, episode outlines, cast, locations and progress.",
      "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "plan_series",
      "description": "Queue the AI showrunner to build the series bible, characters, locations and episode outlines.",
      "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "draft_episode_screenplay",
      "description": "Queue the full screenplay and storyboard shot list for one outlined episode.",
      "parameters": {"type": "object", "properties": {"episode_number": {"type": "integer", "minimum": 1, "maximum": 30}}, "required": ["episode_number"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "render_episode_previs",
      "description": "Queue Blender to render a low-poly animated previs for an episode that has a screenplay.",
      "parameters": {"type": "object", "properties": {"episode_number": {"type": "integer", "minimum": 1, "maximum": 30}}, "required": ["episode_number"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "produce_episode",
      "description": "Run end-to-end production from the brief through screenplay, rig animation, props and interactions, dialogue voice, Foley, original underscore, captions, final MP4 mastering and project checkpoints. Omit episode_number to produce the full selected slate.",
      "parameters": {"type": "object", "properties": {"episode_number": {"type": "integer", "minimum": 1, "maximum": 30}}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "inspect_scene_workspace",
      "description": "Inspect custom scene builds and reusable assets for the current production.",
      "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "inspect_scene_build",
      "description": "Read a full saved scene specification and its build/visual-review result. Use before revising.",
      "parameters": {"type": "object", "properties": {"scene_id": {"type": "string"}}, "required": ["scene_id"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "build_scene",
      "description": "Design new props or a complete 3D scene. Use supported primitive components or bounded custom meshes, assign materials and transforms, then queue the trusted Blender builder. Never generate or execute Python or shell code. You may reuse asset IDs from inspect_scene_workspace.",
      "parameters": {
        "type": "object",
        "properties": {
          "title": {"type": "string"},
          "creative_brief": {"type": "string"},
          "environment": {
            "type": "object",
            "properties": {
              "name": {"type": "string"},
              "environment_type": {"type": "string", "enum": ["home", "gym", "shop", "school", "office", "medical", "street", "warehouse", "interior"]},
              "description": {"type": "string"},
              "lighting_mood": {"type": "string"},
              "reusable_elements": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["name", "environment_type", "description", "lighting_mood"],
            "additionalProperties": False
          },
          "assets": {
            "type": "array", "minItems": 1, "maxItems": 36,
            "items": {
              "type": "object",
              "properties": {
                "name": {"type": "string"},
                "description": {"type": "string"},
                "position": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                "rotation": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                "components": {
                  "type": "array", "minItems": 1, "maxItems": 40,
                  "items": {
                    "type": "object",
                    "properties": {
                      "name": {"type": "string"},
                      "primitive": {"type": "string", "enum": ["cube", "sphere", "cylinder", "cone", "torus", "plane", "text", "mesh"]},
                      "position": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                      "rotation": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                      "scale": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                      "dimensions": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                      "radius": {"type": "number"},
                      "depth": {"type": "number"},
                      "minor_radius": {"type": "number"},
                      "bevel": {"type": "number"},
                      "body": {"type": "string"},
                      "font_size": {"type": "number"},
                      "material": {"type": "object"},
                      "vertices": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                      "faces": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}
                    },
                    "required": ["name", "primitive"],
                    "additionalProperties": False
                  }
                }
              },
              "required": ["name", "components"],
              "additionalProperties": False
            }
          },
          "camera": {"type": "object"},
          "reuse_assets": {"type": "array", "items": {"type": "string"}}
        },
        "required": ["title", "creative_brief", "environment", "assets"],
        "additionalProperties": False
      }
    }},
    {"type": "function", "function": {"name": "revise_scene",
      "description": "Revise an existing custom scene by adding, replacing or removing assets, or changing the environment or camera. Inspect the scene first.",
      "parameters": {
        "type": "object",
        "properties": {
          "scene_id": {"type": "string"},
          "revision_instruction": {"type": "string"},
          "title": {"type": "string"},
          "creative_brief": {"type": "string"},
          "environment": {"type": "object"},
          "camera": {"type": "object"},
          "replace_assets": {"type": "array", "items": {"type": "object"}},
          "add_assets": {"type": "array", "items": {"type": "object"}},
          "remove_asset_names": {"type": "array", "items": {"type": "string"}}
        },
        "required": ["scene_id", "revision_instruction"],
        "additionalProperties": False
      }
    }},
    {"type": "function", "function": {"name": "get_job_status",
      "description": "Read the progress and latest messages for a production job.",
      "parameters": {"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"], "additionalProperties": False}}},
]

mcp_server = MCPServer("AI Video Producer Studio", version="0.2.0")

@mcp_server.tool()
def mcp_runtime_status() -> str:
    """Return Kaggle GPU, Blender and FFmpeg availability."""
    return json.dumps(engine_status(), ensure_ascii=False)

@mcp_server.tool()
def mcp_list_productions() -> str:
    """List saved production projects."""
    return json.dumps(list_projects(), ensure_ascii=False)

@mcp_server.tool()
def mcp_inspect_production(project_id: str) -> str:
    """Read one production's brief, series bible, cast, locations and episode status."""
    return json.dumps(load_project(project_id), ensure_ascii=False)

@mcp_server.tool()
def mcp_plan_series(project_id: str) -> str:
    """Generate and save a series bible and episode outlines for a production."""
    project = load_project(project_id)
    plan = create_series_plan(project)
    project["title"] = plan.get("title") or project["title"]
    project["plan"] = plan
    project["series_bible"] = plan.get("series_bible", {})
    project["characters"] = plan.get("characters", [])
    project["locations"] = plan.get("locations", [])
    project["episodes"] = [
        {"number": int(ep.get("number", i + 1)), "title": ep.get("title", f"Episode {i+1}"),
         "status": "outlined", "logline": ep.get("logline", ""), "cliffhanger": ep.get("cliffhanger", "")}
        for i, ep in enumerate(plan.get("episodes", []))
    ]
    project["status"] = "planned"
    save_project(project)
    return json.dumps({"status": "planned", "project_id": project_id, "episode_count": len(project["episodes"])})

@mcp_server.tool()
def mcp_draft_episode_screenplay(project_id: str, episode_number: int) -> str:
    """Write and save one episode's screenplay, dialogue and storyboard."""
    if not 1 <= episode_number <= 30:
        raise ValueError("Episode number must be between 1 and 30.")
    project = load_project(project_id)
    screenplay = create_episode(project, episode_number)
    path = save_episode(project, episode_number, screenplay)
    return json.dumps({"status": "scripted", "episode_number": episode_number,
                       "scene_count": len(screenplay.get("scenes", [])),
                       "file": str(path.relative_to(project_path(project_id)))})

@mcp_server.tool()
def mcp_render_episode_previs(project_id: str, episode_number: int) -> str:
    """Render and save a low-poly Blender previs for a scripted episode."""
    project = load_project(project_id)
    episode_path = project_path(project_id) / "episodes" / f"episode_{episode_number:02d}.json"
    if not episode_path.exists():
        raise ValueError("Draft the episode screenplay first.")
    result = render_previs(project, episode_path)
    result = record_preview(project, episode_number, result)
    return json.dumps({"status": "rendered", **result}, ensure_ascii=False)

@mcp_server.tool()
def mcp_produce_episodes(project_id: str, episode_number: int | None = None) -> str:
    """Queue end-to-end production for one episode or the entire selected project slate."""
    project = load_project(project_id)
    if episode_number is not None and not 1 <= episode_number <= int(project["episode_count"]):
        raise ValueError("Episode number is outside this production's episode range.")
    job = start_job(project_id, "full_production", episode_number)
    return json.dumps({"queued": True, "job": job}, ensure_ascii=False)

@mcp_server.tool()
def mcp_read_episode_screenplay(project_id: str, episode_number: int) -> str:
    """Read the saved screenplay and shot breakdown for one episode."""
    path = project_path(project_id) / "episodes" / f"episode_{episode_number:02d}.json"
    if not path.exists():
        raise FileNotFoundError("Episode screenplay not found.")
    return path.read_text(encoding="utf-8")

@mcp_server.tool()
def mcp_list_production_skills() -> str:
    """List available production department skill instructions."""
    skills = []
    for path in sorted((ROOT / "skills").glob("*/SKILL.md")):
        skills.append({"name": path.parent.name, "instructions": path.read_text(encoding="utf-8")})
    return json.dumps(skills, ensure_ascii=False)

@mcp_server.tool()
def mcp_inspect_scene_workspace(project_id: str) -> str:
    """List custom scene builds and reusable 3D assets for one production."""
    return json.dumps(scene_workspace(project_id), ensure_ascii=False)

@mcp_server.tool()
def mcp_inspect_scene_build(project_id: str, scene_id: str) -> str:
    """Read a scene specification, build result and advisory visual review."""
    return json.dumps(inspect_scene_build(project_id, scene_id), ensure_ascii=False)

@mcp_server.tool()
def mcp_build_scene(project_id: str, scene_spec: dict[str, Any]) -> str:
    """Validate a declarative 3D scene specification and queue the Kaggle Blender builder."""
    return json.dumps(queue_scene_build(project_id, scene_spec), ensure_ascii=False)

@mcp_server.tool()
def mcp_revise_scene(project_id: str, revision: dict[str, Any]) -> str:
    """Revise, validate and queue an existing custom scene build."""
    return json.dumps(revise_scene_build(project_id, revision), ensure_ascii=False)

class WorkspacePasswordGate(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        password = os.getenv("VIDEO_PRODUCER_PASSWORD", "")
        if not password:
            return await call_next(request)
        expected = "Basic " + base64.b64encode(("producer:" + password).encode("utf-8")).decode("ascii")
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied, expected):
            return Response(
                "Workspace login required.",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="AI Video Producer Studio"'},
            )
        return await call_next(request)

@asynccontextmanager
async def app_lifespan(application):
    async with mcp_server.session_manager.run():
        yield

allowed_host = os.getenv("VIDEO_PRODUCER_ALLOWED_HOST", "").strip()
if allowed_host:
    mcp_transport_security = TransportSecuritySettings(allowed_hosts=[allowed_host, allowed_host + ":*"])
else:
    mcp_transport_security = TransportSecuritySettings(allowed_hosts=["localhost:*", "127.0.0.1:*"])

app = FastAPI(title="AI Video Producer Studio", version="0.2.0", lifespan=app_lifespan)
app.add_middleware(WorkspacePasswordGate)
STATIC = ROOT / "app" / "static"
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")

@app.get("/api/health")
def health():
    return {"ok": True, "service": "AI Video Producer Studio", "engines": engine_status()}

@app.get("/api/settings")
def settings():
    s = secrets()
    return {"model": MODEL, "base_url": BASE_URL, "has_nvidia_key": bool(s["nvidia_api_key"]),
            "has_elevenlabs_key": bool(s.get("elevenlabs_api_key") or os.getenv("ELEVENLABS_API_KEY")),
            "voice_engine": "ElevenLabs" if (s.get("elevenlabs_api_key") or os.getenv("ELEVENLABS_API_KEY")) else "eSpeak offline fallback"}

@app.get("/api/models")
def models():
    try:
        return {"models": sorted({m.id for m in llm().models.list().data}), "source": "NVIDIA API"}
    except Exception as exc:
        return {"models": [MODEL], "warning": str(exc)[:250]}

@app.get("/api/projects")
def projects():
    return list_projects()

@app.post("/api/projects")
def new_project(data: ProjectCreate):
    ensure_dirs()
    item = data.model_dump()
    project_id = uuid.uuid4().hex[:12]
    project = {**item, "id": project_id, "created_at": utc(), "updated_at": utc(), "status": "draft",
               "plan": None, "series_bible": None, "characters": [], "locations": [], "episodes": [], "assets": [],
               "scene_builds": [], "asset_library": [], "final_videos": [], "checkpoints": {}}
    folder = project_path(project_id)
    (folder / "episodes").mkdir(parents=True, exist_ok=True)
    (folder / "assets").mkdir(parents=True, exist_ok=True)
    save_project(project)
    return project

@app.get("/api/projects/{project_id}/scene-studio/{scene_id}")
def project_scene_detail(project_id: str, scene_id: str):
    try:
        return inspect_scene_build(project_id, scene_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Scene build not found.")

@app.get("/api/projects/{project_id}/scene-studio")
def project_scene_studio(project_id: str):
    try:
        return scene_workspace(project_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Project not found.")

@app.get("/api/projects/{project_id}")
def project_detail(project_id: str):
    try: return load_project(project_id)
    except (FileNotFoundError, ValueError): raise HTTPException(404, "Project not found.")

@app.post("/api/projects/{project_id}/produce")
def produce_all(project_id: str):
    try:
        load_project(project_id)
        return start_job(project_id, "full_production")
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Project not found.")

@app.post("/api/projects/{project_id}/episodes/{number}/produce")
def produce_one(project_id: str, number: int):
    if not 1 <= number <= 30:
        raise HTTPException(422, "Episode number must be 1–30.")
    try:
        load_project(project_id)
        return start_job(project_id, "full_production", number)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Project not found.")

@app.post("/api/projects/{project_id}/plan")
def plan(project_id: str):
    try:
        load_project(project_id)
        return start_job(project_id, "series_plan")
    except (FileNotFoundError, ValueError): raise HTTPException(404, "Project not found.")

@app.post("/api/projects/{project_id}/episodes/{number}/draft")
def draft(project_id: str, number: int):
    if not 1 <= number <= 30: raise HTTPException(422, "Episode number must be 1–30.")
    try:
        load_project(project_id)
        return start_job(project_id, "episode_draft", number)
    except (FileNotFoundError, ValueError): raise HTTPException(404, "Project not found.")

@app.post("/api/projects/{project_id}/episodes/{number}/previs")
def previs(project_id: str, number: int):
    try:
        project = load_project(project_id)
        episode_path = project_path(project_id) / "episodes" / f"episode_{number:02d}.json"
        if not episode_path.exists(): raise HTTPException(404, "Draft the episode screenplay first.")
        return start_job(project_id, "previs", number)
    except (FileNotFoundError, ValueError): raise HTTPException(404, "Project not found.")

@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        path = STATE / "jobs" / (job_id + ".json")
        if path.exists():
            try: job = json.loads(path.read_text(encoding="utf-8"))
            except Exception: job = None
    if not job: raise HTTPException(404, "Job not found.")
    return job

@app.get("/api/projects/{project_id}/episodes/{number}")
def get_episode(project_id: str, number: int):
    try:
        path = project_path(project_id) / "episodes" / f"episode_{number:02d}.json"
        if not path.exists(): raise HTTPException(404, "Episode screenplay not found.")
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError: raise HTTPException(404, "Project not found.")

@app.get("/api/projects/{project_id}/exports")
def exports(project_id: str):
    try:
        root = project_path(project_id)
        return {"renders": [{"name": p.name, "path": str(p), "size_bytes": p.stat().st_size} for p in root.glob("renders/**/*.mp4")]}
    except ValueError: raise HTTPException(404, "Project not found.")

@app.get("/api/projects/{project_id}/media/{relative_path:path}")
def project_media(project_id: str, relative_path: str):
    try:
        root = project_path(project_id).resolve()
        candidate = (root / relative_path).resolve()
        candidate.relative_to(root)
        allowed = {".mp4", ".png", ".jpg", ".jpeg", ".wav", ".mp3", ".srt", ".vtt", ".blend"}
        if not candidate.is_file() or candidate.suffix.lower() not in allowed:
            raise HTTPException(404, "Media file not found.")
        return FileResponse(candidate)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Media file not found.")

@app.get("/api/projects/{project_id}/download")
def download_project(project_id: str):
    try:
        root = project_path(project_id).resolve()
        if not root.is_dir():
            raise HTTPException(404, "Project not found.")
        archive_path = EXPORTS / (project_id + ".zip")
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        included = {".json", ".mp4", ".wav", ".mp3", ".srt", ".vtt", ".png", ".jpg", ".jpeg", ".blend", ".txt"}
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
            for path in root.rglob("*"):
                if not path.is_file() or path.is_symlink():
                    continue
                relative = path.relative_to(root)
                if any(part.startswith("shot_") for part in relative.parts):
                    continue
                if path.suffix.lower() in included:
                    archive.write(path, relative.as_posix())
        return FileResponse(archive_path, filename=project_id + "-production.zip", media_type="application/zip")
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Project not found.")

@app.get("/api/trends")
def trends(geo: str = "KE"):
    try:
        return {"items": trend_items(geo), "geo": geo.upper(), "note": "Trend signals are inspiration, not proof of social-media virality."}
    except Exception as exc: raise HTTPException(502, "Trend source unavailable: " + str(exc)[:250])

def execute_agent_tool(name: str, arguments: dict[str, Any], project_id: str) -> dict[str, Any]:
    project = load_project(project_id)
    if name == "inspect_current_production":
        return {
            "project_id": project_id, "title": project["title"], "status": project.get("status"),
            "episode_count": project["episode_count"], "series_bible": project.get("series_bible"),
            "characters": project.get("characters", []), "locations": project.get("locations", []),
            "episodes": project.get("episodes", []), "previews": project.get("previews", []),
        }
    if name == "plan_series":
        job = start_job(project_id, "series_plan")
        return {"queued": True, "job": job, "message": "Series planning has been queued."}
    if name == "draft_episode_screenplay":
        number = int(arguments.get("episode_number", 0))
        if not 1 <= number <= project["episode_count"]:
            raise ValueError("Episode number is outside this production's episode range.")
        job = start_job(project_id, "episode_draft", number)
        return {"queued": True, "job": job, "message": f"Episode {number} screenplay has been queued."}
    if name == "render_episode_previs":
        number = int(arguments.get("episode_number", 0))
        if not 1 <= number <= project["episode_count"]:
            raise ValueError("Episode number is outside this production's episode range.")
        episode_path = project_path(project_id) / "episodes" / f"episode_{number:02d}.json"
        if not episode_path.exists():
            raise ValueError("Draft the episode screenplay before rendering its previs.")
        job = start_job(project_id, "previs", number)
        return {"queued": True, "job": job, "message": f"Blender previs for episode {number} has been queued."}
    if name == "produce_episode":
        number = arguments.get("episode_number")
        if number is not None and not 1 <= int(number) <= project["episode_count"]:
            raise ValueError("Episode number is outside this production's episode range.")
        job = start_job(project_id, "full_production", int(number) if number is not None else None)
        return {"queued": True, "job": job, "message": "End-to-end production has been queued. The job will checkpoint each finished episode."}
    if name == "inspect_scene_workspace":
        return scene_workspace(project_id)
    if name == "inspect_scene_build":
        return inspect_scene_build(project_id, str(arguments.get("scene_id", "")))
    if name == "build_scene":
        payload = {key: arguments.get(key) for key in ("title", "creative_brief", "environment", "assets", "camera", "reuse_assets")}
        return queue_scene_build(project_id, payload)
    if name == "revise_scene":
        return revise_scene_build(project_id, arguments)
    if name == "get_job_status":
        job_id = str(arguments.get("job_id", ""))
        job = JOBS.get(job_id)
        if not job:
            path = STATE / "jobs" / (job_id + ".json")
            if path.exists():
                job = json.loads(path.read_text(encoding="utf-8"))
        if not job or job.get("project_id") != project_id:
            raise ValueError("Job not found for the current production.")
        return job
    raise ValueError("Unknown or unavailable producer tool: " + name)

@app.post("/api/chat")
async def chat(data: ChatRequest):
    try:
        context = ""
        project = None
        if data.project_id:
            project = load_project(data.project_id)
            context = (
                "\nCURRENT PRODUCTION ID: " + data.project_id +
                "\nCurrent production: " + project["title"] + "; genre: " + project["genre"] +
                "; episodes: " + str(project["episode_count"]) + ".\nBrief: " + project["story"][:4000]
            )
            if project.get("plan"):
                context += "\nSeries bible: " + json.dumps(project["plan"].get("series_bible", {}), ensure_ascii=False)[:3000]
            context += "\nCast profiles: " + json.dumps(project.get("characters", []), ensure_ascii=False)[:2600]
            context += "\nApproved locations: " + json.dumps(project.get("locations", []), ensure_ascii=False)[:2600]
            context += "\nScene Studio assets: " + json.dumps(scene_workspace(data.project_id), ensure_ascii=False)[:3500]
        system = (
            "You are Video Producer, an experienced AI showrunner and production coordinator. "
            "You have a controlled creative execution workspace on Kaggle. When the user gives a creative brief and asks to make or produce a video, call produce_episode with no episode_number to run the full selected slate; do not stop at a series plan or previs unless the user explicitly asks only for planning. Use its tools when the user asks to create or modify 3D props, furniture, vehicles, custom objects, environments or complete scenes. Design new story-specific assets rather than limiting yourself to the built-in environment presets. Inspect the scene workspace before reusing or revising prior assets. Build custom assets from the supported primitives or bounded custom meshes, assign materials, compose them into a scene and request a Blender render. The build_scene tool queues execution; never say a scene is finished until its job reports completed. Inspect a saved scene with inspect_scene_build before reusing or revising its assets; then use revise_scene with named replacement/addition/removal specifications. Model-generated Python, shell commands, file paths and arbitrary scripts are not accepted. The execution API deliberately exposes safe declarative geometry operations only. Never claim a task is complete merely because it was queued. Explain the returned job state. The episode previs renderer supports lightweight rigged characters; the Scene Studio supports custom Blender assets and still renders. The full production engine runs one episode or the selected episode slate from a brief: screenplay, timed character animation, prop interactions, ElevenLabs dialogue when configured (eSpeak fallback), optional ElevenLabs SFX v3, original procedural underscore, captions, FFmpeg mastering and resumable checkpoints. The rigs remain stylised rigid-part animation rather than high-end deformation or phoneme-perfect lip-sync; social publishing is disabled."
            + "\n" + skill("asset_builder") + "\n" + skill("environment_designer") + context
        )
        messages = [{"role": "system", "content": system}]
        for item in data.history[-10:]:
            if item.get("role") in ("user", "assistant"):
                messages.append({"role": item["role"], "content": item.get("content", "")[:3000]})
        messages.append({"role": "user", "content": data.message})
        client = llm()
        jobs_started = []
        for _ in range(4):
            params = {"model": MODEL, "messages": messages, "temperature": 0.45}
            if project:
                params["tools"] = AGENT_TOOL_DEFINITIONS
                params["tool_choice"] = "auto"
            response = await asyncio.to_thread(lambda: client.chat.completions.create(**params))
            assistant_message = response.choices[0].message
            if not assistant_message.tool_calls:
                return {"reply": (assistant_message.content or "").strip(), "jobs": jobs_started}
            messages.append(assistant_message.model_dump(exclude_none=True))
            for call in assistant_message.tool_calls:
                try:
                    arguments = json.loads(call.function.arguments or "{}")
                    result = execute_agent_tool(call.function.name, arguments, data.project_id)
                    if result.get("queued") and result.get("job"):
                        jobs_started.append(result["job"])
                except Exception as tool_error:
                    result = {"error": str(tool_error)}
                messages.append({
                    "role": "tool", "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })
        messages.append({"role": "system", "content": "Stop calling tools and summarise current outcomes and job IDs."})
        response = await asyncio.to_thread(lambda: client.chat.completions.create(
            model=MODEL, messages=messages, temperature=0.35
        ))
        return {"reply": (response.choices[0].message.content or "").strip(), "jobs": jobs_started}
    except Exception as exc:
        raise HTTPException(502, "Producer request failed: " + str(exc)[:450])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))

# Mount MCP after the REST and UI routes so it cannot shadow them.
mcp_http_app = mcp_server.streamable_http_app(
    streamable_http_path="/",
    transport_security=mcp_transport_security,
)
app.mount("/mcp", mcp_http_app)