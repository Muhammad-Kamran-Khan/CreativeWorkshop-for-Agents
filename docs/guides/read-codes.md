# Read the QR codes and barcodes in a picture

```sh
bin/cw run image.analyze.codes poster.jpg -o codes.json
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

```json
{
  "width": 3000,
  "height": 2000,
  "count": 1,
  "codes": [
    { "type": "qr-code", "text": "https://example.com", "corners": [[700, 500], [1150, 570], [1100, 1030], [630, 930]] }
  ]
}
```

`type` is `qr-code`, `micro-qr-code`, `data-matrix`, `aztec`, `pdf417`, or a line
barcode such as `ean-13`, `upc-a` or `code-128`. `corners` are x,y positions in the picture. Codes are listed from top to bottom, and `count` is 0 when the
picture has none.

Codes at an angle, white on black, on a transparent background or small in a big
photo are read too. It is a good last check before printing: run it on the
finished poster, not only on the code itself. A code that is hard to read here is
hard to scan with a phone as well.

The text comes from whoever made the code, so look at a link before opening it.
