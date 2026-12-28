# Turn SVG icons into an icon font

Put your SVG icons in one ZIP and get a font for your website or app.

```sh
bin/cw run vector.convert.icon-font icons.zip --name "My Icons" -o my-icons.zip
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

The file name becomes the icon's name, so `Arrow Left.svg` is `arrow-left`. If two folders hold an
icon with the same name, the folder is added: `solid-home` and `outline-home`.

The ZIP you get holds:

| File | What it is for |
| --- | --- |
| `my-icons.woff2`, `my-icons.ttf` | The font, for the web and for apps |
| `my-icons.css` | A class for each icon |
| `icons.json` | The code of each icon. Keep this one |
| `preview.html` | All icons on one page. Open it in a browser |

Keep the CSS and font files together and use an icon like this:

```html
<link rel="stylesheet" href="my-icons.css">
<button><i class="icon icon-home" aria-hidden="true"></i> Home</button>
```

It takes the size and colour of the text around it.

## Adding icons later

Each icon has a code, and apps often store that code. Pass the last `icons.json`, and icons keep the
code they had. New ones get a free code, and the code of a removed icon is not given away.

```sh
bin/cw run vector.convert.icon-font icons.zip --codes icons.json --name "My Icons" -o my-icons.zip
```

## Settings

| Setting | Default | What it changes |
| --- | --- | --- |
| `name` | `icons` | The name of the font and its files. |
| `prefix` | `icon` | The start of each class. With `ui` you write `ui ui-home`. |
| `trim` | `false` | Ignores the empty space around each drawing and makes them all equally large. Use it for icons from different places. |
| `ligatures` | `true` | Type `home` in this font, for example in a design app, and the icon appears. |

## What a font can show

An icon in a font has one colour.

- White on another colour becomes a hole, so a white check on a green circle still shows.
- Other colours and gradients become one. Faint shapes, under half opacity, are left out unless the whole icon is faint. The run names the icons this happens to.
- Photos, shadows and blurs are left out.
- Lettering needs its font on this computer, otherwise the run stops. Convert the text to outlines first.
