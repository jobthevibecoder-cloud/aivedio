from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
import re
import shutil
import stat
import subprocess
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

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.getenv("VIDEO_PRODUCER_HOME", "/kaggle/working/.video_producer" if Path("/kaggle/working").exists() else str(Path.home() / ".video_producer")))
PROJECTS = HOME / "projects"
STATE = HOME / "state"
EXPORTS = HOME / "exports"
SECRETS = HOME / "secrets.json"
MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
JOBS: dict[str, dict[str, Any]] = {}

def ensure_dirs():
    for path in (HOME, PROJECTS, STATE, EXPORTS):
        path.mkdir(parents=True, exist_ok=True)

def secrets():
    data = {"nvidia_api_key": os.getenv("NVIDIA_API_KEY", ""), "ngrok_authtoken": os.getenv("NGROK_AUTHTOKEN", "")}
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
 "characters":[{{"name":"...","role":"...","age_range":"...","visual_description":"...","personality":"...","motivation":"...","voice_notes":"...","continuity_rules":["..."]}}],
 "locations":[{{"name":"...","description":"...","lighting_mood":"...","reusable_elements":["..."]}}],
 "episodes":[{{"number":1,"title":"...","logline":"...","summary":"...","key_beats":["..."],"cliffhanger":"..."}}]
}}
Return exactly {project['episode_count']} episodes. Preserve names and character designs. Each episode must advance the overall season arc. Do not copy existing films, shows or protected characters.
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
     "visual_description":"...","character_action":"...","duration_seconds":3,"mood":"..."}}]
 }}],
 "continuity_notes":["..."]
}}
Create enough material for the target duration. Include 2-5 shots per scene. Do not invent new recurring characters or locations without a story reason.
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
    if status: job["status"] = status
    if progress is not None: job["progress"] = max(0, min(100, int(progress)))
    if stage: job["stage"] = stage
    if message:
        job.setdefault("logs", []).append({"at": utc(), "message": message})
        job["logs"] = job["logs"][-80:]
    if result is not None: job["result"] = result
    if error: job["error"] = error
    job["updated_at"] = utc()
    JOBS[job["id"]] = job
    write_json(STATE / "jobs" / (job["id"] + ".json"), job)

async def run_job(job: dict[str, Any]):
    try:
        project = load_project(job["project_id"])
        if job["kind"] == "series_plan":
            update_job(job, "running", 8, "Story development", "Reading the brief and building the series bible.")
            plan = await asyncio.to_thread(create_series_plan, project)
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
            update_job(job, "completed", 100, "Series plan ready", "Series bible, characters, locations and episode outlines saved.",
                       {"title": project["title"], "episode_count": len(plan["episodes"])})
        elif job["kind"] == "episode_draft":
            number = int(job["episode_number"])
            update_job(job, "running", 15, "Screenwriting", f"Writing episode {number} screenplay and storyboard.")
            episode = await asyncio.to_thread(create_episode, project, number)
            path = save_episode(project, number, episode)
            update_job(job, "completed", 100, "Screenplay ready",
                       f"Episode {number} saved with {len(episode['scenes'])} scenes.",
                       {"episode_number": number, "file": str(path), "scene_count": len(episode["scenes"])})
        elif job["kind"] == "previs":
            episode_path = project_path(project["id"]) / "episodes" / f"episode_{int(job['episode_number']):02d}.json"
            if not episode_path.exists():
                raise ValueError("Draft the episode screenplay first.")
            update_job(job, "running", 10, "Starting Blender", "Launching Blender in background mode on Kaggle.")
            result = await asyncio.to_thread(render_previs, project, episode_path)
            update_job(job, "completed", 100, "Previs ready", "Blender previs video assembled.", result)
        else:
            raise ValueError("Unknown production job.")
    except Exception as exc:
        update_job(job, "failed", stage="Needs attention", error=str(exc), message=f"Job failed: {type(exc).__name__}: {exc}")

