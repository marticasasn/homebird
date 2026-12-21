import re
import shutil
import subprocess
import sys
from functools import lru_cache


@lru_cache
def filters():
    try:
        raw = subprocess.check_output(["ffmpeg", "-filters"], stderr=subprocess.DEVNULL,
                                      timeout=5, text=True)
    except (OSError, subprocess.SubprocessError):
        raw = ""
    return {f: bool(re.search(r"^\s*\S+\s+"+f+r"\s", raw, re.M))
            for f in ("ass", "subtitles", "zscale", "tonemap", "loudnorm")}


def font(name=None):
    if name:
        if not re.fullmatch(r"[\w .-]{1,80}", name):
            raise ValueError("Fuente no válida")
        return name
    if sys.platform == "win32":
        return "Segoe UI"
    if sys.platform == "darwin":
        return "Helvetica"
    if shutil.which("fc-match"):
        try:
            return font(subprocess.check_output(["fc-match", "-f", "%{family[0]}", "sans"],
                                                text=True, timeout=3).strip() or "Sans")
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return "Sans"


def capabilities(cfg):
    from pathlib import Path
    return dict(ffmpeg=bool(shutil.which("ffmpeg")), ffprobe=bool(shutil.which("ffprobe")),
                filters=filters(), font=font(cfg.get("font")),
                whisper=bool(shutil.which("whisper-cli") or shutil.which("whisper-cpp")),
                model=Path(cfg.get("model", "")).is_file(),
                max_bytes=cfg.get("max_bytes", 4 << 30), chunk_bytes=8 << 20)
