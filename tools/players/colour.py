# SPDX-License-Identifier: GPL-3.0-or-later
"""The colour an image mostly is: red, blue or other, by ffmpeg's 1x1 scale."""
import subprocess

def colour(data: bytes) -> str:
    if not data:
        return "none"
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         input=data, capture_output=True).stdout
    if len(out) < 3:
        return "unreadable"
    r, g, b = out[:3]
    return "red" if r > 150 and b < 100 else "blue" if b > 150 and r < 100 else f"other({r},{g},{b})"
