"""Candidate badminton lines in upright video pixels. Never a metric calibration.

The detector uses the spacing of the two service boxes and the paired singles
and doubles sidelines. Only a human can confirm orientation or court identity.
"""
from itertools import combinations

import cv2
import numpy as np


_X = np.array([0, .46/6.1, .5, 1-.46/6.1, 1])
_Y = np.array([0, .76/13.4, 4.72/13.4, 1-4.72/13.4, 1-.76/13.4, 1])
_CORNERS = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
_LINES = np.array([[[0, y], [1, y]] for y in _Y] +
                  [[[x, 0], [x, 1]] for x in _X if x != .5] +
                  [[[.5, 0], [.5, _Y[2]]], [[.5, _Y[3]], [.5, 1]]])


def _empty(reason):
    return dict(status="unavailable", verified=False, H=None, reason=reason, matches=[],
                coverage=[], visible_lines=[], inferred_lines=[])


def _work_image(image, sar):
    h, w = image.shape[:2]
    ratio = min(1., 1100/max(w*sar, h))
    width, height = max(1, round(w*sar*ratio)), max(1, round(h*ratio))
    return (cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA),
            np.array([width/w, height/h]))


def _stripes(image):
    # White or yellow, brighter on both sides of the stripe's normal. Avoid
    # treating one long edge of a wall or the frame border as a floor line.
    b, g, r = cv2.split(image)
    light = cv2.addWeighted(cv2.min(g, r), .7, b, .3, 0)
    pale = (g > 80) & (r > 75) & (np.abs(g.astype(float) - r) < 66)
    mask = np.zeros_like(light)
    for axis in [0, 1]:
        for radius in [3, 7, 12]:
            sides = cv2.max(np.roll(light, radius, axis), np.roll(light, -radius, axis))
            mask[(cv2.subtract(light, sides) > 20) & pale] = 255
    mask[:2] = mask[-2:] = mask[:, :2] = mask[:, -2:] = 0
    # Suppress stands, shutters and walls filled with repeated narrow bars.
    mask[cv2.blur(mask, (33, 33)) > 86] = 0
    return mask


