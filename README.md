# AI Video — Kaggle Video Producer Studio

An agentic short-drama and animation production workspace designed to run on **Kaggle cloud compute**. Your browser connects through an ngrok tunnel; rendering, agent execution, audio processing and editing happen in the Kaggle runtime.

## Current status

This is the first MVP foundation:
- Kaggle bootstrap notebook with hidden API-key prompts (no Kaggle Secrets required).
- FastAPI browser workspace with chat, project creation and live job progress.
- NVIDIA tool-calling agent for project inspection, series planning, screenplay drafting and Blender previs jobs.
- Official MCP Streamable HTTP endpoint at `/mcp/` with production tools.
- Protected workspace login (temporary password printed once by the Kaggle launcher).
- In-browser MP4 preview playback and downloadable project ZIP exports.
- NVIDIA OpenAI-compatible API adapter with configurable model IDs.
- Story-to-series planning and episode screenplay/shot breakdown.
- Project manifests and checkpointed production jobs.
- Blender availability detection and a low-poly previs renderer with reusable procedural home, gym, shop, school, office, medical, street, warehouse and generic-interior sets.
- Reusable cast profiles with stable skin, hair, wardrobe and accessory choices; lightweight humanoid armatures; and keyframed blocking actions for talk, listen, walk, wave, point, sit, reach and react.
- Per-shot performance cues linked to each visible character, including facial intent, gaze and action intensity.
- Agentic Scene Studio: the model can design custom story props, furniture, signage, vehicles and complete set pieces; combine primitives or bounded custom meshes; choose materials and transforms; and queue Blender builds on Kaggle.
- A project-scoped reusable asset library, revision tools, saved editable Blender scenes, preview images and optional vision-model review of each rendered scene.
- FFmpeg-based assembly helpers and optional local speech tooling.

This remains a **planning + previs vertical slice**, not a claim that a single prompt already produces broadcast-quality animation. The character rigs are lightweight rigid-part rigs for blocking; deforming skin weights, detailed fingers, phoneme lip-sync, motion capture, high-quality generative video, music licensing and social publishing remain future engines.

## Start on Kaggle

1. Open the notebook at notebooks/KAGGLE_LAUNCH.ipynb in Kaggle (or create a notebook and paste the launch cell).
2. Enable a GPU accelerator for Blender and local audio workloads.
3. Run the launch cell.
4. When prompted, paste your NVIDIA API key and ngrok authtoken. The prompts hide the text.
5. Open the generated public workspace URL.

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
- mcp_read_episode_screenplay
- mcp_list_production_skills
- mcp_inspect_scene_workspace
- mcp_inspect_scene_build
- mcp_build_scene
- mcp_revise_scene

## Local development

Python 3.11+ is required by the current official MCP Python SDK.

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

- app/: FastAPI backend, agent, project store, jobs, UI and engine adapters.
- skills/: versioned producer and department instructions.
- blender/: Blender background rendering scripts.
- notebooks/: Kaggle launch notebook.
- tests/: smoke tests.

## License

MIT for original project code. Third-party model weights, assets, fonts, music and sound effects remain subject to their own licences.