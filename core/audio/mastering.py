"""Broadcast-grade mastering.

- run_two_pass_loudnorm: Two-pass EBU R128 loudness normalization to I=-16 LUFS, TP=-1.5 dBTP, LRA=11
"""
import json
import math
import os
import re
import subprocess
from core.runtime.timeouts import LOCAL_TOOL_TIMEOUT

TARGET_I = -16.0
TARGET_TP = -1.5
TARGET_LRA = 11.0


def measure_loudness(path):
    """(integrated LUFS, true peak dBFS) of a media file, or (None, None).

    The number the chain actually produced — not the number it aimed for.
    """
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", path, "-af", "ebur128=peak=true",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=LOCAL_TOOL_TIMEOUT)
    except (subprocess.SubprocessError, OSError):
        return None, None
    err = proc.stderr or ""

    def _num(match):
        if not match:
            return None
        try:
            value = float(match.group(1))
        except ValueError:
            return None
        return value if math.isfinite(value) else None

    integrated = _num(re.search(r"^\s*I:\s*(-?[\d.]+|-inf)\s+LUFS", err, re.M))
    peak = _num(re.search(r"^\s*Peak:\s*(-?[\d.]+)\s+dBFS", err, re.M))
    return integrated, peak


def run_two_pass_loudnorm(input_args, filter_flag, base_filter, target_duration, out_path,
                          codec_args=("-c:a", "aac", "-b:a", "192k")):
    """Two-pass EBU R128 loudness normalization to I=-16 LUFS, TP=-1.5 dBTP, LRA=11.

    Single-pass loudnorm operates in dynamic mode where short speech over a longer
    shot (or varying speech density) drifts between -16.9 and -11.7 LUFS, failing
    both the per-shot [-19, -13] gate and the concat loudness_jump <= 3.0 LU gate.
    Pass 1 measures input_i/input_tp/input_lra/input_thresh/target_offset via
    -f null, and Pass 2 applies those exact measurements while pinning 44100 Hz
    stereo output with linear=true.

    EXCEPTION — a source WIDER than the target range: a quiet but peaky track
    (a generated ambience whose body sits at -27 LUFS while one transient
    reaches -1.4 dBTP) cannot be brought to -16 by a linear gain, because the
    true-peak ceiling binds first: the needed +11 dB would put the peak over
    the limit. loudnorm's linear mode then gives up and the output lands far
    below the target — measured: a -26.8 LUFS source came out at -28.8 LUFS
    while the log still claimed -16. Its dynamic mode exists for exactly this
    case (it compresses the range): the same source reaches -16.2 LUFS. So the
    measured LRA decides the mode, and the ACHIEVED loudness is measured and
    returned — a chain that cannot hit its target must say so, not assert it.

    Returns {"integrated_lufs", "true_peak_dbfs", "mode"}.
    """
    ln_base = f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}"
    pass1_chain = f"{base_filter},{ln_base}:print_format=json" if base_filter else f"{ln_base}:print_format=json"
    dur_args = ["-t", str(target_duration)] if target_duration is not None else []
    pass1_cmd = (
        ["ffmpeg", "-hide_banner", "-nostats"]
        + list(input_args)
        + [filter_flag, pass1_chain, "-ar", "44100"]
        + dur_args
        + ["-f", "null", "-"]
    )
    res1 = subprocess.run(pass1_cmd, capture_output=True, text=True,
                          timeout=LOCAL_TOOL_TIMEOUT)
    ln_pass2 = ln_base
    mode = "dynamic"
    matches = re.findall(r"\{\s*\"input_i\"[\s\S]*?\}", (res1.stderr or "") + (res1.stdout or ""))
    if matches:
        try:
            stats = json.loads(matches[-1])
            keys = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
            vals = [stats.get(k) for k in keys]
            if all(v is not None and str(v).strip().lower() not in ("-inf", "inf", "nan", "") for v in vals):
                fvals = [float(v) for v in vals]
                if all(math.isfinite(fv) for fv in fvals):
                    measured_lra = fvals[2]
                    if measured_lra <= TARGET_LRA:
                        ln_pass2 = (
                            f"{ln_base}:"
                            f"measured_I={vals[0]}:measured_TP={vals[1]}:"
                            f"measured_LRA={vals[2]}:measured_thresh={vals[3]}:"
                            f"offset={vals[4]}:linear=true"
                        )
                        mode = "linear"
                    # else: the source is wider than the target — keep loudnorm's
                    # own dynamic mode (no measured overrides), which compresses
                    # the range and reaches the target.
        except (ValueError, TypeError, json.JSONDecodeError):
            pass

    pass2_chain = f"{base_filter},{ln_pass2}" if base_filter else ln_pass2
    pass2_cmd = (
        ["ffmpeg", "-v", "error", "-y"]
        + list(input_args)
        + [filter_flag, pass2_chain, "-ar", "44100", "-ac", "2"]
        + dur_args
        + list(codec_args)
        + [out_path]
    )
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    subprocess.run(pass2_cmd, check=True, timeout=LOCAL_TOOL_TIMEOUT)
    integrated, peak = measure_loudness(out_path)
    return {"integrated_lufs": integrated, "true_peak_dbfs": peak, "mode": mode}
