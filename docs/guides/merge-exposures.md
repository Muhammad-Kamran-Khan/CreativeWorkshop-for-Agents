# Merge dark and bright photos of one view

A camera cannot show a dark room and the garden behind its window in one photo.
Take the view two or more times, once for the bright parts and once for the dark
ones (exposure bracketing, or AEB, does this for you), and merge them.

```sh
bin/cw run image.composite.merge-exposures normal.jpg --following dark.jpg --extra-images bright.jpg -o merged.png
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

| Setting | Default | What it changes |
| --- | --- | --- |
| `align` | `true` | Lines up photos taken by hand and trims the thin edges they do not share. Turn it off for a tripod to keep the full size. |
| `contrast` | `1` | How much the photo with the clearest detail wins at each place. |
| `color` | `1` | How much the photo with the strongest colours wins at each place. |

Use photos with matching dimensions and color profiles. The merged PNG works on standard screens. People, leaves and cars that move between the photos can
show faintly more than once.
