"""Автомонтаж рилс через ffmpeg.

Что делает:
  1. Склеивает исходники, приводит к 9:16 (1080×1920, 30 fps).
  2. Вырезает паузы (джамп-каты) по детектору тишины.
  3. Делает субтитры: по речи (faster-whisper, если установлен) или по тексту сценария.
  4. Накладывает хук-заголовок на первые секунды.
  5. Подмешивает фоновую музыку с приглушением под голос, нормализует громкость.
  6. Делает обложку cover.jpg.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from .config import out_dir


# ---------- утилиты ----------
def _run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg ошибка:\n{r.stderr[-2500:]}")
    return r.stderr


def _check_ffmpeg():
    if not shutil.which("ffmpeg"):
        raise SystemExit("Не найден ffmpeg. Установите: https://ffmpeg.org/download.html")


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def _has_audio(path: Path) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def _ass_color(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}".upper()


def _ass_time(t: float) -> str:
    t = max(t, 0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _ass_text(t: str) -> str:
    return t.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", "\\N")


# ---------- шаг 1: склейка и 9:16 ----------
def normalize(clips: list[Path], work: Path, w: int, h: int) -> Path:
    parts = []
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=30,setsar=1"
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    for i, c in enumerate(clips):
        p = work / f"norm_{i}.mp4"
        if _has_audio(c):
            cmd = ["ffmpeg", "-y", "-i", str(c), "-vf", vf, "-map", "0:v:0", "-map", "0:a:0", *enc, str(p)]
        else:  # клип без звука — добавляем тишину, чтобы склейка не сломалась
            cmd = ["ffmpeg", "-y", "-i", str(c), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                   "-vf", vf, "-map", "0:v:0", "-map", "1:a:0", "-shortest", *enc, str(p)]
        _run(cmd)
        parts.append(p)
    if len(parts) == 1:
        return parts[0]
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
    out = work / "joined.mp4"
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    return out


# ---------- шаг 2: вырезаем паузы ----------
def speech_segments(path: Path, noise_db: float, min_sil: float, pad: float = 0.12) -> list[tuple[float, float]]:
    log = _run(["ffmpeg", "-i", str(path), "-af", f"silencedetect=noise={noise_db}dB:d={min_sil}", "-f", "null", "-"])
    total = duration(path)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    if len(ends) < len(starts):
        ends.append(total)
    keep, cur = [], 0.0
    for s, e in zip(starts, ends):
        a, b = cur, min(s + pad, total)
        if b - a > 0.15:
            keep.append((a, b))
        cur = max(e - pad, 0)
    if total - cur > 0.15:
        keep.append((cur, total))
    return keep or [(0, total)]


def cut_silence(path: Path, work: Path, noise_db: float, min_sil: float) -> Path:
    segs = speech_segments(path, noise_db, min_sil)
    expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in segs)
    script = work / "cut_filter.txt"
    script.write_text(
        f"[0:v]select='{expr}',setpts=N/FRAME_RATE/TB[v];[0:a]aselect='{expr}',asetpts=N/SR/TB[a]",
        encoding="utf-8")
    out = work / "cut.mp4"
    _run(["ffmpeg", "-y", "-i", str(path), "-filter_complex_script", str(script), "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "192k", str(out)])
    return out


# ---------- шаг 3: субтитры ----------
def words_from_whisper(path: Path) -> list[tuple[float, float, str]] | None:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    model = WhisperModel("small", compute_type="int8")
    segments, _ = model.transcribe(str(path), language="ru", word_timestamps=True, vad_filter=True)
    return [(w.start, w.end, w.word.strip()) for seg in segments for w in (seg.words or []) if w.word.strip()]


def words_from_script(script: dict, total: float) -> list[tuple[float, float, str]]:
    """Нет распознавания речи — раскладываем текст сценария по длительности пропорционально словам."""
    words = " ".join(sc["voiceover"] for sc in script["scenes"]).split()
    if not words:
        return []
    weights = [len(w) + 3 for w in words]
    k = total / sum(weights)
    t, res = 0.0, []
    for w, wt in zip(words, weights):
        res.append((t, t + wt * k, w))
        t += wt * k
    return res


def build_ass(words, total: float, cfg: dict, hook: str, font: str, w: int, h: int) -> str:
    white = _ass_color(cfg.get("subtitle_color", "#FFFFFF"))
    accent = _ass_color(cfg.get("subtitle_highlight", "#FF5A36"))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},78,{white},{white},&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,2,2,90,90,560,1
Style: Hook,{font},96,{white},{white},{accent},&H00000000,-1,0,0,0,100,100,0,0,3,24,0,8,80,80,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if hook:
        ev.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(min(3.0, total))},Hook,,0,0,0,,{{\\fad(0,250)}}{_ass_text(hook.upper())}")
    # Группы по 3 слова, текущее слово подсвечено акцентом
    groups = [words[i:i + 3] for i in range(0, len(words), 3)]
    for g in groups:
        for j, (s, e, _) in enumerate(g):
            end = g[j + 1][0] if j + 1 < len(g) else e
            txt = " ".join(
                (f"{{\\c{accent}}}{_ass_text(x[2].upper())}{{\\c{white}}}" if k == j else _ass_text(x[2].upper()))
                for k, x in enumerate(g))
            ev.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(end)},Sub,,0,0,0,,{txt}")
    return head + "\n".join(ev) + "\n"


# ---------- шаг 5: финальная сборка ----------
def finalize(src: Path, ass: Path | None, music: Path | None, music_vol: float, out: Path):
    inputs = ["-i", str(src)]
    vf = f"[0:v]subtitles='{_ff_path(ass)}'[v]" if ass else "[0:v]null[v]"
    if music and music_vol > 0:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        af = (f"[0:a]asplit=2[voice][sc];[1:a]volume={music_vol}[m];"
              f"[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
              f"[voice][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    else:
        af = "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    _run(["ffmpeg", "-y", *inputs, "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
          "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{duration(src):.3f}",
          str(out)])


def _ff_path(p: Path) -> str:
    return str(p.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def make_cover(video: Path, text: str, font: str, cfg: dict, out: Path, at: float = 0.5):
    w, h = cfg.get("width", 1080), cfg.get("height", 1920)
    ass = out.with_suffix(".ass")
    accent = _ass_color(cfg.get("subtitle_highlight", "#FF5A36"))
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: C,{font},120,&H00FFFFFF,&H00FFFFFF,{accent},&H00000000,-1,0,0,0,100,100,0,0,3,30,0,5,90,90,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:10:00.00,C,,0,0,0,,{_ass_text(text.upper())}
""", encoding="utf-8")
    _run(["ffmpeg", "-y", "-ss", f"{at}", "-i", str(video), "-frames:v", "1",
          "-vf", f"subtitles='{_ff_path(ass)}'", "-q:v", "2", str(out)])
    ass.unlink(missing_ok=True)


