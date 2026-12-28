# Turn a photo into a relief or a lithophane

```sh
bin/cw run image.convert.relief portrait.jpg --kind lithophane --width 120 -o lithophane.stl
bin/cw run image.convert.relief emblem.png --depth 4 --base 2 --format 3mf -o emblem.3mf
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

- A `lithophane` looks rough by daylight. With a lamp or a window behind it, the
  photo appears. Dark parts are thicker, and the steps follow how plastic
  swallows light, so middle tones look right. Print it upright in white, with
  every layer filled (100 % infill).
- A `relief` raises the bright parts, for wood, wax, chocolate moulds or a coin.
  Use `invert` when dark lines should stand out, or for a mould.

A photo has light and shadow but no real depth, so a relief of a face shows
bright skin high and dark hair low. For a relief with true depth, make a depth
map first and use that as the picture:

```sh
bin/cw run image.analyze.depth portrait.jpg -o depth.png
bin/cw run image.convert.relief depth.png --depth 8 -o portrait.stl
```

| Setting | Default | What it changes |
| --- | --- | --- |
| `width` | 100 | Length of the longer side in millimetres |
| `depth` | 3 | Height above the plate. 2 to 3 mm suits a lithophane. |
| `base` | 0.8 | Thickness where the relief is lowest |
| `detail` | 400 | Points along the longer side. 400 points on 100 mm is a point every 0.25 mm, which is finer than most nozzles. |
| `smooth` | 0.5 | Raise it for grainy photos |

Transparent parts of a cutout stay flat. The back is flat and the solid is
closed, so slicing programs accept it without repair.
