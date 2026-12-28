# Put a document on your letterhead

Design the letterhead in any program and export it as a PDF. If the following
pages should look plainer, make that the second page of the same file.

```sh
bin/cw run document.pdf.letterhead offer.pdf --letterhead letterhead.pdf -o offer-final.pdf
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

Text, links and form fields of the document stay as they are, and the design is
stored only once, so a long document hardly grows.

- `following_pages`: `auto` uses the second page of the design when there is
  one, and otherwise the first page again. `same` repeats the first page,
  `plain` leaves the following pages empty.
- `placement`: the design normally lies behind the text. If it does not show,
  the document has a white background of its own, as some web pages and
  spreadsheets do. Then use `on-top`, with a design that leaves the middle empty.
- `pages`: only some pages, such as `1` or `2-4`. The first of them gets page 1
  of the design.

If the paper sizes differ, such as Letter and A4, the design keeps its shape and
is centred. Leave enough room at the top and bottom of your document: the text
is not moved.

Links in the letterhead are drawn but cannot be clicked. To put words such as
DRAFT across the pages, use `document.pdf.watermark`.
