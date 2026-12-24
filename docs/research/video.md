# Video: utilities and the projects that cover them

FFmpeg is the anchor: it covers 35 of the 45 video utilities (timeline, transform, encode, frames, audio track, subtitles, compositing, color, transitions). Five specialists fill what FFmpeg does poorly or not at all: PySceneDetect (shot detection), MLT (rendering a multi-track edit), ffsubsync (subtitle timing), Video2X (AI upscaling and frame interpolation) and Wan2.2 (text/image-to-video). Three utilities are gaps. Verified against GitHub, Hugging Face, PyPI and Homebrew on 2026-12-18.

## Utilities

### format

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.format.convert` | P0 | FFmpeg | ffmpeg -i in -c:v libx264\|libvpx-vp9\|libsvtav1\|prores_ks -c:a aac\|libopus out.ext; -c copy for a pure remux |
| `video.format.to-animation` | P0 | FFmpeg | fps+scale, palettegen/paletteuse for GIF; -c:v libwebp_anim for WebP; -f apng |

### timeline

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.timeline.trim` | P0 | FFmpeg | -ss/-to (stream copy, keyframe-accurate) or trim/atrim filters for frame-accurate cuts |
| `video.timeline.split` | P1 | FFmpeg | -f segment -segment_times t1,t2 (or -segment_time N) -c copy -reset_timestamps 1 |
| `video.timeline.concat` | P0 | FFmpeg | concat demuxer (-f concat, same codecs) or concat filter (mixed inputs, after scale/fps normalising) |
| `video.timeline.cut-out` | P1 | FFmpeg | select/aselect='not(between(t,a,b))' with setpts/asetpts, or trim+concat |
| `video.timeline.change-speed` | P0 | FFmpeg | setpts=PTS/k for video, atempo=k (chained for >2x) for audio |
| `video.timeline.render-edit` | P1 | MLT Multimedia Framework | melt project.mlt -consumer avformat:out.mp4 (MLT XML timeline; the engine behind Kdenlive and Shotcut) |

### transform

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.transform.crop` | P0 | FFmpeg | crop=w:h:x:y |
| `video.transform.scale` | P0 | FFmpeg | scale=w:h (-2 keeps aspect, flags=lanczos) |
| `video.transform.rotate` | P0 | FFmpeg | transpose=1\|2, hflip, vflip, rotate=angle; or set display-matrix metadata without re-encoding |
| `video.transform.reframe` | P0 | FFmpeg | scale+crop expressions, or scale+pad (letterbox), or split+gblur+overlay for blurred fill |
| `video.transform.reframe-smart` | P2 | OpenCV YuNet + FFmpeg | recipe: track faces, then crop to follow them ([ADR 0003](../adr/0003-a-crop-that-follows-faces.md)) |

### encode

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.encode.compress` | P0 | FFmpeg | CRF encode (libx264/libx265/libsvtav1 -crf), or two-pass with bitrate = target_size/duration; -movflags +faststart for web |
| `video.encode.change-frame-rate` | P1 | FFmpeg | fps=N filter (or -r); use video.enhance.interpolate for smooth new frames |
| `video.encode.package-stream` | P2 | FFmpeg | -f hls -hls_time -var_stream_map, or -f dash with split+scale renditions |

### frames

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.frames.extract` | P0 | FFmpeg | -vf fps=N (or select=) out_%05d.png |
| `video.frames.thumbnail` | P0 | FFmpeg | thumbnail filter (most representative of a batch) or -ss t -frames:v 1 |
| `video.frames.contact-sheet` | P1 | FFmpeg | select/fps + scale + tile=CxR -frames:v 1 |
| `video.frames.assemble` | P1 | FFmpeg | -framerate N -i frame_%05d.png -c:v libx264 -pix_fmt yuv420p out.mp4 |

### audio

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.audio.extract` | P0 | FFmpeg | -vn -c:a copy (or -c:a pcm_s16le / flac) |
| `video.audio.replace` | P1 | FFmpeg | -map 0:v -map 1:a -c:v copy -shortest |
| `video.audio.mix-in` | P1 | FFmpeg | amix (volume per input), sidechaincompress for ducking, -c:v copy |
| `video.audio.mute` | P0 | FFmpeg | -an -c:v copy |

