# Put two scripts into one font

Many Latin fonts have no Urdu, Arabic, Hindi or Greek letters, so an app falls back
to another font for them. Combine the two and one file does it all.

```sh
bin/cw run font.merge.combine Brand.ttf --other Urdu.ttf --family "Brand Urdu" -o brand-urdu.ttf
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

The main font supplies every character it already has. The other font fills the
gaps, including joining forms, ligatures and marks. This works best for separate
scripts. A word split across the two fonts can lose connections between letters.
Kerning, ligatures and vertical text work as they did in each font. Math layout is omitted.

| Setting | Default | What it changes |
| --- | --- | --- |
| `scale` | `1` | Size of the added letters. Try `1.15` when they look small beside the Latin ones. |
| `unicodes` | all | Takes only some characters, such as `U+0600-06FF,U+0750-077F` for Arabic and Urdu. |
| `family` | main font's | Name of the new font. Give it one, or it clashes with the installed main font. |
| `format` | `ttf` | `ttf` to install, `woff2` for a website. |

Variable fonts have to become one weight first, with `font.instance.static`. The
lines of text can get a little taller, so that no letter of either script is cut off.

Check that the licences of both fonts allow a changed copy. The combined font keeps the copyright
and licence texts of both. Fonts under the Open
Font License do, but some ask you to give the copy another name.
