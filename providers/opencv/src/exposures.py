"""Merge dark and bright photos of one view into a picture that shows both, by exposure fusion (Mertens et al.)."""
import os

import cv2
import numpy as np

import photos

LOOK = 1600         # hand shake is measured on copies of at most this many pixels: as exact, and far quicker


class Unsuitable(ValueError):
    """Readable photos that are not exposures of one view."""


def _outline(picture, scale):
    """Edges of a picture at an even brightness, so that a dark and a bright photo of one thing look alike."""
    gray = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.createCLAHE(4, (8, 8)).apply(gray)


def _steadied(pictures):
    """Move, turn and scale every photo onto the middle one, as a camera held by hand never stays still.
    Returns the photos and the area that all of them cover."""
    height, width = pictures[0].shape[:2]
    scale, order = min(1.0, LOOK / max(height, width)), np.argsort([picture.mean() for picture in pictures])
    middle = int(order[len(order) // 2])
    finder, matcher = cv2.SIFT_create(4000), cv2.BFMatcher()
    points, marks = finder.detectAndCompute(_outline(pictures[middle], scale), None)
    covered, result = np.full((height, width), 255, np.uint8), []
    for n, picture in enumerate(pictures):
        if n == middle:
            result.append(picture)
            continue
        others, theirs = finder.detectAndCompute(_outline(picture, scale), None)
        pairs = matcher.knnMatch(theirs, marks, k=2) if theirs is not None and marks is not None else []
        good = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance]
        shift = inliers = None
        if len(good) >= 12:
            cv2.setRNGSeed(0)
            shift, inliers = cv2.findHomography(np.float32([others[m.queryIdx].pt for m in good]),
                                                np.float32([points[m.trainIdx].pt for m in good]), cv2.RANSAC, 2.5)
        if shift is None or inliers.sum() < 12:
            result.append(picture)          # too dark, bright or plain to compare: leave it where it is
            continue
        grow = np.diag([scale, scale, 1.0])
        shift = np.linalg.inv(grow) @ shift @ grow
        corners = np.float32([[[0, 0]], [[width, 0]], [[width, height]], [[0, height]]])
        moved = cv2.perspectiveTransform(corners, shift)
        if np.abs(moved - corners).max() > 0.15 * max(height, width):
            raise Unsuitable("the photos do not show the same view: the camera moved too far between them")
        if np.abs(moved - corners).max() < 1:       # from a tripod: do not soften or trim it for nothing
            result.append(picture)
            continue
        result.append(cv2.warpPerspective(picture, shift, (width, height), flags=cv2.INTER_CUBIC,
                                          borderMode=cv2.BORDER_REPLICATE))
        covered &= cv2.warpPerspective(np.full((height, width), 255, np.uint8), shift, (width, height),
                                       flags=cv2.INTER_NEAREST)
    return result, covered


def _trim(covered):
    """The box inside the thin uncovered edges that steadying leaves."""
    filled = covered == 255
    top, left, (bottom, right) = 0, 0, filled.shape
    while bottom - top > 2 and right - left > 2:
        sides = {"top": filled[top, left:right], "bottom": filled[bottom - 1, left:right],
                 "left": filled[top:bottom, left], "right": filled[top:bottom, right - 1]}
        worst = min(sides, key=lambda side: sides[side].mean())
        if sides[worst].all():
            break
        top, left = top + (worst == "top"), left + (worst == "left")
        bottom, right = bottom - (worst == "bottom"), right - (worst == "right")
    return slice(top, bottom), slice(left, right)


def merge(paths, settings, out_dir):
    if len(paths) < 2:
        raise Unsuitable("merging needs at least two photos of the same view")
    loaded = [photos.read(path) for path in paths]
    profiles = {icc for _, icc in loaded}
    if len(profiles) != 1:
        raise Unsuitable("export all exposures with the same colour profile before merging")
    pictures = [picture for picture, _ in loaded]
    sizes = {picture.shape[:2] for picture in pictures}
    if len(sizes) > 1:
        raise Unsuitable("the photos must have one size, not " +
                         ", ".join(sorted(f"{width}x{height}" for height, width in sizes)))
    if settings.get("align", True):
        pictures, covered = _steadied(pictures)
        rows, columns = _trim(covered)
        pictures = [np.ascontiguousarray(picture[rows, columns]) for picture in pictures]
    fusion = cv2.createMergeMertens(float(settings.get("contrast", 1)), float(settings.get("color", 1)), 1.0)
    # Parallel summation can round a channel differently for the same three exposures.
    threads = cv2.getNumThreads()
    try:
        cv2.setNumThreads(1)
        merged = fusion.process(pictures)
    finally:
        cv2.setNumThreads(threads)
    merged = np.rint(np.clip(np.nan_to_num(merged), 0, 1) * 255).astype(np.uint8)
    out = os.path.join(out_dir, "merged.png")
    photos.write(out, merged, profiles.pop())
    return {"path": out, "format": "png", "props": {"width": merged.shape[1], "height": merged.shape[0],
                                                    "photos": len(paths), "format": "png"}}
