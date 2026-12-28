# Play a video backwards, or as a boomerang

```sh
bin/cw run video.timeline.reverse jump.mp4 -o backwards.mp4
bin/cw run video.timeline.reverse jump.mp4 --mode boomerang --repeat 3 --sound mute -o boomerang.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

| Setting | Default | What it changes |
| --- | --- | --- |
| `mode` | `reverse` | `reverse` plays from the end to the start. `boomerang` plays forwards and then back. |
| `repeat` | `1` | How many times to play the result, up to 20. |
| `sound` | `reverse` | Plays the sound along with the picture. `mute` leaves it out. |

A boomerang turns without a stutter: the pictures at both ends show only once, so it
also loops cleanly. One or two seconds of a quick movement work best; cut them out
first with `video.timeline.trim`.

Long videos work too. They are turned round piece by piece, which takes a while and
needs free disk space, but not more memory.
