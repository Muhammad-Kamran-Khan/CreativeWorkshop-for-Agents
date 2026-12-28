# Find duplicate photos

Put your photos in a ZIP. You can keep the folders inside it.

```sh
bin/cw run image.organize.deduplicate holiday.zip -o holiday-checked/
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

The output folder contains two files.

- a report with every group of copies, the one to keep, and what was skipped
- a ZIP of the photos without their copies, untouched and under their own names

Your original ZIP stays intact. To compare files without making a new archive,
use [the duplicate photo report](duplicate-photos.md).

Use up to 2,000 entries and 2 GiB uncompressed. The new ZIP contains only
readable still photos up to 100 MiB and 50 megapixels each. Check the skipped
list for animations, encrypted entries and unreadable files. Hidden system files
are ignored. Keep the original archive until you have reviewed the results.

Copies are found by what they show, so a photo sent through a chat app, made smaller
or saved as WebP counts as the same photo. The copy with the most pixels is kept, and
of those the biggest file. A photo cropped to another shape counts as a photo of its
own, and so does one product in two colours.

| `likeness` | What counts as a copy |
| --- | --- |
| `strict` | The same photo saved again. |
| `normal` | Also strong compression and small edits. |
| `loose` | Also photos that look very similar, such as a burst. Check the report before you delete anything. |

`exact` in the report is true when two files are the same byte for byte.
