# ADR 0003: A crop that follows faces

- **Status:** accepted
- **Date:** 2026-12-22

## Context

Turning a wide clip vertical keeps a third of the picture. A centred crop cuts people off, and the whole
picture over blur makes them small. No packaged, maintained reframer exists: AutoFlip is an example
inside MediaPipe that you build yourself, and the rest are complete apps.

## Decision

### 1. Two blocks, not one
`video.analyze.track-faces` says where faces are. `video.transform.reframe` gained a `follow` mode that
points the crop. Neither knows the other: the faces file is the contract, so a better detector can
replace this one, and other utilities can use the same faces. `video.transform.reframe-smart` is the
recipe that joins them.

### 2. YuNet through OpenCV
232 KB, MIT licensed, and about 20 times faster than real time on a laptop CPU. It is fetched on first
use and checked by SHA-256.

### 3. A careful camera operator
- If one framing works for the whole shot, the camera does not move at all.
- If someone moves, it moves only as far as needed and eases in and out.
- When the video cuts, the camera cuts on the same frame.
- People who fit share the frame. Small faces in the background are ignored.
- If nobody is there, or people do not fit, that shot shows the whole picture over blur.

## Measured

Clips with a face on a known path, camera position read back from every output frame: the face was fully
in frame on every frame it was on screen, while still, strolling, walking fast, across hard cuts, and in
a file whose picture starts late.

## Limits

- It follows faces, not whoever is speaking. Two people far apart get the whole picture.
- A face turned away or washed out cannot be seen. Gaps under a second are bridged.
