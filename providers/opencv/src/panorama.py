"""Join overlapping photos into one wide picture with OpenCV's stitching pipeline."""
import os

import cv2
import numpy as np

import photos

KINDS = {"view": cv2.Stitcher_PANORAMA, "flat": cv2.Stitcher_SCANS}


class Unsuitable(ValueError):
    """Readable photos that do not form one picture."""


def inner_box(mask):
    """(left, top, right, bottom) of the largest upright rectangle without empty corners."""
    heights, best, box = np.zeros(mask.shape[1] + 1, int), 0, (0, 0, mask.shape[1], mask.shape[0])
    for y, row in enumerate(mask):
        heights[:-1] = np.where(row, heights[:-1] + 1, 0)
        stack = []
        for x, height in enumerate(heights.tolist()):
            start = x
            while stack and stack[-1][1] >= height:
                start, tall = stack.pop()
                if tall * (x - start) > best:
                    best, box = tall * (x - start), (start, y + 1 - tall, x, y + 1)
            stack.append((start, height))
    return box


def _crop(picture, mask):
    """Keep the largest filled rectangle, including narrow strips at full resolution."""
    if not mask.any():
        raise Unsuitable("the joined photos have no fully covered area. Try transparent edges")
    left, top, right, bottom = inner_box(mask)
    return picture[top:bottom, left:right]


def _check_alignment(status):
    if status != cv2.Stitcher_OK:
        raise Unsuitable("the photos overlap, but they do not line up into one picture")


def stitch(paths, settings, out_dir):
    if len(paths) < 2:
        raise Unsuitable("a panorama needs at least two photos")
    names = settings.get("_input_names") or [os.path.basename(path) for path in paths]
    loaded = [photos.read(path) for path in paths]
    pictures = [picture for picture, _ in loaded]
    cv2.setRNGSeed(0)           # matching draws random samples; the same photos must give the same picture
    stitcher = cv2.Stitcher_create(KINDS[str(settings.get("kind", "view"))])
    status = stitcher.estimateTransform(pictures)
    if status == cv2.Stitcher_ERR_NEED_MORE_IMGS:
        raise Unsuitable(f"these photos do not share enough of the same view to be joined: {', '.join(names)}")
    _check_alignment(status)
    used = {int(n) for n in np.ravel(stitcher.component())}
    left_out = [name for n, name in enumerate(names) if n not in used]
    if left_out:                # OpenCV joins the largest group that fits and says nothing about the rest
        raise Unsuitable(f"these photos do not overlap with the others: {', '.join(left_out)}")
    status, joined = stitcher.composePanorama(pictures)
    _check_alignment(status)
    edges = str(settings.get("edges", "crop"))
    if edges != "black":
        # White sheets joined the same way show which pixels a photo covers; the blending darkens the rim of the rest.
        status, sheet = stitcher.composePanorama([np.full_like(picture, 255) for picture in pictures])
        _check_alignment(status)
        if sheet.shape != joined.shape:
            raise Unsuitable("the photos overlap, but they do not line up into one picture")
        mask = sheet.min(axis=2) > 250
    if edges == "crop":
        joined = _crop(joined, mask)
    elif edges == "transparent":
        joined = np.dstack([joined, np.where(mask, 255, 0).astype(np.uint8)])
    out = os.path.join(out_dir, "panorama.png")
    profiles = {icc for _, icc in loaded}
    photos.write(out, joined, profiles.pop() if len(profiles) == 1 else None)
    return {"path": out, "format": "png", "props": {"width": joined.shape[1], "height": joined.shape[0],
                                                    "photos": len(paths), "format": "png"}}
