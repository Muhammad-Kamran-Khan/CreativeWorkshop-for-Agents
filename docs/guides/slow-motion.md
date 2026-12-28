# Make smooth slow motion from an ordinary video

Played at half speed, a normal video shows every picture twice and stutters.
This draws the pictures in between by following the movement.

```sh
bin/cw run video.timeline.trim skate.mp4 --start 4 --end 7 -o jump.mp4
bin/cw run video.timeline.slow-motion jump.mp4 --speed 0.4 -o jump-slow.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

Trim first: drawing pictures is slow. A few seconds of Full HD take several
minutes, and results longer than two minutes are refused.

- `speed`: down to about 0.4 looks natural for most clips filmed with 30 pictures
  a second. The slower, the more has to be guessed.
- `method`: when edges wobble, as with splashing water, legs that cross, or a
  very fast ball, try `blend`. It fades from picture to picture and is quick.
- `fps`: raise it to 50 or 60 for an even softer movement.
- `sound`: slowed down without getting deeper. Use `mute` to add music later.

If your camera filmed with 100 pictures a second or more, the real pictures are
used and nothing is drawn. The result says so with `new_pictures: false`.

For a quick change of speed with nothing drawn, use
`video.timeline.change-speed`. To slow down only the middle of a clip, use
`video.timeline.speed-ramp`.
