# Give a set of photos one look

Pick the photo whose colours you like best, and give them to the others. It
works for product photos from different days, for a feed that should look like
one series, or to borrow the mood of a film still.

```sh
bin/cw run image.color.match photo.jpg --reference favourite.jpg -o matched.png
bin/cw run image.color.match photo.jpg --reference sunset.jpg --strength 0.6 -o softer.png
```

On Windows, use `bin\cw.cmd` instead of `bin/cw`.

- `method`: `balanced` shifts all colours together and stays natural even when
  the two pictures show different things. `exact` copies how often every shade
  appears. Use it for several shots of the same thing in different light.
- `strength`: lower it when the result feels too strong. About 0.5 to 0.7 is
  often right when the reference is far from the photo.
- `keep_brightness`: change only the colours, and leave light and shadow alone.

Transparent areas stay transparent, and their hidden colours do not count. The
result is an 8-bit PNG with the photo’s size and RGB colour profile. For video, use `video.color.match-look`.

The whole picture is matched at once. If the reference shows a large blue sky
and your photo has none, some of that blue moves into it: crop the reference to
the part whose colours you want.