### subtitle

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.subtitle.burn-in` | P0 | FFmpeg | subtitles=file.srt (or ass=) filter via libass, force_style for font/size |
| `video.subtitle.add-track` | P1 | FFmpeg | -map 0 -map 1 -c copy -c:s mov_text (MP4) / srt or ass (MKV) / webvtt (WebM), language metadata |
| `video.subtitle.convert` | P1 | FFmpeg | ffmpeg -i in.srt out.vtt; -map 0:s:0 out.srt to extract |
| `video.subtitle.sync` | P2 | ffsubsync | ffsubsync video.mp4 -i unsynced.srt -o synced.srt (VAD alignment, fixes offset and framerate drift) |
| `video.subtitle.generate` | P1 | FFmpeg | recipe: ffmpeg extracts audio -> audio.transcribe.speech (audio domain) -> ffmpeg muxes/burns the SRT/VTT |

### composite

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.composite.overlay` | P0 | FFmpeg | overlay=x:y:enable='between(t,a,b)' after scale/format=rgba+colorchannelmixer for opacity |
| `video.composite.stack` | P1 | FFmpeg | hstack / vstack / xstack (after scaling to matching sizes) |
| `video.composite.text-overlay` | P1 | FFmpeg | drawtext=text\|textfile, fontfile, x/y expressions, enable= timing (needs libfreetype/libharfbuzz) |

### stabilize

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.stabilize.deshake` | P1 | FFmpeg | two-pass vidstabdetect + vidstabtransform (libvidstab, GPL build); deshake filter in LGPL builds |

### color

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.color.apply-lut` | P1 | FFmpeg | lut3d=file.cube (interp=tetrahedral) |
| `video.color.adjust` | P1 | FFmpeg | curves, colorlevels, colorbalance, hue, colortemperature (LGPL); eq only in GPL builds |

### effects

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.effects.fade` | P0 | FFmpeg | fade=t=in\|out:st:d and afade |
| `video.effects.blur-faces` | P1 | **gap** | - |

### transition

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.transition.crossfade` | P1 | FFmpeg | xfade=transition=fade\|wipeleft\|slideup…:duration:offset plus acrossfade for audio |

### enhance

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.enhance.upscale` | P1 | Video2X | video2x -i in -o out -p realesrgan -s 4 (also realcugan, libplacebo/Anime4K) via ncnn+Vulkan |
| `video.enhance.interpolate` | P2 | Video2X | video2x -p rife -m 2 (RIFE models via ncnn+Vulkan); ffmpeg minterpolate is the non-AI fallback |

### segment

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.segment.remove-background` | P1 | **gap** | - |