# ---------- главный сценарий монтажа ----------
def edit_reel(brand: dict, clips: list[str], script_json: str | None = None, music: str | None = None,
              name: str | None = None) -> Path:
    _check_ffmpeg()
    cfg = brand.get("video", {})
    font = brand.get("design", {}).get("font", "Inter")
    w, h = cfg.get("width", 1080), cfg.get("height", 1920)
    script = json.loads(Path(script_json).read_text(encoding="utf-8")) if script_json else None
    from .scripts import slug
    name = name or (slug(script["title"]) if script else Path(clips[0]).stem)
    d = out_dir("videos", name)
    work = out_dir("videos", name, "_work")

    print("1/5 Склейка и кадрирование 9:16…")
    v = normalize([Path(c) for c in clips], work, w, h)
    if cfg.get("remove_silence", True):
        print("2/5 Вырезаю паузы…")
        v = cut_silence(v, work, cfg.get("silence_db", -32), cfg.get("min_silence", 0.45))
    total = duration(v)

    ass = None
    if cfg.get("subtitles", True):
        print("3/5 Субтитры…")
        words = words_from_whisper(v)
        if words is None:
            words = words_from_script(script, total) if script else []
            if words:
                print("   (faster-whisper не установлен — субтитры по тексту сценария, тайминг приблизительный)")
        hook = script.get("hook", "") if script else ""
        if words or hook:
            ass = work / "subs.ass"
            ass.write_text(build_ass(words, total, cfg, hook, font, w, h), encoding="utf-8")

    print("4/5 Музыка, громкость, рендер…")
    final = d / "reel.mp4"
    finalize(v, ass, Path(music) if music else None, cfg.get("music_volume", 0.12), final)

    print("5/5 Обложка…")
    cover_text = script.get("cover_text") if script else ""
    if cover_text:
        make_cover(v, cover_text, font, cfg, d / "cover.jpg")
    if script:
        (d / "caption.txt").write_text(script["caption"] + "\n\n" + " ".join(script["hashtags"]), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return final
