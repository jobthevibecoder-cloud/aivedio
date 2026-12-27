# AI Video Producer Studio — Progress

Last updated: 2026-12-27

## Mission
Build an agentic animation and video production studio. A single creative brief should be able to generate a story/series plan, production bible, cast and sets, custom assets, screenplay and storyboard, character animation, voice dialogue, sound design, edited final video and reusable production files. Kaggle is the execution/rendering environment; the browser is the control centre.

## Repository baseline
- Public repository: https://github.com/jobthevibecoder-cloud/aivedio
- Default branch: main
- Runtime: Kaggle notebook + FastAPI workspace + NVIDIA tool-calling agent + MCP + Blender + FFmpeg. CUDA GPU is optional; CPU-only runtime is supported, with slower renders.
- Credentials are entered via hidden prompts and stored only in the Kaggle runtime.

## Milestones

| # | Milestone | State | Evidence / boundary |
|---|---|---|---|
| 1 | Cloud runtime and browser workspace | Implemented | Kaggle launcher, FastAPI UI, job queue, protected ngrok workspace, exports. |
| 2 | Procedural production environments | Implemented | Reusable home, gym, shop, school, office, medical, street, warehouse and interior builders. |
| 3 | Reusable character foundations | Implemented | Stable cast profiles, lightweight humanoid armatures and keyframed blocking actions. Rigid low-poly parts, not deforming character meshes. |
| 4 | Agentic custom assets and Scene Studio | Implemented | Validated geometry DSL, Blender scene builder, preview images, editable .blend files, reusable project asset library. |
| 5 | Advanced animation and character interactions | Implemented — CI verified | Added pick-up/put-down, carry, phone, turn and kneel actions; per-shot props, blocking, hand/prop attachment sampling, interaction keyframes and camera paths. Full expressive acting, fingers, deformation and motion capture are not included. |
| 6 | Voice generation, dialogue and sound design | Implemented — CI verified | ElevenLabs TTS (optional; Multilingual v2 for its supported languages and v3 for Swahili/Kiswahili), per-cast voice map, offline eSpeak fallback, optional ElevenLabs Sound Effects v3, original procedural underscore, dialogue timing and SRT captions. |
| 7 | Video editing and final rendering | Implemented — CI verified | FFmpeg merges shot renders, synchronises voice and Foley, mixes underscore, adds H.264/AAC MP4 mastering and embedded captions. |
| 8 | End-to-end production from one brief | Implemented — CI verified | One-click browser action / API / MCP job generates plan, scripts selected episodes, renders, creates audio and final masters, persists results and skips completed episode checkpoints. |

## Latest integrated pipeline

1. User creates a production from one creative brief.
2. NVIDIA Producer develops a series bible, character profiles, locations and episode outlines.
3. For each selected episode, it writes screenplay and shot-level storyboard instructions, including dialogue, props, character performances, blocking, interactions, camera cues and sound design.
4. Audio engine creates character dialogue (ElevenLabs, or eSpeak fallback), optional SFX, original ambient underscore and a timed audio manifest.
5. Blender creates environment, cast, props, interactions and camera animation, and saves shot clips plus a machine-readable timeline.
6. FFmpeg assembles shots, synchronises audio, creates subtitle tracks and exports the final MP4.
7. The project stores scripts, assets, audio manifests, renders, captions and final-video links; each episode is checkpointed.

## Launcher compatibility fix — 2026-12-27

- Fixed the Kaggle startup failure caused by passing legacy bind_tls=True to pyngrok while it was using ngrok's v3 endpoint API. In this path, pyngrok translated the option into schemes, a field rejected by the v3 endpoint API.
- The launcher now creates an explicit v3 public endpoint with an HTTP upstream and public binding, uses an isolated v3 ngrok config in the private runtime directory, and restricts that config file to owner-only permissions.
- Raised the minimum pyngrok version to 9.1.5 and added a regression test that checks the endpoint arguments and ensures the legacy schemes option is absent.
- GitHub Actions verification for this launcher fix is pending; a live Kaggle tunnel test is still required.

