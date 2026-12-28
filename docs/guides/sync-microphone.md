# Put a separate microphone under a video

`video.audio.sync` finds where a recording from a lapel microphone, a phone or a field recorder belongs on a video,
and makes it the video's sound. It listens to what the camera heard at the same time, so no clap is needed.

```bash
bin/cw run video.audio.sync interview.mp4 --audio lapel.wav -o interview-synced.mp4
```

- The recording may start before or after the camera, and stop earlier or later. Where it is missing, the camera's own
  sound fills in at a matching level. `--gaps silence` leaves those parts quiet.
- Two devices never run at exactly the same speed. In takes longer than a minute the difference is measured and taken
  out, so the end of an hour is as close as the start.
- The picture is copied as it is when it is H.264 or HEVC.
- `--camera-volume 0.2` keeps some of the room under the recording.

## Far from the camera

Sound needs 3 milliseconds for every metre. The recording is lined up with what the camera heard, so a camera 10 metres
away puts the voice 0.03 seconds after the lips. `--nudge -0.03` moves it back.

## What it needs

- One take. If the recorder or the camera was paused, or the video was already edited, it says so and stops. Split the
  file there and match each part.
- The camera's own sound, even if it is noisy, and a stretch where both microphones clearly heard the same thing.
  Half a minute is plenty; a few seconds of echo or a loop that repeats may be refused, because a wrong place is worse
  than none.

`report.json` holds where the recording starts on the video's timeline and its drift, for use in an editing program.
