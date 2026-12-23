"""Reading order from block positions: columns first, then top to bottom."""
from __future__ import annotations

SLACK = 3.0       # points by which neighbouring boxes may overlap


def _groups(spans):
    """Split numbered (low, high) spans wherever there is a gap. Returns lists of numbers."""
    groups, reach = [], None
    for i, (low, high) in sorted(enumerate(spans), key=lambda s: s[1]):
        if reach is None or low >= reach:
            groups.append([])
            reach = high
        groups[-1].append(i)
        reach = max(reach, high)
    return groups


def _shrink(low, high):
    slack = min(SLACK, (high - low) / 4)
    return low + slack, high - slack


def _columns(boxes, ids):
    return [[ids[i] for i in g] for g in _groups([_shrink(boxes[i][0], boxes[i][2]) for i in ids])]


def _bands(boxes, ids):
    """Top to bottom."""
    return [[ids[i] for i in g] for g in _groups([_shrink(-boxes[i][3], -boxes[i][1]) for i in ids])]


def _column_heads(boxes, above, below) -> bool:
    """Single lines side by side, each with its own column below, such as ARTICLE INFO and ABSTRACT."""
    return len(above) > 1 and len(_columns(boxes, above)) == len(above) and len(_bands(boxes, above)) == 1 and all(
        boxes[i][3] - boxes[i][1] < 18 and any(abs(boxes[i][0] - boxes[k][0]) < 6 for k in below) for i in above)


def _parts_by_hint(boxes, bands, hint):
    """Cut between bands where the PDF itself finishes everything above before it starts anything below.

    So a heading under a side panel is not read before the abstract beside that panel.
    """
    parts = [[]]
    for k, band in enumerate(bands):
        parts[-1] = parts[-1] + band
        above, below = parts[-1], [i for b in bands[k + 1:] for i in b]
        a, b = [hint[i] for i in above if hint[i] is not None], [hint[i] for i in below if hint[i] is not None]
        if a and b and max(a) < min(b) and not _column_heads(boxes, above, below):
            parts.append([])
    return parts


def reading_order(boxes, hint=None) -> list[int]:
    """Positions in `boxes` (left, bottom, right, top), in the order they should be read.

    `hint` gives each block's place in the PDF's own drawing order, or None if unknown.
    It only settles whether two columns run the full height or stop at a gap.
    """
    def order(ids):
        if len(ids) < 2:
            return list(ids)
        columns = _columns(boxes, ids)
        if len(columns) > 1:
            parts = _parts_by_hint(boxes, _bands(boxes, ids), hint) if hint else [ids]
            if len(parts) > 1:
                return [i for p in parts for i in order(p)]
            return [i for c in columns for i in order(c)]
        bands = _bands(boxes, ids)
        if len(bands) == 1:            # boxes overlap both ways: best guess
            return sorted(ids, key=lambda i: (-boxes[i][3], boxes[i][0]))
        # Bands that share a column gap belong together, so columns are not read across.
        parts = [bands[0]]
        for k, band in enumerate(bands[1:], 1):
            if len(_columns(boxes, parts[-1] + band)) > 1:
                parts[-1] = parts[-1] + band
            elif parts[-1] != bands[k - 1] and _column_heads(boxes, bands[k - 1], [i for b in bands[k:] for i in b]) and not all(
                    any(abs(boxes[i][0] - boxes[j][0]) < 6 for j in parts[-1] if j not in bands[k - 1]) for i in bands[k - 1]):   # last lines of columns
                parts[-1] = [i for i in parts[-1] if i not in bands[k - 1]]       # these head the columns that follow
                parts.append(bands[k - 1] + band)
            else:
                parts.append(band)
        return [i for p in parts for i in order(p)]
    return order(list(range(len(boxes))))
