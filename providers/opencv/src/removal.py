"""Take something that moves through a shot out of it, and show what is really behind it.

Every frame is lined up with the frame where the box was marked. What most frames agree on is the background, and
what differs from it inside the box is followed. The hole is filled with the background seen in the other frames,
so nothing is made up. If too much of it is never seen, the shot is refused.
"""
import os
import re
import tempfile

import cv2
import numpy as np
from surface import Clip, Lost, encode

LONGEST = 30           # seconds
WORK_SIDE = 854        # things are followed at this size; the filling is done at full size
SAMPLES = 45           # frames that vote on the background
FEWEST = 30            # points that must agree on how the camera moved
UNSEEN = 0.02          # share of the hole that may be guessed, for specks between sightings
CROWD = 1.6            # times its usual size: it has run into something else that moves
LOOK = {"winSize": (21, 21), "maxLevel": 4}


class Unsuitable(Exception):
    pass


class Crowded(Unsuitable):
    pass


def area(text, size, display_width):
    """Two opposite corners of a box, as x,y pairs. Up to 1 they are shares of the picture, otherwise pixels."""
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if len(numbers) != 4:
        raise ValueError(f"expected 2 corners as x,y pairs, got {len(numbers)} numbers")
    box = np.float64(numbers).reshape(2, 2)
    if np.abs(box).max() <= 1:
        box *= size
    else:
        box[:, 0] *= size[0] / display_width
    low, high = np.clip(box.min(0), 0, size), np.clip(box.max(0), 0, size)
    if (high - low).min() < 0.005 * max(size):
        raise ValueError("the box is outside the picture or too small")
    return np.concatenate([low, high])


class Stack:
    """Pictures of one size kept on disk, because a shot does not fit in a small memory."""

    def __init__(self, path, shape):
        self.file, self.shape, self.count = open(path, "w+b"), shape, 0
        self.stride = int(np.prod(shape))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.file.close()

    def add(self, picture):
        self.file.seek(self.count * self.stride)
        self.file.write(picture.tobytes())
        self.count += 1

    def rows(self, i, top, bottom):
        """A band of picture i."""
        row = self.stride // self.shape[0]
        self.file.seek(i * self.stride + top * row)
        return np.frombuffer(self.file.read((bottom - top) * row), np.uint8).reshape(-1, *self.shape[1:])

    def __getitem__(self, i):
        return self.rows(i, 0, self.shape[0])


def agreed(stack):
    """The middle value of each point over the pictures that show it, and how many do. The fourth channel says which."""
    height, width = stack.shape[:2]
    middle, seen = np.zeros((height, width, 3), np.uint8), np.zeros((height, width), np.uint8)
    for top in range(0, height, 32):
        bottom = min(height, top + 32)
        band = np.stack([stack.rows(i, top, bottom) for i in range(stack.count)])
        shown = band[..., 3] > 0
        votes = shown.sum(0)
        values = np.where(shown[..., None], band[..., :3], 255)
        values.sort(axis=0)                       # those that do not show it are last, and never reached
        low, high = np.maximum(votes - 1, 0) // 2, votes // 2
        pick = [np.take_along_axis(values, np.minimum(n, len(band) - 1)[None, ..., None], 0)[0].astype(np.uint16)
                for n in (low, high)]
        middle[top:bottom], seen[top:bottom] = (pick[0] + pick[1] + 1) // 2, votes
    return middle, seen


def movement(a, b):
    """The 3x3 map from picture a to picture b that most of the background agrees on."""
    points = cv2.goodFeaturesToTrack(a, 1500, 0.005, 7)
    if points is None or len(points) < FEWEST:
        raise Lost("there is too little detail in the background")
    there, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, points, None, **LOOK)
    back, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, there, None, **LOOK)
    good = (ok.ravel() > 0) & (ok2.ravel() > 0) & (np.abs(back - points).max((1, 2)) < 1)
    if good.sum() < FEWEST:
        raise Lost("the picture changes too much")
    move, agree = cv2.findHomography(points[good], there[good], cv2.RANSAC, 2)
    if move is None or agree.sum() < FEWEST or agree.mean() < 0.4:
        raise Lost("the background does not move as one")
    return move