## Runtime scheduler and ngrok restart fixes — 2026-12-27

- Fixed job scheduling from synchronous FastAPI routes and MCP worker contexts: production jobs now run in a dedicated single-worker executor, each with its own asyncio event loop. Added a regression test for scheduling from a synchronous context.
- Fixed Kaggle relaunch after an earlier successful ngrok auth setup: the launcher recreates its app-owned, isolated `ngrok.yml` before adding the currently supplied authtoken, avoiding ngrok's "Authtoken already set in configuration file" failure. The credential source remains the permission-restricted runtime `secrets.json`.
- The Kaggle notebook pulls the latest `main` branch at the start of its launch cell. Rerunning the same notebook cell will therefore receive these fixes; live tunnel/production acceptance still needs confirmation in the user's Kaggle session.
- Verification run for the scheduler and ngrok restart regression tests: pending GitHub Actions.

## Live production observability — 2026-12-27

- Added six ordered production stages matching the real execution order: story, characters/worlds, screenplay/storyboard, voice/sound preparation, animation/rendering, final edit/export.
- Job events now include stage, progress and state metadata; the browser replays each new activity event chronologically instead of only displaying the latest message.
- Added timed heartbeats while long blocking model, voice/audio, Blender and FFmpeg operations are running. NVIDIA API waits explicitly say that Kaggle CPU/GPU can remain idle while remote inference is pending; Blender emits per-shot progress through a runtime JSON sidecar.
- Audio preparation reports dialogue-line and scene-effect progress. The Blender renderer reports the current shot, location and completed-shot count. The UI keeps a scrollable live event feed.
- A real production run is still required to validate end-to-end timing and output inside a Kaggle session.

## Verification and known limitations

- GitHub Actions run 52109001399 passed on pipeline commit bcdd64b7cada5661c31fdca9b84ef8d42bcbd0b0 (the subsequently committed README/progress changes do not alter application code). Python compile/import, application smoke tests, browser JavaScript syntax, FFmpeg video/audio/subtitle mastering integration, and Blender 5 environment, character, Scene Studio and prop-interaction/handoff smoke tests all passed.
- The FFmpeg integration test verifies a final MP4 contains video, audio and an embedded subtitle stream, with an accompanying SRT file.
- No full production has yet been run inside the user's personal Kaggle session. A passing GitHub CI run is a code/renderer check, not proof of the time, resource and quality limits of a full episode.
- The default renderer is low-poly/stylised 3D at previs geometry fidelity. This is not yet a full 2D drawing/rigging pipeline, photoreal generative video, deforming character animation, finger-level interaction, or phoneme-accurate lip-sync.
- ElevenLabs voice and SFX output requires the user to supply their own API key and follow their account's quota/terms. Without the key, the runtime uses the installed offline speech fallback. The original ambient underscore is synthesised by code rather than generated from a licensed music catalogue.
- Social publishing is not implemented.

## Remaining validation / boundaries
- After the launcher fix passes CI, rerun the Kaggle launcher and confirm the generated HTTPS URL opens the authenticated browser workspace. Then run one short production using the user's NVIDIA credentials and inspect the final MP4, dialogue alignment, captions, audio mix, shot timing, camera staging and character/prop continuity.
- Check runtime duration, Kaggle session resource limits and any ElevenLabs quota limits with an actual one-episode render.
- This automated first release supports stylised low-poly 3D, not true 2D hand-drawn animation, photoreal generative video or broadcast-grade character acting. The 2D pipeline remains a future separate renderer.
- Rigid low-poly rigs do not yet provide detailed finger articulation, deforming skin, motion capture or phoneme-accurate lip-sync; SFX is API-dependent and the original underscore is procedural.
