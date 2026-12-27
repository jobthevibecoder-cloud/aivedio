# AI Video — Kaggle Video Producer Studio

An agentic short-drama and animation production workspace designed to run on **Kaggle cloud compute**. Your browser connects through an ngrok tunnel; rendering, agent execution, audio processing and editing happen in the Kaggle runtime.

## Current status

The production workflow now has a connected first complete vertical slice, implemented for **stylised low-poly 3D animation**:

- Kaggle bootstrap notebook with hidden prompts for NVIDIA and ngrok credentials, plus optional ElevenLabs API key and per-character voice-ID map.
- FastAPI browser workspace, NVIDIA tool-calling Producer agent, MCP Streamable HTTP endpoint, job progress, project manifests, per-episode checkpoints and ZIP export.
- One-click production from a single brief: show bible and episode slate, screenplay, storyboard, character blocking, Blender scene/prop animation, voice generation, sound design, captions, final FFmpeg MP4 mastering and saved project assets.
- Reusable humanoid armatures with talk, listen, walk, wave, point, sit, reach, react, pick-up/put-down, carry, phone, turn and kneel blocking actions.
- Declarative per-shot props and interactions for pick-up, reading, use, handoff, putting down, open/close and throw; camera paths and timed cuts are recorded in a timeline.
- ElevenLabs TTS when credentials are supplied (Multilingual v2 for its supported languages and v3 for Swahili/Kiswahili), per-character voice IDs, optional ElevenLabs Sound Effects v3, and local eSpeak fallback for dialogue when ElevenLabs is not configured.
- Original procedural ambient music underscore, FFmpeg dialogue/effects/music mixing, H.264/AAC output at 24 fps, SRT captions and embedded subtitle track.
- Procedural home, gym, shop, school, office, medical, street, warehouse and generic interior environments; custom agent-designed props and editable Blender scene assets.

**Verification:** the current GitHub Actions workflow has passed for the integrated Python, FFmpeg mastering, browser JavaScript and Blender 5 smoke tests. The remaining acceptance test is a real one-episode production launched inside Kaggle with the user's model/audio credentials.

**Quality boundary:** this is an automated stylised 3D animation pipeline, not photoreal video generation, a full 2D drawing/rigging engine, or broadcast-grade character animation. The current humanoid rigs use rigid low-poly body parts; detailed hand/finger articulation, deforming skin, accurate phoneme lip-sync, motion capture and cinematic generative video remain future work. Audio can use a single configured default ElevenLabs voice unless a cast voice map is supplied. eSpeak is an offline fallback, not a studio voice. API-dependent SFX requires ElevenLabs credentials. A successful CI run verifies code and Blender smoke tests; a full Kaggle production still needs to be exercised in a live user runtime before calling the output-quality milestone complete.

## Start on Kaggle

1. Open the notebook at notebooks/KAGGLE_LAUNCH.ipynb in Kaggle (or create a notebook and paste the launch cell).
2. Enable Internet. A GPU accelerator is optional but recommended for faster Blender rendering; CPU-only sessions are supported.
3. Run the launch cell.
4. Enter NVIDIA and ngrok credentials at the hidden prompts. Enter an ElevenLabs API key for studio narration and generated sound effects, or leave it blank to use the local eSpeak fallback. Optionally provide a JSON map such as `{"Achieng":"VOICE_ID_1","Malik":"VOICE_ID_2"}` so cast members have distinct voices.
5. Open the generated public workspace URL, write a brief and select **Create & produce**. The job plans the story, writes the episode(s), renders animation, creates voice/sound, masters the MP4 and checkpoints each completed episode.

The credentials are written only to /kaggle/working/.video_producer/secrets.json with restrictive file permissions. They are not written to this repository, notebook output, browser storage, or project exports. They are lost when the Kaggle working runtime is discarded, so enter them again in a new session.

## Connect an MCP client

The workspace exposes the official MCP Streamable HTTP transport at:

    https://YOUR-NGROK-HOST/mcp/

The Kaggle launch output prints a temporary HTTP Basic login (username: producer and a randomly generated password). Configure your MCP client to use that endpoint with HTTP Basic authentication. The login and tunnel address are regenerated on each runtime start.

Available MCP tools:
- mcp_runtime_status
- mcp_list_productions
- mcp_inspect_production
- mcp_plan_series
- mcp_draft_episode_screenplay
- mcp_render_episode_previs
- mcp_produce_episodes
- mcp_read_episode_screenplay
- mcp_list_production_skills
- mcp_inspect_scene_workspace
- mcp_inspect_scene_build
- mcp_build_scene
- mcp_revise_scene

## Local development

Python 3.11+ is required by the current official MCP Python SDK. A CUDA-capable GPU is not required; CPU-only sessions can run Blender and FFmpeg, though renders may take longer.

    python -m venv .venv
    pip install -r requirements.txt
    python -m app.main

Set NVIDIA_API_KEY and optionally NVIDIA_MODEL in your environment before launching. For a local-only UI test, the workspace can start without a key; AI generation endpoints will report that the key is missing.

## Security notes

- Never commit API keys, ngrok tokens, .env files, runtime state, project renders or user-generated assets.
- The workspace is exposed through a public ngrok URL and protected by HTTP Basic authentication. Keep the temporary login and tunnel URL private.
- The model does not receive a shell, arbitrary Python execution, raw filesystem access or an unrestricted Blender console. Scene Studio accepts validated declarative geometry only: allowlisted primitives, bounded custom meshes, capped object counts, safe transforms and material properties.
- Generated scene previews and editable .blend files remain inside the current production folder and are included in project exports. Reusable asset specifications are project-scoped.
- The optional vision review is advisory and may be unavailable for models without image input support.
- Social publishing is not enabled in this release.

## Project layout

- app/: FastAPI backend, agent, project store, jobs, UI, scene studio and audio engine.
- skills/: versioned producer and department instructions.
- blender/: Blender background rendering scripts.
- notebooks/: Kaggle launch notebook.
- tests/: smoke tests.

## License

MIT for original project code. Third-party model weights, assets, fonts, music and sound effects remain subject to their own licences.