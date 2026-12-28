# Review duplicate photos before organizing an album

Put the photos in a ZIP, keeping subfolders if you wish. Try the included
album first.

```sh
bin/cw run image.analyze.duplicates conformance/fixtures/archive/photos.zip -o report.json
```

The report groups **album/full.jpg** with its identical backup and a smaller
JPEG export. It leaves **other.png** under `unique` and lists **notes.txt**
under `skipped`. The ZIP is read in place. No files are extracted or deleted.

## Read the results

The reference is the largest image by pixel count, with ties broken by path.
It is a starting point for review, not a quality rating. Each match is compared
directly with that reference.

- **identical** means the files have matching SHA-256 digests.
- **similar** means the image structure, proportions and colors are close.
  Check these by eye before deleting anything. A crop or heavy edit can go
  undetected. Lower `--distance` from 6 for stricter matches. Even at zero,
  a visual match can differ from the reference file.

The scanner reads JPEG, PNG, GIF, BMP, TIFF, WebP, AVIF, JPEG 2000, PPM and TGA.
Use at most 2,000 files and 2 GiB uncompressed per ZIP. Give each entry a
distinct path. Encrypted entries, unreadable files, animations, multipage
images and photos above 100 MiB or 50 megapixels are skipped.