def line_up(frames, start, fps):
    """One map per frame, from the marked frame to that frame."""
    def gray(i):
        return cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)

    marked = gray(start)
    moves = [None] * frames.count
    moves[start] = np.eye(3)
    for step, end in ((1, frames.count), (-1, -1)):
        before = marked
        for i in range(start + step, end, step):
            now = gray(i)
            try:
                move = movement(before, now) @ moves[i - step]
            except Lost as exc:
                raise Lost(f"{exc} at {i / fps:.2f} s") from None
            try:       # directly against the marked frame as well, so that small errors do not add up
                level = cv2.warpPerspective(now, move, now.shape[::-1], flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
                move = move @ movement(marked, level)
            except Lost:
                pass                                # too far from the marked frame to compare
            moves[i], before = move / move[2, 2], now
    return moves


class Follower:
    """Finds the thing in the box in every frame, as what differs from the background and moves with it."""

    def __init__(self, frames, maps, plate, fps):
        self.frames, self.maps, self.plate, self.fps = frames, maps, plate, fps
        self.size = frames.shape[1], frames.shape[0]
        self.unit = max(self.size) / WORK_SIDE
        self.least = 60 * self.unit ** 2
        every = max(1, frames.count // 12)
        noise = np.median([np.median(self.differs(i)) for i in range(0, frames.count, every)])
        self.clear = max(14, 5 * noise)

    def round(self, radius):
        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(radius * self.unit) * 2 + 1,) * 2)

    def differs(self, i):
        """How far each point is from the background, whether or not the light has changed."""
        width, height = self.size
        now = self.frames[i].astype(np.float32)
        usual = cv2.warpPerspective(self.plate, self.maps[i], self.size, flags=cv2.INTER_LINEAR).astype(np.float32)

        def wide(picture):
            small = cv2.resize(picture, (max(1, width // 8), max(1, height // 8)), interpolation=cv2.INTER_AREA)
            return cv2.resize(cv2.GaussianBlur(small, (0, 0), max(self.size) / 96), self.size)

        light = np.clip((wide(now) + 8) / (wide(usual) + 8), 0.7, 1.4)
        return cv2.GaussianBlur(np.minimum(np.abs(now - usual * light).max(2), np.abs(now - usual).max(2)), (0, 0), 1.5)

    def patches(self, there):
        there = cv2.morphologyEx(there.astype(np.uint8), cv2.MORPH_OPEN, self.round(1))
        there = cv2.morphologyEx(there, cv2.MORPH_CLOSE, self.round(7))
        _, names, about, _ = cv2.connectedComponentsWithStats(there)
        sizes = about[:, 4].copy()
        sizes[0] = 0                                # the background itself
        return names, sizes

    def pick(self, i, near, share, local):
        """Find the patches within the area to look in, and estimate their size."""
        away = self.differs(i)
        names, sizes = self.patches(away > self.clear)
        within = np.bincount(names[near > 0], minlength=len(sizes))
        chosen = (sizes >= self.least) & (within > share * sizes)
        mask = chosen[names].astype(np.uint8) & near
        # In the narrower search, a distant patch grazing the search area has limited weight.
        counted = np.minimum(sizes, 2 * within) if local else sizes
        whole = int(counted[chosen].sum())
        if mask.any():         # parts that hardly differ from what is behind them, next to parts that clearly do
            around = cv2.dilate(mask, self.round(12)) & near if local else near
            names, sizes = self.patches((away > 0.55 * self.clear) & (around > 0))
            touches = np.bincount(names[cv2.dilate(mask, self.round(3)) > 0], minlength=len(sizes)) > 0
            edge = (touches & (sizes >= self.least))[names].astype(np.uint8)
            mask |= (edge & around) if local else edge
        return mask, whole

    def follow(self, start, box):
        try:
            return self._follow(start, box, local=False)
        except Crowded:
            # A moving subject can drag nearby changes along with it. Track tighter and check again.
            return self._follow(start, box, local=True)

    def _follow(self, start, box, local):
        masks = [None] * self.frames.count
        near = np.zeros(self.size[::-1], np.uint8)
        x0, y0, x1, y1 = np.rint(box).astype(int)
        near[y0:y1, x0:x1] = 1
        first, whole = self.pick(start, near, 0.5, local)
        if not first.any():
            raise Unsuitable("nothing that moves was found in the box")
        masks[start] = first
        for step, end in ((1, self.frames.count), (-1, -1)):
            self._walk(masks, start, step, end, whole, local)
        return self._together(masks)

    def _walk(self, masks, start, step, end, whole, local):
        last, speed, middle = masks[start], np.zeros(2), _middle(masks[start])
        spans, wholes, missing, crowded = [cv2.boundingRect(last)[2:]], [whole], 0, 0
        for i in range(start + step, end, step):
            usual = np.median(wholes[-9:])
            camera = self.maps[i] @ np.linalg.inv(self.maps[i - step])
            still = cv2.perspectiveTransform(middle[None, None], camera)[0, 0]      # where it is if it stopped
            shift = np.array([[1, 0, speed[0]], [0, 1, speed[1]], [0, 0, 1.0]]) @ camera
            guess = cv2.warpPerspective(last, shift, self.size, flags=cv2.INTER_NEAREST)
            near = cv2.dilate(guess, self.round(14 + 3 * missing))
            reach = 0.75 * (np.median(spans[-9:], axis=0) * 1.15 + (8 + 3 * missing) * self.unit)
            gate = np.zeros_like(near)
            cv2.rectangle(gate, *(tuple(int(v) for v in still + speed + side * reach) for side in (-1, 1)), 1, -1)
            mask, whole = self.pick(i, near & gate, 0.02, local)
            if mask.sum() < self.least:
                missing += 1
                middle = still + speed
                if not self._inside(middle, spans):
                    return                          # it left the picture
                if missing > self.fps:
                    raise Lost(f"lost sight of it at {(i - step * missing) / self.fps:.2f} s")
                last = masks[i] = guess
                continue
            x, y, w, h = cv2.boundingRect(mask)
            cut = x == 0 or y == 0 or x + w == self.size[0] or y + h == self.size[1]      # more of it comes into view
            crowded = crowded + 1 if not cut and whole > CROWD * usual else 0
            if crowded > 1 or crowded and i + step == end:
                raise Crowded(f"it runs into something else that moves, or stands in one place for too long, at {i / self.fps:.2f} s")
            now = _middle(mask)
            speed = 0.6 * speed + 0.4 * (now - still)
            last, middle, missing = mask, now, 0
            masks[i] = mask
            if not crowded:
                spans.append((w, h))
                wholes.append(whole)

    def _inside(self, middle, spans):
        edge = 0.5 * np.median(spans[-9:], axis=0)
        return bool((middle > np.minimum(edge, 0.1 * np.array(self.size))).all()
                    and (middle < self.size - np.minimum(edge, 0.1 * np.array(self.size))).all())

    def _together(self, masks):
        """A part missed in one frame was usually seen in the frames around it."""
        full = list(masks)
        for i, mask in enumerate(masks):
            if mask is None or not mask.any():
                continue
            x, y, w, h = cv2.boundingRect(mask)
            votes = np.zeros_like(mask)
            for j in range(max(0, i - 3), min(len(masks), i + 4)):
                if j == i or masks[j] is None:
                    continue
                camera = self.maps[i] @ np.linalg.inv(self.maps[j])
                other = cv2.warpPerspective(masks[j], camera, self.size, flags=cv2.INTER_NEAREST)
                if not other.any():
                    continue
                x2, y2, w2, h2 = cv2.boundingRect(other)
                # lined up on the lower middle, which is there even when the top was missed
                shift = np.float32([[1, 0, x + w / 2 - x2 - w2 / 2], [0, 1, y + h - y2 - h2]])
                votes += cv2.warpAffine(other, shift, self.size, flags=cv2.INTER_NEAREST)
            full[i] = mask | (votes >= 2).astype(np.uint8)
        return full


def _middle(mask):
    y, x = np.nonzero(mask)
    return np.array([x.mean(), y.mean()])


def _canvas(maps, size):
    """Room for every frame, as seen from the marked one. Far ends of a long pan are left out."""
    width, height = size
    frame = np.float64([[[0, 0], [width, 0], [width, height], [0, height]]])
    ends = np.concatenate([cv2.perspectiveTransform(frame, np.linalg.inv(move))[0] for move in maps])
    low = np.floor(np.maximum(ends.min(0), [-width, -height]))
    high = np.ceil(np.minimum(ends.max(0), [2 * width, 2 * height]))
    return low, tuple(int(v) for v in high - low)


def _flat(picture, move, size, how):
    return cv2.warpPerspective(picture, move, size, flags=how | cv2.WARP_INVERSE_MAP)


def _shown(size, hole):
    """255 where a frame shows the background, 0 where the hole hides it."""
    return np.full(size[::-1], 255, np.uint8) if hole is None else np.where(hole > 0, 0, 255).astype(np.uint8)


def fill(picture, plate, known, move, hole, unit):
    """The picture with the hole showing the background, in the place and the light of what surrounds the hole.

    Where the background is not known, the surroundings say nothing about it.
    """
    height, width = picture.shape[:2]
    behind = cv2.warpPerspective(plate, move, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    small = hole.shape[1], hole.shape[0]
    now, usual = (cv2.resize(p, small, interpolation=cv2.INTER_AREA) for p in (picture, behind))
    real = cv2.resize(cv2.warpPerspective(known, move, (width, height), flags=cv2.INTER_NEAREST), small,
                      interpolation=cv2.INTER_AREA) == 255
    free = cv2.dilate(np.maximum(hole > 0, ~real).astype(np.uint8), np.ones((int(5 * unit) * 2 + 1,) * 2, np.uint8)) == 0
    free = free.astype(np.float32)[..., None]
    blur = 14 * unit

    def around(values):
        """Carried from outside the hole into it, from further away where nothing is near."""
        layers = np.dstack([values * free, free])
        total = 0
        for reach, weight in ((1, 1.0), (4, 1e-3), (16, 1e-6)):
            less = max(1, int(blur * reach / 4))                  # wide blurs are done on a smaller picture
            tiny = tuple(max(1, round(side / less)) for side in small)
            wide = cv2.GaussianBlur(cv2.resize(layers, tiny, interpolation=cv2.INTER_AREA), (0, 0), blur * reach / less)
            total = total + weight * cv2.resize(wide, small, interpolation=cv2.INTER_LINEAR)
        return total[..., :-1] / np.maximum(total[..., -1:], 1e-12)

    # one flat map misses a pavement in front of a wall by a pixel or two
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(
        cv2.cvtColor(now, cv2.COLOR_BGR2GRAY), cv2.cvtColor(usual, cv2.COLOR_BGR2GRAY), None)
    flow[np.abs(flow).max(2) > 6 * unit] = 0
    nudge = cv2.resize(around(flow), (width, height)) * np.float32([width / small[0], height / small[1]])
    light = (around(now.astype(np.float32)) + 4) / (around(usual.astype(np.float32)) + 4)
    light = cv2.resize(np.clip(light, 0.6, 1.6).astype(np.float32), (width, height))
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    behind = cv2.remap(behind, x + nudge[..., 0], y + nudge[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    soft = cv2.GaussianBlur(cv2.dilate(hole, np.ones((int(2 * unit) * 2 + 1,) * 2, np.uint8)).astype(np.float32), (0, 0), 1.6 * unit)
    soft = np.clip(cv2.resize(np.maximum(soft, hole), (width, height)), 0, 1)[..., None]
    return np.clip(picture * (1 - soft) + behind * light * soft + 0.5, 0, 255).astype(np.uint8)


def remove(path, settings, out_dir):
    clip = Clip(path)
    box = area(settings["box"], clip.size, clip.display_width)
    scale = min(1.0, WORK_SIDE / max(clip.size))
    small = tuple(max(1, round(side * scale)) for side in clip.size)
    grow = np.diag([small[0] / clip.size[0], small[1] / clip.size[1], 1.0])
    with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
        with Stack(os.path.join(tmp, "frames"), (small[1], small[0], 3)) as frames:
            for picture in clip:
                if frames.count >= LONGEST * clip.fps + 1:
                    raise ValueError(f"this video is longer than {LONGEST} seconds; trim it to the shot first")
                frames.add(cv2.resize(picture, small, interpolation=cv2.INTER_AREA))
            count = frames.count
            start = round(settings["at"] * clip.fps)
            if start >= count:
                raise ValueError(f"the box is marked at {settings['at']} s but the video ends at {count / clip.fps:.2f} s")
            moves = line_up(frames, start, clip.fps)
            low, size = _canvas(moves, small)
            corner = np.array([[1, 0, low[0]], [0, 1, low[1]], [0, 0, 1.0]])
            maps = [move @ corner for move in moves]              # from the canvas to each frame
            votes = sorted({int(i) for i in np.linspace(0, count - 1, min(SAMPLES, count)).round()})
            with Stack(os.path.join(tmp, "first"), (size[1], size[0], 4)) as first:
                for i in votes:
                    first.add(np.dstack([_flat(frames[i], maps[i], size, cv2.INTER_CUBIC),
                                         _flat(_shown(small, None), maps[i], size, cv2.INTER_NEAREST)]))
                plate, _ = agreed(first)
            follower = Follower(frames, maps, plate, clip.fps)
            masks = follower.follow(start, box * np.tile(np.diag(grow)[:2], 2))
        room = follower.round(6 + settings["margin"] * WORK_SIDE)
        holes = [None if mask is None or not mask.any() else cv2.dilate(mask, room) for mask in masks]

        big = tuple(int(np.ceil(side / scale)) for side in size)
        full = np.diag([size[0] / big[0], size[1] / big[1], 1.0])
        large = [np.linalg.inv(grow) @ move @ full for move in maps]
        wanted = np.zeros(size[::-1], bool)
        for move, hole in zip(maps, holes, strict=True):
            if hole is not None:
                wanted |= _flat(hole, move, size, cv2.INTER_NEAREST) > 0
        with Stack(os.path.join(tmp, "votes"), (big[1], big[0], 4)) as ballots:
            chosen = set(votes)
            for i, picture in enumerate(clip):
                if i in chosen:
                    cover = _flat(_shown(small, holes[i]), maps[i], size, cv2.INTER_NEAREST)
                    ballots.add(np.dstack([_flat(picture, large[i], big, cv2.INTER_CUBIC),
                                           cv2.resize(cover, big, interpolation=cv2.INTER_NEAREST)]))
            plate, seen = agreed(ballots)
        never = (cv2.resize(seen, size, interpolation=cv2.INTER_NEAREST) < 2) & wanted
        if never.sum() > UNSEEN * wanted.sum():
            raise Unsuitable(f"{100 * never.sum() / wanted.sum():.0f}% of the background behind it is never visible in this shot")
        near = cv2.resize(cv2.dilate(wanted.astype(np.uint8), np.ones((9, 9), np.uint8)), big, interpolation=cv2.INTER_NEAREST)
        gaps = ((seen < 2) & (near > 0)).astype(np.uint8)         # specks, and the very edge of the picture
        if gaps.any():
            plate = cv2.inpaint(plate, cv2.dilate(gaps, np.ones((3, 3), np.uint8)), 3, cv2.INPAINT_TELEA)
        known = np.where(seen < 2, 0, 255).astype(np.uint8)

        def finished():
            for i, picture in enumerate(clip):
                yield picture if holes[i] is None else fill(picture, plate, known, large[i], holes[i], follower.unit)

        return encode(clip, path, finished(), count, tmp, out_dir)
