# Split a video at scene changes

To pull individual shots out of an edited video, run the following example
from the project folder.

```sh
bin/cw run video.timeline.split-scenes conformance/fixtures/video/scenes.mp4 -o scenes.zip
```

The sample changes from black to white and back. Open the ZIP and play the
three clips. Each starts at zero. The times in `manifest.json` refer to the
original video, measured from its first picture. Each entry includes its frame
count. If the combined count differs from the source, the export stops before
writing the ZIP.

| File | Start (s) | End (s) | Picture |
|---|---:|---:|---|
| scene_0001.mp4 | 0 | 0.7 | Black |
| scene_0002.mp4 | 0.7 | 2.1 | White |
| scene_0003.mp4 | 2.1 | 3 | Black |

## Tune the cuts

- Raise `--threshold` from 10 to ignore smaller visual changes. Lower it to
  detect subtler cuts. Gradual fades may go undetected and flashes can trigger cuts.
- Set `--min_seconds 1` to skip boundaries that would leave a clip shorter
  than a second. The footage stays in the adjacent clip. If no boundaries
  remain, you get the whole video as one clip.
- To preview cut times before exporting, run `video.analyze.detect-scenes`
  with the same threshold. For equal intervals, use `video.timeline.split`.

The clips are re-encoded as H.264 MP4 with the first audio track in AAC when
present. The picture determines the duration. Short audio is padded with
silence and extra audio after the last frame is trimmed. Subtitles and
alternate audio tracks are not copied.
