# Join photos into a panorama

Stand on one spot, turn a little for each photo and let every photo share about
a third of its view with the one before. The order of the files does not matter.

```sh
bin/cw run image.composite.panorama left.jpg --following middle.jpg --extra-images "right.jpg,far-right.jpg" -o wide.png
```

On Windows, use `bin\\cw.cmd` instead of `bin/cw`.

| Setting | Default | What it changes |
| --- | --- | --- |
| `kind` | `view` | Use `flat` for a poster, map or drawing scanned in parts, or a wall photographed while walking along it. |
| `edges` | `crop` | Joined photos have wavy edges. `crop` cuts to the largest full rectangle; `transparent` and `black` keep everything. |

Photos taken upright are turned the way your phone shows them, and the colour
profile stays when all photos have the same one.

If a photo does not overlap with the others, the run stops and names it, so a
part of the view never goes missing unnoticed. Things that move between two
photos, such as people and cars, can show twice or be cut at the seam.
