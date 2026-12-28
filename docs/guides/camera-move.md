# Add a camera move to a video or a still

Use this local FFmpeg edit to push, pan, shake, or tilt an existing clip or picture. It does not generate new footage. Try it from the repository root.

```sh
bin/cw run video.effects.camera-move conformance/fixtures/video/clip.mp4 --preset crash-zoom-in --strength 0.8 -o crash.mp4
bin/cw run image.effects.camera-move conformance/fixtures/image/landscape.png --preset dolly-in --duration 3 -o still-dolly.mp4
bin/cw run video.effects.camera-move conformance/fixtures/video/clip.mp4 --preset custom-path --keyframes '[{"t":0,"zoom":1},{"t":1.5,"x":0.7,"zoom":1.8}]' -o path.mp4
```

A still picture is held for `duration` seconds (default 3) and written as an MP4. A video or animated image keeps its own length. The output keeps the picture size, with odd sides rounded down to even numbers, and uses `fps` (default 30).

- Presets: `crash-zoom-in`, `crash-zoom-out`, `dolly-in`, `dolly-out`, `punch-in`, `whip-pan-left`, `whip-pan-right`, `pan-left`, `pan-right`, `tilt-up`, `tilt-down`, `handheld`, `dutch-angle`, `fisheye`, `custom-path`. The default is `crash-zoom-in`.
- `strength` runs from 0 to 1 and defaults to 0.5. Higher values zoom, pan, or tilt farther.
- Leave `easing` unset to use the preset timing: crash-zoom-in starts slow and snaps in, crash-zoom-out snaps out, punch-in eases out and holds. Set `linear`, `ease-in`, `ease-out`, `ease-in-out`, `expo-in`, or `expo-out` to override it.
- `custom-path` needs 2 to 64 keyframes with increasing `t` in seconds. Each keyframe may set `x` and `y` (where the camera looks, 0 to 1, default 0.5), `zoom` (1 to 8) and `rotation` (degrees clockwise, -45 to 45). The camera glides between them and holds before the first and after the last.
- Sound from a video is kept by default. Set `--preserve_audio false` to drop it. Images and silent videos produce silent clips.

The picture must be at least 32 pixels on each side. Whip pans add a short motion blur. Rotation and fisheye zoom in slightly so the corners stay filled. Fisheye starts with straight lines and gradually increases the lens distortion. Use `ease-in` to delay the bend or `ease-out` to bring it in early.
