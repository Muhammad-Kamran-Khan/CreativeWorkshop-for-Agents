# Split a PDF into chapters

Use the bookmarks in a manual to export separate chapters without counting pages.

```sh
bin/cw run document.pdf.split-bookmarks conformance/fixtures/document/sample.pdf -o chapters.zip
```

The ZIP contains **0001 - CreativeWorkshop.pdf** and **0002 - Page Two.pdf**.
The accompanying `manifest.json` lists the original titles and inclusive page
numbers, starting at 1. In each PDF, the bookmarks point to pages in that file.

- By default, only top-level bookmarks start new files. Use `--depth 2` to
  split at subsections as well.
- Pages before the first chapter become a front matter file. Chapters follow
  page order. Multiple bookmarks on one page share a file and keep their titles.
- Splitting works on whole pages. Bookmark destinations point to the page,
  not a specific line. Links to other chapters cannot follow the split.
- Use a flat, unsigned PDF without forms or attachments. If your PDF has
  headings but no bookmarks, [create the bookmarks first](pdf-bookmarks.md).
