"""Frame-rate arithmetic for a clip re-encoded to another rate.

Pure functions: a stage probes the clip, these say what the conversion does
to its frames. S2 re-encodes every clip to the shot's fps with `-r`, and that
flag does not resample motion — it repeats or drops frames. A 24 fps clip in
a 30 fps shot has every fifth frame repeated, in a 1,1,1,2 cadence that reads
as a judder on every camera move, and nothing downstream can tell those copies
from real frames (measured on a delivered film: 72 of 360 frames were copies
of their predecessor). The stage says so, from the two rates, where the
cause is.
"""

# How close a rate ratio must sit to a whole number to count as one
# (23.976 and 29.97 are rationals: 24000/1001 and 30000/1001).
_WHOLE = 1e-6


def parse_rate(value):
    """Frames per second from an ffprobe rate ('24000/1001', '23.976', 24), or None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in ("0/0", "n/a"):
        return None
    try:
        if "/" in text:
            num, den = text.split("/", 1)
            fps = float(num) / float(den)
        else:
            fps = float(text)
    except (ValueError, ZeroDivisionError):
        return None
    if fps != fps or fps <= 0:      # NaN, zero, or a negative rate: no rate
        return None
    return fps


def _is_whole(value):
    return abs(value - round(value)) < _WHOLE


def rate_conversion(source_fps, target_fps):
    """What re-encoding from `source_fps` to `target_fps` does to the frames.

    Returns None when every source frame is shown for the same number of
    output frames — the rates are equal, or one is a whole multiple of the
    other (24 -> 48 holds every frame twice, 30 -> 15 shows every second
    one): a constant cadence, with nothing uneven to see.

    Otherwise the cadence is uneven, and the result says how:

      kind   'duplicate' — the target is faster: some output frames repeat
                          their predecessor
             'drop'      — the target is slower: some source frames are never
                          shown
      share  the fraction of frames affected, 0..1 (the long-run average:
             6 of every 30 output frames for 24 -> 30)
      ratio  target / source
    """
    if not source_fps or not target_fps or source_fps <= 0 or target_fps <= 0:
        return None
    ratio = target_fps / source_fps
    if _is_whole(ratio) and round(ratio) >= 1:
        return None
    inverse = source_fps / target_fps
    if _is_whole(inverse) and round(inverse) >= 1:
        return None
    if target_fps > source_fps:
        return {"kind": "duplicate", "share": (target_fps - source_fps) / target_fps,
                "ratio": ratio}
    return {"kind": "drop", "share": (source_fps - target_fps) / source_fps,
            "ratio": ratio}


def format_rate(fps):
    """A rate for a message: 24, 23.976 — never 23.976023976023978."""
    if not fps:
        return "?"
    return f"{fps:.3f}".rstrip("0").rstrip(".")
