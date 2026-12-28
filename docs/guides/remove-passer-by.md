# Remove a passer-by from a video

`video.restore.remove-object` takes one moving person or thing out of a shot. The gap shows the real background,
taken from the other frames of the same shot, so signs, lettering and walls come back as they were.

1. Take a full-size still at a moment when nobody else touches the person. Use the pixel coordinates on that still
   to mark two opposite corners of a box around them, feet and shadow included.

   ```bash
   bin/cw run video.frames.thumbnail street.mp4 --time 1.5 -o still.png
   ```

2. Remove them, giving the same moment as `--at`:

   ```bash
   bin/cw run video.restore.remove-object street.mp4 --box "390,260 460,445" --at 1.5 -o clean.mp4
   ```

If a trace or a soft shadow stays, add `--margin 0.01`.

## What it needs

- One shot without cuts, up to 30 seconds. The camera may be still, pan, zoom or shake, as long as the background
  moves as one.
- Every part of the background behind the person must be visible at some other moment. Someone who hardly moves is
  refused, because nothing is made up.
- The person must stay clear of other moving people. If they meet, the error says when; trim the video before that.
- Reflections, and shadows outside the box, are not removed.
