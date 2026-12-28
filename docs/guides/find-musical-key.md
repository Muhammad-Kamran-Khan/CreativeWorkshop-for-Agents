# Find the musical key of a song

Before mixing two tracks, layering a sample or choosing a backing loop, check which key each one is in.

```sh
bin/cw run audio.analyze.key song.mp3 -o key.json
```

On Windows use `bin\cw.cmd`. Any format the toolbox can decode works, including WAV, FLAC, MP3, OGG, M4A,
AAC and WMA. The result names the key and its Camelot code, the number and letter DJs use to find tracks
that mix well:

```json
{
  "key": "E♭",
  "scale": "major",
  "name": "E♭ major",
  "camelot": "5B",
  "confidence": 0.908,
  "scores": [
    {"name": "E♭ major", "camelot": "5B", "score": 0.908},
    {"name": "B♭ major", "camelot": "6B", "score": 0.715},
    {"name": "C minor", "camelot": "5A", "score": 0.708}
  ]
}
```

`scores` lists all 24 major and minor keys, best first, so you can see how close the runners-up are.
`duration_sec` and `sample_rate` describe the file that was read. Tracks whose Camelot codes share a
number, or differ by one with the same letter, usually sound good together.

`confidence` runs from 0 to 1. Above about 0.8 the track clearly sits in one key. Lower values mean the
music moves between keys, is mostly drums or speech, or has a single note with no chord to tell major from
minor. In that case the second key in `scores` is often the relative major or minor, or the key a fifth away.

The whole track counts, so a song that changes key part way through gets the key it spends most of its
time in. To check one section, cut it out first with `audio.edit.trim`. Recordings shorter than a second
and silent ones are refused with a clear message.
