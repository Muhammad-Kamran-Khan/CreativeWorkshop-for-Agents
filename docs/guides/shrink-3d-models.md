# Shrink a 3D model

```bash
bin/cw run 3d.format.optimize model.glb -o tidy.glb
bin/cw run 3d.format.compress model.glb --level high -o small.glb
```

Use a self-contained GLB, a glTF with embedded buffers and images, or an OBJ without a separate material library. For models that reference other files, export a GLB with embedded textures first. Both operations keep named nodes and materials.

Compressed files use `EXT_meshopt_compression`. Load them in a viewer that has a meshopt decoder. Other
mesh utilities here may not open them, so compress as the last step.
