# Build a 3D model from laser cut layers

This cuts a 3D model into flat slices of your material and lays them out on one
sheet. Cut them, stack them in order and glue them together.

```sh
bin/cw run 3d.format.slices bust.stl --height 180 --thickness 3 --sheet-width 600 -o layers.svg
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

- The drawing is in millimetres. Red lines are for cutting, blue numbers for
  engraving. Most laser programs assign them by colour.
- Measure your material. Wood sold as 3 mm is often 2.7 mm, and over 60 layers
  that is almost 2 cm.
- `height` is the height of the finished object. Leave it out to keep the size
  of the model, which works when it was drawn in millimetres.
- `up` is the direction to stack in. STL, 3MF and PLY files usually stand on z,
  GLB and OBJ files on y. Set it when the object comes out lying on its side.
- `sheet_width` is the width of your cutting bed. More layers go into the next
  row. For several sheets, move the rows apart in your laser program.

Layers are numbered from the bottom. The number sits in the widest part of a
layer, becomes smaller in thin parts, and is left out where it would not be
readable. If an outline is open or branches, the export stops before writing the sheet.

Each layer shows the model at half of its thickness, so the outside is as close
as steps allow. Thinner material gives smaller steps. A layer can consist of
several loose pieces, such as the legs of a chair: keep them together when you
take them off the bed.

The model has to be a closed solid. If it is not, run `3d.mesh.repair` first.
