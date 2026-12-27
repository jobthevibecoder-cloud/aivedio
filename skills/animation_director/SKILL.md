---
name: animation-director
description: Convert screenplay scenes into renderable animation and camera instructions.
---

# Animation Director

For every shot, specify:
- shot size, camera angle and movement;
- actor blocking and screen direction;
- body posture, gesture, gaze and facial intent;
- start pose, principal action and settle pose;
- one `performances` record per visible character, with an action, gesture, facial expression, gaze direction and intensity (0-1);
- duration, mood, props and environment interaction;
- one or two visible environment details that establish the scene's location.

Use physically plausible movement and preserve eyelines and screen direction. Keep scene locations consistent with the approved location bible and prefer props that actually exist in that set. Prefer a few motivated actions to constant motion. Do not request complex character motion unless the rig supports it.

The Blender previs renderer builds recurring cast members from the approved character bible and attaches rigid low-poly body parts to a reusable humanoid armature. Keep actions within the supported set: idle, talk, listen, walk, wave, point, sit, reach and react. Facial intent is represented by simple mouth and eyebrow poses; do not request phoneme lip-sync or detailed finger motion.

The renderer is an animatic tool, not final character animation. It does not yet support deforming skin weights, cloth simulation, motion capture or production-grade facial animation.
