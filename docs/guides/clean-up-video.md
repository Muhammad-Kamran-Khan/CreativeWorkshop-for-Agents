# Clean up old, dark or noisy video

```sh
bin/cw run video.restore.clean-up night.mp4 -o night-clean.mp4
bin/cw run video.restore.clean-up family-tape.mpg --noise 0.6 --smooth-motion true --sharpen 0.4 -o tape-clean.mp4
bin/cw run video.restore.clean-up super8.mov --noise 0.7 --flicker true -o film-clean.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

| What you see | What helps |
| --- | --- |
| Crawling dots in dark scenes | `noise` from 0.3 to 0.6. Colour specks are cleaned harder than detail. |
| Thin stripes on everything that moves | `comb_lines`. The video is checked for them, so there is usually nothing to set. |
| Brightness that pumps or jumps | `flicker`, for old film and time lapses |
| Small squares in smooth areas | `blocks`, for clips that were sent through chat apps |

Tape and television store two half pictures in each picture. `smooth_motion`
makes a full picture of each half, which moves as smoothly as it did on the
television and makes the file larger.

Try a short part first with `video.timeline.trim`. If faces start to look like
wax, use less `noise`. Cleaning cannot bring back detail that was never recorded.

Steady a shaky recording afterwards with `video.stabilize.deshake`, and use
`audio.restore.denoise` for the sound.
