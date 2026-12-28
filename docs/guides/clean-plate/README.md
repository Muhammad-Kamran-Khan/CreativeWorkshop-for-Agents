# Remove a moving obstruction from a locked shot

`image.composite.clean-plate`

Recover a static background from three aligned frames with moving distractions.

| Input · 320 × 192 | Result · 320 × 192 |
| --- | --- |
| ![Clean plate input](image.png) | ![Clean plate result](output.png) |

The red block moves from left to right across three frames. The output recovers both tree lines and the hillside because the background is visible at least twice at every position.

## Additional inputs

| Middle | Last |
| --- | --- |
| ![Middle for Clean plate](middle.png) | ![Last for Clean plate](last.png) |

- `--middle` Second view at a different instant.
- `--last` Third view at a different instant.

Use the same pixel dimensions for every input.

## Reproduce the example

Run from the root of a CreativeWorkshop checkout containing this utility. On Windows replace `bin/cw` with `bin\cw.cmd`. The command writes an 8-bit PNG in the working directory.

~~~sh
bin/cw run image.composite.clean-plate docs/guides/clean-plate/image.png --middle docs/guides/clean-plate/middle.png --last docs/guides/clean-plate/last.png -o result.png
~~~

Compare `result.png` with the included [reference output](output.png). All inputs are synthetic test fixtures.

## Controls

| Setting | Default | Accepted values | Effect |
| --- | --- | --- | --- |
| `--tolerance` | `0.035` | 0 to 0.5 | Color distance for averaging a consistent group. |

## When to adjust the settings

If an object stays in place in two frames, replace one of those frames. Increasing tolerance can blend noise but cannot reveal a hidden background.

Lock the camera and exposure. Every pixel must show the background in at least two of the three opaque stills. The tool does not align images. It converts the other frames to the first frame’s RGB profile and keeps its print resolution.

When two frames agree on a pixel, the result keeps that color exactly. Otherwise, the tool chooses the observed RGB sample with the smallest total distance to the other two. Ties favor the earlier frame. At zero tolerance only that sample is used. Otherwise the tool averages all samples within the tolerance of that color, measured as the mean absolute channel difference on a 0 to 1 scale.

## Regression tests

After the first run, use the provider environment. On Windows replace `bin/python` with `Scripts/python.exe`.

~~~sh
.cw/envs/scikit-image/bin/python -I providers/scikit-image/tests/test_adapter.py CleanPlateTests
~~~
