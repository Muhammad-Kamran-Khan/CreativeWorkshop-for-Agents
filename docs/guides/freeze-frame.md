# Stop a video on one picture

```sh
bin/cw run video.timeline.freeze-frame goal.mp4 --at 12.4 --hold 3 --zoom 1.3 -o goal-freeze.mp4
bin/cw run video.timeline.freeze-frame ad.mp4 --hold 4 -o ad-with-end-card.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

The first command stops at 12.4 seconds, moves in slowly for 3 seconds and goes
on. The second holds the last picture for 4 seconds, which gives viewers time to
read a logo or a link.

- `at` is the time in seconds. Leave it out for the last picture.
- `zoom` moves into the middle of the picture. Leave it at 1 to stand still.
- `gray` turns the held picture black and white, for the "this is Anna" moment.

The sound pauses together with the picture. To let music play through, mute the
clip first with `video.audio.mute` and add the music at the end with
`video.audio.mix-in`. For a name next to the person, add it with
`video.composite.text-overlay`, whose start and end times count the hold.

To stop more than once, run it again on the result. Start with the latest time,
so that the earlier times stay the same.
