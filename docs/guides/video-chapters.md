# Add chapters to a video

Write one line per chapter in a text file, the way you would in a YouTube
description:

```text
0:00 Intro
1:30 The city
12:05 Dinner by the sea
```

```sh
bin/cw run video.timeline.chapters trip.mp4 --chapters chapters.txt -o trip-chapters.mp4
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

VLC, QuickTime, Plex, Jellyfin and most television boxes then show the names and
jump from one to the next. Picture and sound are copied as they are, so it takes
seconds even for a film, and nothing gets worse.

- You can use a whole description as the list. Lines that do not start with a
  time are skipped.
- If the first chapter starts later than 0:00, a chapter named Start is added.
- A new list replaces chapters that the file already has.
- MP4, MOV, MKV and WebM hold chapters. Other files become an MKV.

YouTube ignores chapters inside the file and reads the description instead. It
wants at least three of them, each 10 seconds or longer, starting at 0:00. The
result tells you with `works_on_youtube` whether your list fits.

To find good times, `video.analyze.detect-scenes` lists where the picture
changes, and `audio.transcribe.subtitles` shows what is said when.
