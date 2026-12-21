import json
import re
import shutil
import subprocess
import tempfile
from contextvars import ContextVar
from pathlib import Path

from .capabilities import filters, font

from .plan import OUTPUT, captions, cuts, length, read_srt, validate


stop = ContextVar("video_stop", default=None)
private = ContextVar("video_private", default=False)


def programs():
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(name):
            raise ValueError(f"Falta {name}. Instala FFmpeg con ffprobe.")


def run(args, cwd=None, cancel=None, progress=None, duration=1):
    cancel = cancel or stop.get()
    with subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            while True:
                if cancel and cancel():
                    raise InterruptedError("Vídeo cancelado")
                try:
                    out, err = proc.communicate(timeout=.2)
                    break
                except subprocess.TimeoutExpired as e:
                    times = re.findall(rb"out_time_us=(\d+)", e.output or b"")
                    if progress and times:
                        progress(min(.99, int(times[-1])/1e6/duration))
        finally:
            if proc.poll() is None:
                proc.kill()
    if proc.returncode:
        raise ValueError(f"Error en {Path(args[0]).name}. Revisa archivos, formatos y filtros instalados.")
    return out, err.decode(errors="replace")


def source(file):
    path = Path(file).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Se necesita un archivo local")
    formats = ["-format_whitelist", "mov,matroska,webm,mp3,wav,flac,aac,ogg"] if private.get() else []
    return formats + ["-protocol_whitelist", "file", "-i", str(path)]


def probe(file):
    out, _ = run(["ffprobe", "-v", "error", "-show_entries",
                  "stream=codec_type,width,height,duration,color_transfer,avg_frame_rate,r_frame_rate:"
                  "stream_disposition=attached_pic:stream_tags=rotate:stream_side_data=rotation:format=duration",
                  "-of", "json", *source(file)])
    data = json.loads(out)
    streams = data["streams"]
    v = next((s for s in streams if s["codec_type"] == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    if not v:
        raise ValueError("El archivo no contiene vídeo")
    rotation = next((s["rotation"] for s in v.get("side_data_list", []) if "rotation" in s),
                    int(v.get("tags", {}).get("rotate", 0)))
    return dict(duration=float(v.get("duration") or data["format"]["duration"]),
                width=v["width"], height=v["height"], rotation=rotation,
                hdr=v.get("color_transfer") in ("smpte2084", "arib-std-b67"),
                vfr=v.get("avg_frame_rate") != v.get("r_frame_rate"),
                audio=any(s["codec_type"] == "audio" for s in streams))


def intervals(file, info):
    d = info["duration"]
    if not info["audio"]:
        return [(0, d)]
    _, log = run(["ffmpeg", *source(file), "-vn", "-af",
                  "silencedetect=n=-38dB:d=1", "-f", "null", "-"])
    starts = re.findall(r"silence_start: ([\d.e+-]+)", log)
    ends = re.findall(r"silence_end: ([\d.e+-]+)", log)
    return cuts(d, zip(map(float, starts), map(float, ends+[d])))


def transcribe(file, model, tmp, language="auto"):
    cli = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
    if not cli or not Path(model).is_file():
        raise ValueError("Instala whisper-cli y configura un modelo local o usa --srt.")
    run(["ffmpeg", *source(file), "-vn", "-ar", "16000", "-ac", "1", "audio.wav"], tmp)
    run([cli, "-l", language, "-m", str(Path(model).resolve()), "-f", "audio.wav", "-osrt", "-of", "words"], tmp)
    return read_srt(Path(tmp)/"words.srt")


def poster(file, dest):
    run(["ffmpeg", "-n", "-loglevel", "error", *source(file), "-an",
         "-vf", "scale=640:-2", "-frames:v", "1", str(dest)])


def frame(file, at, dest):
    """Un fotograma pequeño (240 px de ancho) en el instante `at`, escrito de forma atómica."""
    dest = Path(dest)
    part = dest.with_name(dest.name+".part")
    try:
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.3f}", *source(file), "-an",
             "-vf", "scale=240:-2", "-frames:v", "1", "-q:v", "6", "-f", "image2", str(part)])
        if not part.is_file() or part.stat().st_size == 0:
            raise ValueError("Sin fotograma")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)


