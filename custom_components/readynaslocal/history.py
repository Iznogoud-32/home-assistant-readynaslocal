"""Sliding-window tracking of a disk's ATA error counter."""

from __future__ import annotations


def update_history(history, serial, count, now, window):
    """Add a reading and return (new_history, increase_over_window).

    history is {"serial": str, "points": [[timestamp, count], ...]} or None.
    Only changes of value are stored. The last point older than the window is
    kept: it is the reference value at the start of the window.
    """
    if (
        not history
        or history.get("serial") != serial
        or not history.get("points")
        or count < history["points"][-1][1]
    ):
        history = {"serial": serial, "points": [[now, count]]}
    points = list(history["points"])
    if points[-1][1] != count:
        points.append([now, count])
    start = now - window
    # A point's value holds until the next change, so drop it only when the
    # following point is also older than the window.
    while len(points) > 1 and points[1][0] <= start:
        points.pop(0)
    return {"serial": serial, "points": points}, count - points[0][1]
