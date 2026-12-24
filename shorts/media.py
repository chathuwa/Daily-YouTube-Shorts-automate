"""One word clock drives the motion graphics, SRT and review sheet."""
import bisect
import hashlib
import json
import math
import re
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

from . import graphics as art

FPS = 30
OUTPUTS = ["story.json", "narration.wav", "timing.json", "captions.srt",
           "short.mp4", "cover.png", "upload.json"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


def digest(folder, files):
    value = hashlib.sha256()
    for filename in files:
        with (folder / filename).open("rb") as f:
            value.update(hashlib.file_digest(f, "sha256").digest())
    return value.hexdigest()


def narration_plan(story):
    """Prompt timings for Sound. These are never used as measured captions."""
    durations = [max(1.3, len(scene["text"].split())/2.55) for scene in story["scenes"]]
    total = min(33.6, max(21.5, sum(durations)+.35*len(durations)))
    scale = (total-.35*len(durations))/sum(durations)
    pos, script = .14, []
    for duration, scene in zip(durations, story["scenes"]):
        end = pos + duration*scale
        script.append({"start": round(pos, 2), "end": round(end, 2), "text": scene["text"]})
        pos = end+.35
    return {"seconds": round(total+.4, 1), "transcript": script}


def duration(path):
    with wave.open(str(path)) as wav:
        seconds = wav.getnframes()/wav.getframerate()
    if not 20 <= seconds <= 35:
        raise ValueError("The recording must be between 20 and 35 seconds.")
    return seconds


def words_for(story):
    return [w for scene in story["scenes"] for w in scene["text"].split()]


def timing(folder, story, *, starts=None):
    """Create a measured alignment or bind corrected starts to these exact inputs."""
    wav = folder / "narration.wav"
    seconds = duration(wav)
    words = words_for(story)
    source = digest(folder, ["story.json", "narration.wav"])
    if starts is None:
        from .align import align
        starts = align(wav, words)
    validate_times(starts, len(words), seconds)
    save(folder / "timing.json", {"inputs": source, "starts": starts, "words": words})


def validate_times(starts, count, seconds):
    if (not isinstance(starts, list) or not count or len(starts) != count
            or any(type(t) not in (int, float) or not math.isfinite(t) for t in starts)
            or starts[0] < 0 or starts[0] > 1 or starts[-1] > seconds-.08
            or seconds-starts[-1] > 2.5
            or any(not .04 <= b-a <= 2.2 for a, b in zip(starts, starts[1:]))):
        raise ValueError("Missing words, implausible pauses or invalid word timing. Review the recording.")


def _layout(words, opening):
    for size in range(109 if opening else 73, 41, -2):
        face = art.font(size, "black" if opening else "bold")
        rows = art.lines(words, face, 802)
        if rows and len(rows) <= (3 if opening else 2):
            if len(rows) == 2:
                cuts = [(words[:k],words[k:]) for k in range(1,len(words))]
                rows = min(cuts, key=lambda cut: max(face.getlength(" ".join(row)) for row in cut))
            if opening and len(rows) == 3 and len(rows[0]) < 3 and size > 91:
                continue
            return rows, face
    raise ValueError("Caption does not fit. Shorten the text.")


def chunks(scene, opening):
    words = scene["text"].split()
    if opening:
        return [words]
    # Split at phrase boundaries supplied by the editor where possible.
    if "captions" in scene:
        parts = [s.split() for s in scene["captions"]]
        if not all(parts) or sum(parts, []) != words:
            raise ValueError("Caption phrases must reproduce the spoken scene exactly.")
        return parts
    result = []
    while words:
        n = min(len(words), 6)
        while n > 1 and (len(" ".join(words[:n])) > 26 or len(words)-n == 1):
            n -= 1
        result.append(words[:n])
        words = words[n:]
    return result


def clock(t):
    m, ms = divmod(round(t*1000), 60000)
    s, ms = divmod(ms, 1000)
    return f"00:{m:02}:{s:02},{ms:03}"


def captions(story, starts, seconds):
    validate_times(starts, len(words_for(story)), seconds)
    cues, idx, scenes = [], 0, []
    for i, scene in enumerate(story["scenes"]):
        scenes.append(starts[idx] if idx else 0)
        for words in chunks(scene, i == 0):
            lines, face = _layout(words, i == 0)
            cues.append({"scene": i, "index": idx, "lines": lines, "face": face,
                         "start": starts[idx] if idx else 0})
            idx += len(words)
    scenes.append(seconds)
    srt = []
    for n, cue in enumerate(cues):
        end = cues[n+1]["start"] if n+1 < len(cues) else seconds
        if end-cue["start"] < .48:
            raise ValueError("Subtitle flashes too quickly. Regroup the scene captions.")
        content = "\n".join(" ".join(line) for line in cue["lines"])
        if not n:
            content = story["title"]
        srt.append(f'{n+1}\n{clock(cue["start"])} --> {clock(end)}\n{content}\n')
    return cues, scenes, "\n".join(srt)


def metadata(story):
    lines = [story.get("summary", story["scenes"][-1]["text"]), "", "Sources"]
    for source in story["sources"]:
        lines.extend([f'{source["publisher"]} — {source["title"]}', source["url"]])
    if story.get("source_video_id"):
        lines.extend(["", f'Trend reference  https://www.youtube.com/watch?v={story["source_video_id"]}'])
    lines += ["", "Original animation with AI narration. #Shorts"]
    description = "\n".join(lines)
    if "<" in description or ">" in description or len(description.encode("utf-8")) > 5000:
        raise ValueError("Check YouTube description characters and length.")
    return {"title": story["title"], "description": description}


def inspect(path, expected):
    """Decode the full export and verify streams, duration and audible speech."""
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-xerror", "-i", str(path),
           "-map", "0:v:0", "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    msg = result.stderr
    seconds = re.search(r"Duration: 00:00:([\d.]+)", msg)
    level = re.search(r"mean_volume: (-?[\d.]+) dB", msg)
    if (result.returncode or not re.search(r"Video: h264[^\n]+1080x1920", msg)
            or "Audio: aac" not in msg or not seconds or not level
            or not 20 <= float(seconds[1]) <= 35 or abs(float(seconds[1])-expected) > .06
            or not -37 < float(level[1]) < -5):
        raise ValueError("Failed MP4 decoding, duration, dimensions or audio check.")
    return {"duration": float(seconds[1]), "mean_db": float(level[1]), "size": "1080x1920"}


def render(folder: Path, story):
    wav = folder / "narration.wav"
    seconds = duration(wav)
    timing_data = read(folder / "timing.json")
    if (timing_data["inputs"] != digest(folder, ["story.json", "narration.wav"])
            or timing_data["words"] != words_for(story)):
        raise ValueError("Recording or script changed. Align the narration again.")
    starts = timing_data["starts"]
    cues, scenes, srt = captions(story, starts, seconds)
    cue_times = [c["start"] for c in cues]
    temp = folder / "render.partial.mp4"
    (folder / "captions.srt").write_text(srt, encoding="utf-8")
    save(folder / "upload.json", metadata(story))
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", "1080x1920", "-r", str(FPS), "-i", "pipe:0", "-i", str(wav),
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-preset", "veryfast", "-crf", "17", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-af", "loudnorm=I=-16:LRA=9:TP=-1.5", "-movflags", "+faststart", str(temp)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        try:
            for n in range(math.ceil(seconds*FPS)):
                now = n/FPS
                active = max(0, bisect.bisect_right(starts, now)-1)
                cue = cues[bisect.bisect_right(cue_times, now)-1]
                i = cue["scene"]
                p = (now-scenes[i])/(scenes[i+1]-scenes[i])
                im = art.frame(story, cue, active, now, p)
                if n == math.ceil(starts[len(story["title"].split())-1]*FPS):
                    im.save(folder / "cover.png")
                encoder.stdin.write(im.tobytes())
        finally:
            encoder.stdin.close()
    if encoder.returncode:
        raise RuntimeError("FFmpeg did not complete the export.")
    info = inspect(temp, seconds)
    temp.replace(folder / "short.mp4")
    # Read back the compressed frames, one at the midpoint of each caption.
    rows = math.ceil(len(cues)/4)
    sheet = Image.new("RGB", (4*270, rows*480))
    for n, start in enumerate(cue_times):
        end = cue_times[n+1] if n+1 < len(cues) else seconds
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-ss", str((start+end)/2),
               "-i", str(folder/"short.mp4"), "-frames:v", "1", "-vf", "scale=270:480",
               "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
        snap = Image.frombytes("RGB", (270, 480), subprocess.check_output(cmd))
        sheet.paste(snap, (n%4*270, n//4*480))
    sheet.save(folder / "proof.jpg", quality=93)
    info.update(opening_seconds=scenes[1]-starts[0], captions=len(cues), words=len(starts),
                digest=digest(folder, OUTPUTS))
    save(folder / "render.json", info)
    return info
