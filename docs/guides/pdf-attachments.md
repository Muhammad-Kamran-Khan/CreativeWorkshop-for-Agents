# Put files inside a PDF

Send one file instead of five: the report, with its spreadsheet, its sources or
the machine-readable invoice inside.

```sh
bin/cw run document.pdf.attach report.pdf --file figures.xlsx --role data -o report-with-data.pdf
bin/cw run document.pdf.attach offer.pdf --file terms.pdf --extra-files "plan.dwg,photos.zip" --open-panel true -o offer-complete.pdf
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

Readers show the files in their attachments panel (the paper clip). To take them
out again, use `document.extract.attachments`.

- `role` says what the files are to the document. `data` stands behind its
  tables and charts, `source` is what it was made from, `alternative` is the
  same content in another form. Archives and invoice programs read this.
- `description` is a short note next to the files.
- `open_panel` shows the list as soon as somebody opens the PDF, so that nobody
  overlooks the files.

Two files with one name are both kept, the second as `report (2).csv`. A file
that is already inside under the same name is not stored twice. The name
`manifest.json` is reserved for the extraction report. A file with that name
is stored as `manifest (2).json`.

Phones and web browsers often do not show attachments, and some mail systems
block PDFs that contain programs. An e-invoice (ZUGFeRD, Factur-X) also needs
entries in the PDF's metadata that this does not write. Adding files breaks a
signature, so attach first and sign afterwards.
