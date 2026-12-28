# Turn a logo into an embroidery file

`vector.convert.embroidery` plans the stitches for an SVG logo or lettering and writes files for embroidery machines. Try it from the repository root.

```sh
bin/cw run vector.convert.embroidery conformance/fixtures/vector/mark.svg --width 60 -o badge.zip
bin/cw run vector.convert.embroidery conformance/fixtures/vector/mark.svg --width 60 --format pes --pull 0.3 -o badge-stretchy.zip
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

## What is in the ZIP

- `design.dst`, `.pes`, `.jef`, `.exp` and `.vp3`: the same stitches for different machines. Use `--format` for only one.
- `preview.svg`: every stitch, drawn as a thread. Open it in a browser before you sew.
- `threads.csv`: the colours in sewing order, with the length of thread each one needs. DST and EXP files hold no colours, and PES and JEF files use the nearest colour of the machine's own chart, so load the threads from this list.

The stitch preview and thread list include the short stitches that secure each thread. The totals count needle stitches, excluding jumps, trims and color changes. Machine software may count these commands differently.

## Size

Set `width` to the size on the fabric. A chest logo is often 80 to 100 mm wide. The design is centred in the hoop. Check that it fits, because many home machines stop at 100 x 100 mm. Letters should be at least 5 mm high, and lines about 1 mm wide.

## How it is sewn

- Shapes up to 7 mm wide, such as letters and outlines, get satin: long shiny stitches from edge to edge that follow the shape.
- Wider shapes are filled with rows of short stitches. `angle` sets their direction and `density` the distance between them.
- Lines thinner than about 0.4 mm become running stitches.
- Loose stitches go below everything first, to hold the fabric still. `--underlay false` leaves them out.
- A colour ends just below the one that lies on top of it, so thick layers do not pile up.

## Fabric

Thread pulls the fabric together, so every edge is sewn 0.2 mm further out. For T-shirts, fleece and knitwear try `--pull 0.3` or `0.4`. Use a stabiliser below the fabric, and always sew a test piece first.

## What to look out for

The run says what it left out. A plain shape behind the whole design counts as background and is not sewn, unless you add `--background sew`. Gradients become one colour, and a photo has to be traced first with `image.vectorize.trace`. Lettering needs its font on this computer, otherwise convert it to outlines in the design app.