def start_job(project_id: str, kind: str, episode_number: int | None = None):
    job = {"id": uuid.uuid4().hex[:12], "project_id": project_id, "kind": kind, "episode_number": episode_number,
           "status": "queued", "progress": 0, "stage": "Queued", "logs": [], "created_at": utc(), "updated_at": utc()}
    update_job(job, message="Production job created.")
    asyncio.create_task(run_job(job))
    return job

def render_previs(project: dict[str, Any], episode_path: Path):
    blender, ffmpeg = shutil.which("blender"), shutil.which("ffmpeg")
    if not blender: raise RuntimeError("Blender is not installed in this Kaggle runtime.")
    if not ffmpeg: raise RuntimeError("FFmpeg is not installed in this Kaggle runtime.")
    out = project_path(project["id"]) / "renders" / f"episode_{int(episode_path.stem.split('_')[-1]):02d}"
    out.mkdir(parents=True, exist_ok=True)
    episode = json.loads(episode_path.read_text(encoding="utf-8"))
    manifest = out / "render_manifest.json"
    write_json(manifest, {"episode": episode, "aspect_ratio": project.get("aspect_ratio", "9:16")})
    script = ROOT / "blender" / "render_previs.py"
    proc = subprocess.run([blender, "--background", "--python", str(script), "--", "--manifest", str(manifest), "--output", str(out)],
                          capture_output=True, text=True, timeout=3600)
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
    return {"video": str(video), "size_bytes": video.stat().st_size, "clips": len(clips)}

def engine_status():
    try:
        import torch
        gpu = {"available": torch.cuda.is_available(), "name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    except Exception:
        gpu = {"available": False, "name": None}
    return {"gpu": gpu, "blender": shutil.which("blender"), "ffmpeg": shutil.which("ffmpeg"),
            "piper": shutil.which("piper")}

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

app = FastAPI(title="AI Video Producer Studio", version="0.1.1")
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
    return {"model": MODEL, "base_url": BASE_URL, "has_nvidia_key": bool(s["nvidia_api_key"])}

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
               "plan": None, "series_bible": None, "characters": [], "locations": [], "episodes": [], "assets": [], "checkpoints": {}}
    folder = project_path(project_id)
    (folder / "episodes").mkdir(parents=True, exist_ok=True)
    (folder / "assets").mkdir(parents=True, exist_ok=True)
    save_project(project)
    return project

@app.get("/api/projects/{project_id}")
def project_detail(project_id: str):
    try: return load_project(project_id)
    except (FileNotFoundError, ValueError): raise HTTPException(404, "Project not found.")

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

@app.get("/api/trends")
def trends(geo: str = "KE"):
    try:
        return {"items": trend_items(geo), "geo": geo.upper(), "note": "Trend signals are inspiration, not proof of social-media virality."}
    except Exception as exc: raise HTTPException(502, "Trend source unavailable: " + str(exc)[:250])

@app.post("/api/chat")
def chat(data: ChatRequest):
    try:
        context = ""
        if data.project_id:
            project = load_project(data.project_id)
            context = "\nCurrent production: " + project["title"] + "; genre: " + project["genre"] + "; episodes: " + str(project["episode_count"]) + ".\nBrief: " + project["story"][:4000]
            if project.get("plan"): context += "\nSeries bible: " + json.dumps(project["plan"].get("series_bible", {}), ensure_ascii=False)[:3000]
        messages = [{"role": "system", "content": "You are Video Producer, an experienced AI showrunner and production coordinator. Give specific cinematic guidance. Do not claim that a job, render, upload or post happened unless the backend reports it. Use the dedicated Plan Series, Draft Episode and Render Previs controls to execute production stages." + context}]
        for m in data.history[-10:]:
            if m.get("role") in ("user", "assistant"): messages.append({"role": m["role"], "content": m.get("content", "")[:3000]})
        messages.append({"role": "user", "content": data.message})
        response = llm().chat.completions.create(model=MODEL, messages=messages, temperature=0.55)
        return {"reply": (response.choices[0].message.content or "").strip()}
    except Exception as exc: raise HTTPException(502, "Producer request failed: " + str(exc)[:450])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
