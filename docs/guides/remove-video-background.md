# Remove the background of a video

`video.segment.remove-background` cuts the people out of an ordinary video, without a green screen.

```sh
bin/cw run video.segment.remove-background talk.mp4 -o talk.webm
bin/cw run video.segment.remove-background talk.mp4 --transparent mov -o talk.mov
bin/cw run video.segment.remove-background talk.mp4 --color "#00B140" -o talk.mp4
bin/cw run video.segment.remove-background talk.mp4 --picture office.jpg -o talk.mp4
```

The first two are transparent: WebM for websites, MOV (ProRes 4444, large) for video editors. A colour or a picture
gives an ordinary MP4. The picture is scaled and cropped to fill the frame. The sound is kept.

## What to expect

- It finds people, drawn ones too, and usually what they hold or wear. A video without people is refused. Products
  and animals are not kept.
- Everyone in the picture is kept. In a crowd, the people further back can come out patchy.
- Fast movement, glass and thin things such as umbrella ribs can be cut away in part.
- Videos may be up to 5 minutes long. On a 4-core computer, a second of video takes a few seconds.

## Model and download

The first run downloads the [Robust Video Matting v1.0.0 model](https://github.com/PeterL1n/RobustVideoMatting/releases/tag/v1.0.0)
(15 MB, GPL-3.0) and verifies its checksum. A separate process runs it locally on the CPU.
