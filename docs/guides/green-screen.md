# Replace a green or blue screen

```sh
bin/cw run video.composite.green-screen interview.mp4 --background office.jpg -o interview-office.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

The background can be a picture or a video. It fills the frame, and a short video
starts again until the interview ends. Without a background you get a transparent
WebM for a website or for a later step such as `video.composite.overlay`.

| Setting | Default | What it changes |
| --- | --- | --- |
| `color` | `auto` | Finds the screen along the edges of the picture. Give a hex colour if the screen does not reach them. |
| `tolerance` | `0.5` | Raise it when shadows on the screen stay visible. Lower it when parts of the person vanish. |
| `softness` | `0.2` | How gradual the edge is, for hair and movement. |
| `despill` | `true` | Takes the green or blue shine off skin and clothes. Turn it off when it changes clothes you want to keep. |

A good recording matters more than any setting: light the screen evenly, keep the
person a step or two away from it, and avoid clothes in its colour. If the video has
no even screen, the run stops and says so.