def _lines(mask):
    """Return candidate transverse (v = au+b) and lengthwise (u = av+b) lines."""
    h, w = mask.shape
    n = max(24, int(max(w, h)*.052))
    raw = cv2.HoughLinesP(mask, 1, np.pi/720, max(16, n//2), minLineLength=n, maxLineGap=9)
    rows, sides = [], []
    if raw is None:
        return rows, sides
    segments = raw[:, 0].astype(float)
    lengths = np.linalg.norm(segments[:, 2:] - segments[:, :2], axis=1)
    for u, v, x, y in segments[np.argsort(-lengths)]:
        if max(v, y) < .19*h:
            continue
        if abs(y-v) < .24*abs(x-u):
            if len(rows) >= 12:
                continue
            a = (y-v)/(x-u)
            b = v-a*u
            if all(abs((a-p)*w/2+b-q) > 5 or abs(a-p) > .03 for p, q in rows):
                rows.append((a, b))
        elif abs(x-u) < 2.8*abs(y-v) and len(sides) < 16:
            a = (x-u)/(y-v)
            b = u-a*v
            if all(abs((a-p)*h*.72+b-q) > 6 or abs(a-p) > .05 for p, q in sides):
                sides.append((a, b))
    return sorted(rows, key=lambda row: -row[0]*w/2-row[1]), sorted(sides, key=lambda side: side[0]*h+side[1])


def _intersect(side, row):
    a, b = side
    p, q = row
    x = (a*q+b)/(1-a*p)
    return x, p*x+q


def _project(matrix, points):
    return cv2.perspectiveTransform(np.asarray(points, dtype=float).reshape(1, -1, 2),
                                    matrix)[0].reshape(np.shape(points))


def _plausible(matrix, w, h):
    if not np.isfinite(matrix).all() or np.any(_CORNERS @ matrix[2, :2] + matrix[2, 2] < .03):
        return False
    corners = _project(matrix, _CORNERS).astype(np.float32)
    return (cv2.isContourConvex(corners) and abs(cv2.contourArea(corners)) > .025*w*h and
            np.all(np.abs(corners) < [6*w, 6*h]))


def _hypotheses(mask, rows, sides):
    h, w = mask.shape
    heights = np.linspace(.25*h, h-2, 90)
    dilated = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    pairs = []
    for left, right in combinations(sides, 2):
        # Require the camera to look between the outer rails. A net and the
        # lines of an adjacent court can otherwise fit a sideways template.
        # Oblique and side views remain available through manual orientation.
        if left[0] > -.08 or right[0] < .08:
            continue
        x1 = left[0]*heights+left[1]
        x2 = right[0]*heights+right[1]
        if x2[-1]-x1[-1] < .25*w:
            continue
        xs = np.rint(x1[:, None]+(x2-x1)[:, None]*_X).astype(int)
        hits = (dilated[heights.astype(int)[:, None], xs.clip(0, w-1)] > 0) & (xs >= 0) & (xs < w)
        hits &= (x2-x1 > .10*w)[:, None]
        support = hits.sum(axis=0)
        if min(support[0], support[4]) < 6 or max(support[1], support[3]) < 8:
            continue
        pairs.append((support.sum(), left, right))
    indices = list(combinations(range(6), 2))
    for _, left, right in sorted(pairs, reverse=True)[:6]:
        points = np.float32([[_intersect(side, row) for side in (left, right)] for row in rows])
        for lower, upper in combinations(points, 2):
            width_low, width_high = lower[1, 0]-lower[0, 0], upper[1, 0]-upper[0, 0]
            if width_high < .10*w or width_low < .96*width_high:
                continue
            if min(lower[:, 1]-upper[:, 1]) < .08*h:
                continue
            base = cv2.getPerspectiveTransform(_CORNERS, np.float32([*lower, *upper[::-1]]))
            for i, j in indices:
                transform = base @ [[1, 0, 0], [0, 1/(_Y[j]-_Y[i]), -_Y[i]/(_Y[j]-_Y[i])], [0, 0, 1]]
                if transform[2, 2] < .12:
                    continue
                transform /= transform[2, 2]
                if _camera_like(transform, w, h) and _plausible(transform, w, h):
                    yield transform


def _camera_like(matrix, w, h):
    # Reject collapsed views where unrelated stripes would stack at the horizon.
    # The two ground axes should be approximately orthogonal after undoing K.
    z1, z2 = matrix[2, 0], matrix[2, 1]*(6.1/13.4)
    if z2 > 8 or z2 < -.12:
        return False
    x1 = matrix[0, 0] - .5*w*z1
    y1 = matrix[1, 0] - .5*h*z1
    x2 = matrix[0, 1]*(6.1/13.4) - .5*w*z2
    y2 = matrix[1, 1]*(6.1/13.4) - .5*h*z2
    denom = z2*z2-z1*z1
    if abs(denom) < .001:
        return False
    f2 = (x1*x1+y1*y1-x2*x2-y2*y2)/denom
    return ((.23*max(w, h))**2 < f2 < (5*max(w, h))**2
            and abs(x1*x2+y1*y2+f2*z1*z2) < .28*(x1*x1+y1*y1+f2*z1*z1))


def _score(matrices, distance, controls, pixels):
    """Score many line placements in batches. Never count off-image pixels as evidence."""
    h, w = distance.shape
    t = np.linspace(.02, .98, 42)
    best = []
    for begin in range(0, len(matrices), 96):
        batch = np.array(matrices[begin:begin+96])
        uv = _LINES @ batch[:, None, :2, :2].transpose(0, 1, 3, 2) + batch[:, None, None, :2, 2]
        uv /= (_LINES @ batch[:, None, 2, :2, None] + batch[:, None, None, 2:, 2])
        xy = uv[:, :, 0, :, None] + (uv[:, :, 1]-uv[:, :, 0])[:, :, :, None]*t
        u, v = np.rint(xy).astype(int).transpose(2, 0, 1, 3)
        visible = (u >= 0) & (u < w) & (v >= 0) & (v < h)
        near = distance[v.clip(0, h-1), u.clip(0, w-1)]
        scores = (np.maximum(0., 1.-near/4)*visible).sum(axis=2)/np.maximum(16, visible.sum(axis=2))
        rows, sides = scores[:, :6], scores[:, 6:10]
        # A grid of shutters, another sport's markings or classroom edges can
        # create many weak matches. Require strong, extended support on at
        # least three rails (a singles/doubles pair plus the opposite side)
        # and two transverse lines, and weaker evidence for a third row.
        accepted = ((rows > .36).sum(axis=1) >= 3) & ((rows > .65).sum(axis=1) >= 2)
        accepted &= (sides > .65).sum(axis=1) >= 3
        for k in np.flatnonzero(accepted):
            score = rows[k].sum() + sides[k].sum() + .5*scores[k, 10:].sum()
            if len(controls):
                err = np.max(np.linalg.norm(_project(batch[k], controls)-pixels, axis=1))
                if err > .04*max(w, h):
                    continue
                score -= err/max(w, h)*30
            if score >= 4.6:
                best.append((score, batch[k]))
    return sorted(best, key=lambda item: -item[0])


def _in_frame(vertices, project, width, height):
    """Clip in court coordinates before dividing by depth, including at the horizon."""
    u,v,z = project
    pts = list(np.asarray(vertices, dtype=float))
    segment = len(pts) == 2
    for plane in (u,v,(width-1)*z-u,(height-1)*z-v):
        if not pts:
            break
        clipped = []
        last = pts[0] if segment else pts[-1]
        prev = last @ plane[:2] + plane[2]
        for point in pts:
            value = point @ plane[:2] + plane[2]
            if (prev < 0) != (value < 0):
                clipped.append(last+(point-last)*(prev/(prev-value)))
            if value >= 0:
                clipped.append(point)
            last,prev = point,value
        pts = clipped
    return np.asarray(pts)


def _render(matrix, mask, scale, shape, manual=(), local_only=False):
    height, width = shape
    project = np.diag([1/scale[0], 1/scale[1], 1.]) @ matrix
    inverse = np.linalg.inv(project)
    if local_only:
        coverage = _in_frame(_CORNERS, project, width, height)
        if (len(coverage)<3 or np.any(coverage @ project[2,:2]+project[2,2] <= 0)
                or cv2.contourArea(_project(project,coverage).astype(np.float32)) <= .025*width*height):
            return _empty("画内可确认范围太小，请重新选择交点")
    else:
        corners = _project(project, _CORNERS).astype(np.float32)
        rect = np.float32([[0, 0], [width-1, 0], [width-1, height-1], [0, height-1]])
        area, clip = cv2.intersectConvexConvex(corners, rect)
        if area <= 0 or clip is None:
            return _empty("所选场地超出画面，请重新核对对应点")
        coverage = _project(inverse, clip[:, 0]).clip(0, 1)
    visible, inferred, matches = [], [], []
    support = {}
    dilated = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    for line in _LINES:
        clipped = _in_frame(line, project, width, height) if local_only else line
        if len(clipped)!=2:
            continue
        a,b = _project(project,clipped)
        hit, start, end = cv2.clipLine((0, 0, width, height), tuple(np.rint(a).astype(int)), tuple(np.rint(b).astype(int)))
        if not hit:
            continue
        count = max(2, round(np.linalg.norm((np.array(start)-end)*scale)/2))
        points = np.linspace(start, end, count+1)
        u, v = np.rint(points[:-1]*scale).astype(int).T
        supported = dilated[v.clip(0, mask.shape[0]-1), u.clip(0, mask.shape[1]-1)] > 0
        supported = cv2.morphologyEx(supported[None, :].astype(np.uint8), cv2.MORPH_OPEN,
                                     np.ones((1, 6), np.uint8))[0]
        bounds = np.r_[0, np.flatnonzero(np.diff(supported))+1, count]
        for begin, last in zip(bounds, bounds[1:]):
            target = visible if supported[begin] else inferred
            target.append([points[begin].tolist(), points[last].tolist()])
            if supported[begin]:
                axis = int(line[0, 1] == line[1, 1])
                support.setdefault((axis, line[0, axis]), []).append(np.float32(target[-1]))

    # A single stripe cannot substantiate a crossing. Even when both stripes
    # are present this is a model prediction, never an independent check.
    for x in _X:
        for y in _Y:
            if local_only and project[2] @ [x,y,1.] <= 0:
                continue
            pixel = _project(project, [x, y])
            if all(0 <= p < v for p, v in zip(pixel, [width, height])):
                if all(any(cv2.pointPolygonTest(seg, tuple(pixel), True) >= -4/min(scale)
                           for seg in support.get(key, ())) for key in ((0, x), (1, y))):
                    matches.append(dict(court=[float(x), float(y)], pixel=pixel.tolist()))
    return dict(status="manual" if len(manual) else "candidate", verified=False, local_only=local_only,
                reason="仅据手动交点补画面内局部，不能用于分队" if local_only else
                       "手动对应点推算，未验证" if len(manual) else "场线候选，朝向与范围待确认",
                H=inverse.tolist(), coverage=coverage.tolist(), visible_lines=visible,
                inferred_lines=inferred, matches=list(manual) if len(manual) else matches)


def detect_court(image, correspondences=(), *, sar=1.):
    """Fit normalized floor lines in a single upright BGR image with encoded-pixel controls."""
    if not np.isfinite(sar) or not .1 <= sar <= 10 or min(image.shape[:2]) < 32:
        return _empty("画幅或像素宽高比不支持")
    reduced, scale = _work_image(image, sar)
    h, w = reduced.shape[:2]
    mask = _stripes(reduced)
    try:
        pairs = list(correspondences)
        cp = np.array([[c["court"], c["pixel"]] for c in pairs], dtype=float)
        if len(pairs) and cp.shape != (len(pairs), 2, 2):
            return _empty("每个校正点需包含两个场地坐标和两个像素坐标")
        controls, raw_pixels = cp.reshape(-1, 2, 2).transpose(1, 0, 2)
    except (KeyError, ValueError, TypeError, OverflowError):
        return _empty("校正点格式无效，请重新选择")
    pixels = raw_pixels*scale
    if (not np.isfinite(controls).all() or not np.isfinite(pixels).all() or
            (controls < 0).any() or (controls > 1).any() or
            (pixels < 0).any() or (pixels >= [w, h]).any() or
            len(np.unique(controls, axis=0)) != len(controls) or len(np.unique(pixels, axis=0)) != len(pixels)):
        return _empty("校正点越界或重复，请重新选择")
    if len(controls) >= 4:
        candidate = cv2.findHomography(controls, pixels, 0)[0]
        if candidate is None or not np.isfinite(candidate).all() or np.linalg.matrix_rank(candidate) != 3 or (
                np.linalg.norm(_project(candidate, controls)-pixels, axis=1).max() > .02*max(w, h)):
            return _empty("对应关系不稳定，请选取分散且不共线的交点")
        manual = [dict(court=c.tolist(), pixel=p.tolist()) for c, p in zip(controls, raw_pixels)]
        if not _plausible(candidate,w,h):
            # A close camera can stand inside the court. Keep only the positive-depth
            # patch containing every control, never fold points from behind the camera.
            depths = controls @ candidate[2,:2]+candidate[2,2]
            candidate *= np.sign(depths[0])
            corners = _CORNERS @ candidate[2,:2]+candidate[2,2]
            if min(corners) >= 0 or np.min(depths*np.sign(depths[0])) < .03:
                return _empty("对应关系不稳定，请选取分散且不共线的交点")
            return _render(candidate,mask,scale,image.shape[:2],manual,local_only=True)
        return _render(candidate, mask, scale, image.shape[:2], manual)
    rows, sides = _lines(mask)
    if len(rows) >= 3 and len(sides) >= 3:
        candidates = list(_hypotheses(mask, rows, sides))
        distance = cv2.distanceTransform(255-mask, cv2.DIST_L2, 3)
        ranked = _score(candidates, distance, controls, pixels)
        if ranked:
            score, candidate = ranked[0]
            for rival_score, rival in ranked[1:]:
                if score-rival_score > .25:
                    break
                difference = np.linalg.norm(_project(rival, _CORNERS)-_project(candidate, _CORNERS), axis=1)
                if difference.max() > .12*max(w, h):
                    return _empty("场线有多种匹配，请用对应点确认球场与朝向")
            return _render(candidate, mask, scale, image.shape[:2])
    return _empty("场线证据不足，请点选 4 个分散的场地交点")


def _thumbnail(image):
    h, w = image.shape[:2]
    factor = min(1., 448/max(w, h))
    return cv2.cvtColor(cv2.resize(image, (round(w*factor), round(h*factor))), cv2.COLOR_BGR2GRAY)


def _stationary(previous, current, features):
    if previous.shape != current.shape:
        return False
    if np.array_equal(previous, current):
        return True
    if features is None or len(features) < 8:
        return False
    target, status, error = cv2.calcOpticalFlowPyrLK(previous, current, features, None,
                                                   winSize=(15, 15), maxLevel=2)
    ok = (status[:, 0] > 0) & (error[:, 0] < 18)
    if ok.sum() < max(7, .24*len(features)):
        return False
    original, moved = features[ok, 0], target[ok, 0]
    fixed = np.linalg.norm(original-moved, axis=1) <= 1.8
    if fixed.sum() < max(6, .52*len(moved)):
        return False
    spread = np.ptp(original[fixed], axis=0)
    return min(spread/current.shape[::-1]) >= .17


class CourtTracker:
    """Cache a fixed shot's evidence. Test against its reference on every decoded frame."""

    def __init__(self, sar=1.):
        self.sar = sar
        self.result = self.reference = self.features = self.previous = None
        self.index = self.retry = None

    def update(self, image, frame, correspondences=()):
        index, pts, ms = (frame[key] for key in ("frame_index", "pts", "t_ms"))
        small = _thumbnail(image)
        current = (image.shape, index, pts, ms)
        discontinuity = self.previous is not None and (
            self.previous[0] != current[0] or index != self.previous[1]+1
            or pts < self.previous[2] or ms < self.previous[3])
        self.previous = current
        changed = False
        if correspondences or self.result is None or discontinuity or (
                self.reference is None and ms >= self.retry):
            self.result = detect_court(image, correspondences, sar=self.sar)
            self.index = index
            self.reference = None
            if self.result["H"] is not None:
                self.reference = small
                self.features = cv2.goodFeaturesToTrack(small, 160, .015, 10, blockSize=5)
            self.retry = ms + 800
            changed = True
        elif self.reference is not None and not _stationary(self.reference, small, self.features):
            self.result = _empty("画面移动或场线被遮挡，已停止旧投影，正在重新定位")
            self.reference = None
            self.index = index
            self.retry = ms + 120
            changed = True
        return dict(**self.result, frame_index=index, pts=pts, t_ms=ms, changed=changed,
                    reference_frame=self.index)


def iter_courts(path, frames, *, rotation=0, sar=1., corrections=None):
    """Decode a frame-table prefix. Rotation is FFprobe's counterclockwise angle."""
    if rotation % 90:
        raise ValueError("仅支持以 90 度为单位的旋转")
    if not np.isfinite(sar) or not .1 <= sar <= 10:
        raise ValueError("像素宽高比不支持")
    turns = int(rotation//90) % 4
    tracker = CourtTracker(1/sar if turns % 2 else sar)
    cap = cv2.VideoCapture(str(path))
    try:
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        for index, frame in enumerate(frames):
            if frame["frame_index"] != index:
                raise ValueError("展示帧必须从原片首帧起连续提供")
            ok, image = cap.read()
            if not ok:
                raise ValueError("视频解码提前结束，已停止补线")
            if turns:
                image = np.ascontiguousarray(np.rot90(image, turns))
            yield tracker.update(image, frame, (corrections or {}).get(index, ()))
    finally:
        cap.release()
