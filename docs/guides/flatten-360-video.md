# Make an ordinary video from a 360 video

```sh
bin/cw run video.transform.flatten-360 walk-360.mp4 --pan 30 -o walk.mp4
bin/cw run video.transform.flatten-360 walk-360.mp4 --turn 360 --aspect 9:16 -o look-around.mp4
bin/cw run video.transform.flatten-360 walk-360.mp4 --look little-planet --view 140 --aspect 1:1 -o planet.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

Export the video from the app of your camera as a full 360 (equirectangular) MP4. It
is exactly twice as wide as it is high. Raw camera files with two round pictures do
not work.

| Setting | Default | What it changes |
| --- | --- | --- |
| `pan` | `0` | Where to look: 90 is right, -90 left, 180 behind. |
| `tilt` | `0` | Up (above 0) or down (below 0). |
| `roll` | `0` | Straightens a leaning horizon. |
| `turn` | `0` | Turns the view this far during the video. 360 looks around once. |
| `view` | `90` | How much of the scene to show, in degrees. Smaller zooms in. |
| `look` | `camera` | `little-planet` curls the ground into a small globe with the sky around it. |
| `aspect`, `size` | `16:9`, `1920` | Shape and longer side of the result. |

A 90 degree view uses only a quarter of the width of the 360 picture, so a 5.7K
recording gives a sharp video at about 1440 pixels. A bigger size does not add detail.
