# ADR 0002: One file in, several out

- **Status:** accepted
- **Date:** 2026-12-22

## Context

Someone asked for one command that turns a raw clip into everything needed to post it: captions,
a vertical cut, a square cut, a cover, and proof that the platforms will accept it. We already had the
runner and most of the pieces. Three things were missing: speech to captions, recipes that branch,
and a check of the result.

## Decision

### 1. Graph recipes, not a new tool
`steps` as a map was already designed (ARCHITECTURE section 7). It is now built. A chain and a graph
compile to the same flat list of steps with explicit wires, so caching, nesting and planning work the
same way for both. Outputs declare their type, so a recipe's promise can be read without running it.
Steps may only read from steps above them: no loops, and no cycle detection to maintain.

A block with a second input (`video.audio.replace` takes a video and a sound) gets it from a wire in
a graph, or from a file on the command line: `--audio voice.wav`.

### 2. Whisper large-v3-turbo through faster-whisper
We measured word timing on recordings with known pauses.

| Engine | Worst error where a word starts after a pause |
|---|---|
| whisper.cpp, turbo | 0.74 s |
| faster-whisper, turbo | 0.66 s |
| faster-whisper, turbo, words moved onto the pauses its own voice detector finds | 0.06 s |

WhisperX was our research pick, but it needs PyTorch, which is several gigabytes on Linux.
faster-whisper is the engine inside it, and it is enough for captions. The model is 814 MB, MIT
licensed, fetched on first use. Temperature is fixed at 0, so the same file gives the same captions.

### 3. `runtime.files`: pinned files that are not programs
Models and fonts are now declared as `files` with a URL and a SHA-256. They are kept by checksum in
`.cw/downloads`, so upgrading a tool does not download its model again.

### 4. The check uses published rules only
`video.analyze.social-ready` encodes the limits that Instagram, YouTube and TikTok publish, each with
its source link. What they do not publish, such as a loudness target, is not presented as a rule.
Rules live in one data file, so updating them is a one-line change.

## Consequences

- One command gives a complete, checked set of files, and forking it means editing one YAML file.
- Captions are drawn by libass with a bundled font that covers Latin and Devanagari, so those look the
  same on every machine. Other scripts, such as Urdu, Arabic or Chinese, use a font from the computer.
- Vertical cuts follow faces. See [ADR 0003](0003-a-crop-that-follows-faces.md).
