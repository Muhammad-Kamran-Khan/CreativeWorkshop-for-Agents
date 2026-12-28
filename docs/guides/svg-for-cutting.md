# Cut an SVG on a laser, CNC router or vinyl cutter

`vector.convert.dxf` turns an SVG into a DXF at its real size, which cutting and CAD programs can open. Try it from the repository root.

```sh
bin/cw run vector.convert.dxf conformance/fixtures/vector/mark.svg --width 80 -o badge.dxf
bin/cw run vector.convert.dxf conformance/fixtures/vector/mark.svg --cut around-shapes --layers single --kerf 0.15 -o sign.dxf
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

## What is cut

- `along-lines`, the default, is for drawings made for cutting. The machine follows the edge of every filled shape and the middle of every line, whatever its thickness. A dashed line stays dashed, for perforating.
- `around-shapes` is for logos and lettering. Overlapping shapes are joined, so script letters come out in one piece. Lines keep their thickness, and pure white creates holes in coloured artwork. In an all-white drawing, the white shapes are kept.

## Size

An SVG in millimetres or inches keeps its size, and pixels count as 96 to the inch. Some design apps write 72 to the inch, so check `width_mm` in the result and set `width` if it is off. The lower left corner of the artwork is at zero.

## Kerf

A laser burns away a thin strip, often 0.1 to 0.2 mm. With `kerf` set to its width, outlines move out and holes move in by half of it. A closed line inside another one is a hole, a closed line inside a hole is a part again, whatever their colours. Open lines do not move. Leave `kerf` at 0 if the cutting program already corrects for it.

## Layers

By default every colour gets a layer, so each can have its own speed and power. Use `--layers group` for the layers of the design app instead. Within the file, inner cuts come before the outline around them.

Lines whose ends are less than 0.05 mm apart are joined, and a line drawn twice on one layer is cut once. Two shapes side by side still each cut the edge they share.

## What cannot be cut

The run says what it left out. A photo inside the SVG has to be traced first with `image.vectorize.trace`. Lettering needs its font on this computer, otherwise the run stops: convert the text to outlines in the design app. If a program cannot read arcs, use `--curves lines`.
