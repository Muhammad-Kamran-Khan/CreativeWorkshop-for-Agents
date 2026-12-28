# Change the paper size of a PDF

```sh
bin/cw run document.pdf.resize-pages report.pdf --size a4 -o report-a4.pdf
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

Use it to print a US Letter file on A4, to give a file made of scans and slides one
paper size, or to make a small handout. Pages are scaled to fit and centred. Nothing
is stretched or cut off. Text stays text, and links, comments and bookmarks keep working.

| Setting | Default | What it changes |
| --- | --- | --- |
| `size` | `a4` | `a3`, `a4`, `a5`, `a6`, `letter`, `legal`, `tabloid`, or `custom` with `width` and `height` in millimetres. |
| `orientation` | `keep` | `keep` leaves wide pages wide. With a custom size it uses the width and height exactly as entered. `portrait` or `landscape` makes every page the same way up. |
| `turn` | `false` | Turns pages that lie the other way so that they fill the paper. Good for printing, less so for reading on a screen. |
| `pages` | all | Changes only some pages, such as `1-3,7`, `odd`, `even` or `l` for the last page. |

`changed_pages` in the result says how many pages have a new size.
