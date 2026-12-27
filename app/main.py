from __future__ import annotations

import asyncio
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
     "visual_description":"...","character_action":"...","performances":[{{"character":"...","action":"idle|talk|walk|sit|point|reach|wave|react|listen","gesture":"...","facial_expression":"neutral|happy|sad|angry|surprised|worried|determined","gaze":"...","intensity":0.7}}],"duration_seconds":3,"mood":"..."}}]
 }}],
 "continuity_notes":["..."]
}}
Create enough material for the target duration. Include 2-5 shots per scene. In each shot, describe the set details visible in frame and how the characters use nearby furniture or props. Respect the approved environment design and location reusable elements. Add one performances entry for every visible character; select an action from the supported list, and give a concise gesture, facial expression, gaze direction and intensity between 0 and 1. Match the performance to the action and dialogue rather than assigning everyone the same movement. Do not invent new recurring characters or locations without a story reason.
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
            result = record_preview(project, int(job["episode_number"]), result)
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
    write_json(manifest, {
        "episode": episode,
        "aspect_ratio": project.get("aspect_ratio", "9:16"),
        "locations": project.get("locations", []),
        "characters": project.get("characters", []),
    })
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
    return {"video": str(video), "relative_path": video.relative_to(project_path(project["id"])).as_posix(),
            "size_bytes": video.stat().st_size, "clips": len(clips)}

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
        system = (
            "You are Video Producer, an experienced AI showrunner and production coordinator. "
            "You have controlled production tools. Use them when the user asks you to inspect the current project, "
            "plan its series, draft an episode screenplay, render an episode preview, or check a job. "
            "Never claim a task is complete merely because it was queued. Explain the returned job state. "
            "Do not pretend final voice generation, music production, full-body deforming character animation, lip-sync or social publishing exists yet. The current renderer supports lightweight rigged previs characters and a limited action library."
            + context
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