def sheet(infos, dest):
    args = ["ffmpeg", "-n"]
    for file, info in infos.items():
        for fraction in (.05, .5, .9):
            args += ["-ss", str(info["duration"]*fraction), *source(file)]
    filters = [f"[{i}:v]scale=240:320:force_original_aspect_ratio=decrease,"
               f"pad=240:320:(ow-iw)/2:(oh-ih)/2,setsar=1[v{i}]" for i in range(len(infos)*3)]
    stack = "".join(f"[v{i}]" for i in range(len(filters)))
    dest = Path(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        run(args+["-filter_complex", ";".join(filters+[stack+f"xstack=grid=3x{len(infos)}"]),
                  "-frames:v", "1", "sheet.jpg"], tmp)
        dest.hardlink_to(Path(tmp)/"sheet.jpg")


def draft(files, dest, srt=None, model=None, language="auto", progress=None):
    programs()
    infos = {str(Path(f).resolve()): probe(f) for f in files}
    if srt and len(infos) != 1:
        raise ValueError("Usa --srt con un único vídeo de origen")
    clips, cues = [], {}
    for index, (file, info) in enumerate(infos.items(), 1):
        for a, b in intervals(file, info):
            clips.append({"file": file, "in": a, "out": b, "focus": [.5, .5], "speed": 1})
        if srt:
            cues[file] = read_srt(Path(srt))
        elif model and info["audio"]:
            with tempfile.TemporaryDirectory() as tmp:
                cues[file] = transcribe(file, model, tmp, language)
        if progress:
            progress(index/(len(infos)+1))
    p = dict(clips=clips, subtitles=bool(cues), style="white", title="", music=None,
             output=OUTPUT.copy())
    validate(p, {f: i["duration"] for f, i in infos.items()})
    sheet(infos, dest)
    return dict(plan=p, transcripts=cues, sources=infos)


def segment(i, c, info, w, h):
    x, y = c["focus"]
    d = length(c)
    tone = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
            "tonemap=hable,zscale=t=bt709:m=bt709:r=tv," if info["hdr"] else "")
    video = (f"[{i}:v]setpts=(PTS-STARTPTS)/{c['speed']},{tone}"
             f"scale={w}:{h}:force_original_aspect_ratio=increase,"
             f"crop={w}:{h}:(iw-ow)*{x}:(ih-oh)*{y},setsar=1,fps=30,"
             f"format=yuv420p,tpad=stop_mode=clone:stop_duration=1,trim=duration={d}[v{i}]")
    audio = f"[{i}:a]asetpts=PTS-STARTPTS,atempo={c['speed']}" if info["audio"] else "anullsrc"
    return [video, audio+f",aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=duration={d}[a{i}]"]


def mix(m, index, filters):
    if not m:
        return "[voice]"
    filters.append(f"[{index}:a]aresample=48000,volume={m['volume']}[bg]")
    if m["ducking"]:
        filters.extend(["[voice]asplit=2[speech][key]",
                        "[bg][key]sidechaincompress=threshold=0.03:ratio=8[quiet]"])
        inputs = "[speech][quiet]"
    else:
        inputs = "[voice][bg]"
    filters.append(inputs+"amix=inputs=2:duration=first:normalize=0[mixed]")
    return "[mixed]"


def effects(p, infos):
    available = filters()
    if any(infos[c["file"]]["hdr"] for c in p["clips"]):
        for key in ("zscale", "tonemap"):
            if not available[key]:
                raise ValueError("Falta filtro " + key)
    overlay = "null"
    if p["title"] or p["subtitles"]:
        if not (available["ass"] or available["subtitles"]):
            raise ValueError("Falta filtro ass")
        overlay = ("ass" if available["ass"] else "subtitles") + "=overlay.ass"
    return overlay, "loudnorm=I=-14:TP=-1.5:LRA=11," if available["loudnorm"] else ""


def command(p, infos, preview):
    w, h = (360, 640) if preview else (1080, 1920)
    args = ["ffmpeg", "-n", "-loglevel", "error", "-progress", "pipe:1"]
    overlay, normalize = effects(p, infos)
    filters = []
    n = len(p["clips"])
    for i, c in enumerate(p["clips"]):
        args += ["-ss", str(c["in"]), "-t", str(c["out"]-c["in"]), *source(c["file"])]
        filters.extend(segment(i, c, infos[c["file"]], w, h))
    inputs = "".join(f"[v{i}][a{i}]" for i in range(n))
    filters += [inputs+f"concat=n={n}:v=1:a=1[picture][voice]", f"[picture]{overlay}[v]"]
    if p["music"]:
        args += ["-stream_loop", "-1", *source(p["music"]["file"])]
    # loudnorm puede devolver valores no finitos con silencio absoluto.
    audio = mix(p["music"], n, filters)
    filters.append(audio+normalize+"aresample=48000,"
                   "aeval='if(lt(abs(val(ch)),10),val(ch),0)':c=stereo[a]")
    return args+["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
                 "-c:v", "libx264", "-preset", "ultrafast" if preview else "veryfast",
                 "-crf", "24" if preview else "18", "-r", "30", "-c:a", "aac",
                 "-ac", "2", "-ar", "48000", "-movflags", "+faststart", "result.mp4"]


def check(file, duration, preview=False, cancel=None):
    info = probe(file)
    size = (360, 640) if preview else (1080, 1920)
    if (info["width"], info["height"]) != size or not info["audio"] or abs(
            info["duration"]-duration) > .25:
        raise ValueError("Resolución, audio o duración incorrectos")
    _, log = run(["ffmpeg", *source(file), "-an", "-vf", "blackdetect=d=1",
                  "-f", "null", "-"], cancel=cancel)
    if "black_start:" in log:
        raise ValueError("Hay al menos un segundo en negro")
    return info


def render(project, dest, preview=False, progress=None, cancel=None):
    programs()
    dest = Path(dest)
    if dest.exists():
        raise ValueError("El destino ya existe")
    infos = {f: probe(f) for f in project["sources"]}
    p = validate(project["plan"], {f: i["duration"] for f, i in infos.items()})
    duration = sum(map(length, p["clips"]))
    if shutil.disk_usage(dest.parent).free < (32 + duration*(1 if preview else 8))*1024**2:
        raise ValueError("Espacio insuficiente para exportar")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        (Path(tmp)/"overlay.ass").write_text(captions(p, project["transcripts"], font(project.get("font"))), encoding="utf8")
        run(command(p, infos, preview), tmp, cancel, progress, duration)
        file = Path(tmp)/"result.mp4"
        result = check(file, duration, preview, cancel)
        dest.hardlink_to(file)
    if progress:
        progress(1)
    return result
