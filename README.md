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
- Blender availability detection and a first low-poly previs renderer.
- FFmpeg-based assembly helpers and optional local speech tooling.

The first release is deliberately a **planning + previs vertical slice**, not a claim that a single prompt already produces broadcast-quality animation. Advanced character rigging, lip-sync, high-quality generative video, music licensing and social publishing will be added as separate engines.

## Start on Kaggle

1. Open the notebook at notebooks/KAGGLE_LAUNCH.ipynb in Kaggle (or create a notebook and paste the launch cell).
2. Enable a GPU accelerator for Blender and local audio workloads.
3. Run the launch cell.
4. When prompted, paste your NVIDIA API key and ngrok authtoken. The prompts hide the text.
5. Open the generated public workspace URL.

The credentials are written only to /kaggle/working/.video_producer/secrets.json with restrictive file permissions. They are not written to this repository, notebook output, browser storage, or project exports. They are lost when the Kaggle working runtime is discarded, so enter them again in a new session.

## Local development

Python 3.11+ is required by the current official MCP Python SDK.

    python -m venv .venv
    pip install -r requirements.txt
    python -m app.main

Set NVIDIA_API_KEY and optionally NVIDIA_MODEL in your environment before launching. For a local-only UI test, the workspace can start without a key; AI generation endpoints will report that the key is missing.

## Security notes

- Never commit API keys, ngrok tokens, .env files, runtime state, project renders or user-generated assets.
- The workspace is exposed through a public ngrok URL and protected by HTTP Basic authentication. Keep the temporary login and tunnel URL private.
- The MVP does not expose a shell, arbitrary Python execution, or unrestricted Blender console to the model.
- Social publishing is not enabled in this release.

## Project layout

- app/: FastAPI backend, agent, project store, jobs, UI and engine adapters.
- skills/: versioned producer and department instructions.
- blender/: Blender background rendering scripts.
- notebooks/: Kaggle launch notebook.
- tests/: smoke tests.

## License

MIT for original project code. Third-party model weights, assets, fonts, music and sound effects remain subject to their own licences.