### analyze

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.analyze.detect-scenes` | P1 | PySceneDetect | scenedetect -i in.mp4 detect-adaptive list-scenes [split-video]; Python API detect() |
| `video.analyze.compare-quality` | P2 | FFmpeg | libvmaf, psnr, ssim filters (libvmaf must be enabled in the build) |

### generate

| Utility | Priority | Covered by | How |
|---|---|---|---|
| `video.generate.from-text` | P1 | Wan2.2 | generate.py --task t2v-A14B (or ti2v-5B on a 24 GB GPU) --prompt ... |
| `video.generate.from-image` | P1 | Wan2.2 | generate.py --task i2v-A14B (or ti2v-5B) --image in.png --prompt ... |

## Projects

| Project | License | Activity | Role | Reason |
|---|---|---|---|---|
| [FFmpeg](https://github.com/FFmpeg/FFmpeg) | LGPL-2.1-or-later | 69799 stars, pushed 2026-12-18, release n9.1 | chosen (35) | Reference implementation for nearly every timeline, transform, encode, frames, audio, subtitle, composite and color operation. |
| [PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | BSD-3-Clause | 5845 stars, pushed 2026-12-05, release v0.7.4 | chosen (1) | The standard open-source shot-boundary detector, with CLI and Python API; FFmpeg's scene score is cruder. |
| [MLT Multimedia Framework](https://github.com/mltframework/mlt) | LGPL-2.1 | 1896 stars, pushed 2026-12-17, release v7.42.0 | chosen (1) | Mature timeline engine (Kdenlive, Shotcut) that renders a declarative multi-track XML edit headlessly with melt. |
| [ffsubsync](https://github.com/smacke/ffsubsync) | MIT | 7996 stars, pushed 2026-07-24, release 0.5.1 | chosen (1) | Most used automatic subtitle re-timing tool; aligns against detected speech. |
| [Video2X](https://github.com/k4yt3x/video2x) | AGPL-3.0; weights: Bundled models: Real-ESRGAN (BSD-3-Clause), Real-CUGAN, RIFE (MIT); check each model file before distribution | 23157 stars, pushed 2026-03-07, release 6.4.0 | chosen (2) | Packaged, maintained runner for Real-ESRGAN/Real-CUGAN upscaling and RIFE interpolation on consumer GPUs via Vulkan; the permissive alternatives are stale (Real-ESRGAN) or need H100-class GPUs (SeedVR2). |
| [Wan2.2](https://github.com/Wan-Video/Wan2.2) | Apache-2.0; weights: Apache-2.0 (Wan-AI/Wan2.2-T2V-A14B, I2V-A14B, TI2V-5B on Hugging Face) | 20202 stars, pushed 2026-09-21, release none (no releases or tags) | chosen (2) | Strongest open text/image-to-video model family with Apache-2.0 code and weights; one repo covers both. |

### Risks

- **FFmpeg:** Build decides the license: --enable-gpl with libx264/libx265/libvidstab makes it GPL-2.0+ (Homebrew's ffmpeg 9.1 formula is GPL-3.0-or-later); GPL-only filters include eq, hqdn3d, boxblur, cropdetect, delogo. Run as a separate process. Homebrew core build lacks libass, freetype and libvidstab (needed for burn-in, drawtext, vidstab): ship a full build, e.g. container or BtbN static. H.264/HEVC patents apply to encoders.
- **MLT Multimedia Framework:** MLT XML is verbose for agents; needs a JSON-to-MLT adapter. Some modules (e.g. frei0r, GPL plugins) change license if loaded.
- **ffsubsync:** Depends on FFmpeg at runtime.
- **Video2X:** AGPL-3.0: call only as a separate process (container), never link. Windows and Linux only (no macOS build). Needs a Vulkan GPU. Last release 2025-01.
- **Wan2.2:** Needs a CUDA GPU (5B model ~24 GB VRAM, A14B much more); large downloads; no packaged release.

## Gaps

- `video.effects.blur-faces`: Detect and blur faces. deface (MIT) works but has had no pushes since 2024-10. Could be built as a recipe: a face detector from the image domain plus FFmpeg gblur/overlay per region.
- `video.segment.remove-background`: Video matting without a green screen. RobustVideoMatting is GPL-3.0 and inactive since 2024; SAM 2 needs prompts. Interim recipe: per-frame image background removal plus video.frames.assemble (flicker risk).

## Considered, not chosen

- [Practical-RIFE](https://github.com/hzwer/Practical-RIFE) (MIT, pushed 2026-08-27): Permissive RIFE reference code; no package and weights only on Google Drive, so Video2X was preferred.
- [rife-ncnn-vulkan](https://github.com/nihui/rife-ncnn-vulkan) (MIT, pushed 2024-01-02): Portable RIFE binary including macOS, but no activity since 2024.
- [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) (BSD-3-Clause, pushed 2024-08-06): Permissive reference upscaler, but no pushes since 2024-08.
- [Real-ESRGAN-ncnn-vulkan](https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan) (MIT, pushed 2024-05-10): Portable MIT upscaler binary with macOS support; stale since 2024. Permissive fallback if Video2X's AGPL is unacceptable.
- [SeedVR / SeedVR2](https://github.com/ByteDance-Seed/SeedVR) (Apache-2.0, pushed 2026-01-27): State-of-the-art diffusion video restoration/upscaling, permissive; README targets H100-80G GPUs.
- [LTX-2](https://github.com/Lightricks/LTX-2) (Apache-2.0, pushed 2026-11-24): Fast audio+video generation; weights under a custom community license, so Wan2.2 (Apache weights) was chosen.
- [LTX-Video](https://github.com/Lightricks/LTX-Video) (Apache-2.0, pushed 2026-11-02): Predecessor of LTX-2; same weights-license concern.
- [HunyuanVideo 1.5](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5) (Tencent Hunyuan Community License, pushed 2026-04-10): Strong model, but license excludes the EU, UK and South Korea.
- [HunyuanVideo](https://github.com/Tencent-Hunyuan/HunyuanVideo) (Tencent Hunyuan Community License, pushed 2026-10-08): Same territorial license restriction as 1.5.
- [CogVideoX](https://github.com/zai-org/CogVideo) (Apache-2.0, pushed 2025-11-04): Older generation and custom weights license on the larger models.
- [Wan2.1](https://github.com/Wan-Video/Wan2.1) (Apache-2.0, pushed 2026-03-05): Superseded by Wan2.2; adds VACE video editing models.
- [Diffusers](https://github.com/huggingface/diffusers) (Apache-2.0, pushed 2026-12-18): Common runtime that can host Wan, LTX and CogVideoX pipelines; a possible single runtime for all generation later.
- [MoviePy](https://github.com/Zulko/moviepy) (MIT, pushed 2026-08-26): Easy Python editing library on top of FFmpeg; MLT is the stronger headless timeline renderer.
- [editly](https://github.com/mifi/editly) (MIT, pushed 2025-05-12): JSON-spec video editing is a good fit for agents, but no activity in the last ~19 months.
- [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) (Apache-2.0, pushed 2026-12-15): Edit interchange (EDL, FCP XML, AAF), not a renderer; could add timeline import/export.
- [deface](https://github.com/ORB-HD/deface) (MIT, pushed 2024-10-13): Does face blurring well, but no pushes since 2024-10.
- [RobustVideoMatting](https://github.com/PeterL1n/RobustVideoMatting) (GPL-3.0, pushed 2024-04-02): Best known video matting model; GPL-3.0 and inactive since 2024.
- [SAM 2](https://github.com/facebookresearch/sam2) (Apache-2.0, pushed 2026-05-30): Tracks a prompted object through a video; needs a point/box prompt, so it is not a one-step background remover.
- [gifski](https://github.com/ImageOptim/gifski) (AGPL-3.0, pushed 2026-06-17): Higher-quality GIF encoder than FFmpeg's palette filters; AGPL.
- [Shaka Packager](https://github.com/shaka-project/shaka-packager) (BSD-3-Clause, pushed 2026-11-04): Better DASH/HLS packaging with DRM (CENC); FFmpeg covers plain HLS/DASH.
- [vid.stab](https://github.com/georgmartius/vid.stab) (LGPL-2.1-or-later, pushed 2026-08-14): Used through FFmpeg's vidstab filters, not directly. Its LICENSE now says LGPL-2.1+, while FFmpeg's LICENSE.md still lists it as GPL.
- [VMAF](https://github.com/Netflix/vmaf) (BSD-2-Clause-Patent, pushed 2026-12-17): Used through FFmpeg's libvmaf filter; the standalone vmaf CLI could add per-frame reports.
- [MediaPipe (AutoFlip)](https://github.com/google-ai-edge/mediapipe) (Apache-2.0, pushed 2026-12-18): AutoFlip does saliency-aware reframing but ships only as a Bazel example, not a package.
- [pysubs2](https://github.com/tkarabela/pysubs2) (MIT, pushed 2026-11-10): Finer SRT/ASS/VTT editing (shift, styles) than FFmpeg; could add subtitle editing utilities.

## Taxonomy notes

Add a `segment` group to video (matting, object tracking, face detection) - it is missing from the v1 list. Fold `format` and `encode` together or define the line: here `format` changes container/codec or makes animations, `encode` changes size, frame rate or packaging. Image-to-video has an Image input, so the strict placement rule would put it under image.*; keep it as video.generate.from-image so all video generation sits together, and state that exception in section 6. Loudness measurement, silence detection and loudness normalisation are left to audio.* (audio.analyze, audio.master) with Video accepted by auto-extracting the audio track; duration/codec probing stays in media.probe. video.subtitle.generate is really a recipe (ffmpeg extract -> audio.transcribe.speech -> ffmpeg mux/burn).
