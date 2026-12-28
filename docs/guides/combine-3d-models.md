# Join, cut and overlap 3D models

```sh
bin/cw run 3d.mesh.boolean box.stl --tool logo.stl --operation cut --format stl -o engraved.stl
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

| `operation` | Result |
| --- | --- |
| `join` | Both models as one solid, without walls hidden inside. Slicers print it as one piece. |
| `cut` | The first model with the second one taken out of it: a hole, a slot or engraved letters. |
| `overlap` | Only the part that lies inside both. |

The models keep the position they have in their files. Shift the second one with
`move`, such as `--move "0,0,10"`, in the units of the models. `scale` changes its
size first: `--scale 1.02` cuts a hole with a little room for a printed part.

Colours stay, also on the walls of a cut, which take the colour of the second
model. Pictures on a surface become plain colours at its corners.

Both models must be closed solids. If one has holes, the run stops and says which;
`3d.mesh.repair` closes small ones. `models_touch` in the result is false when a cut
missed the first model.
