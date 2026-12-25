"""Single-video retrieval and local-only media processing."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

BIN = Path(os.getenv("AUDIODROP_BIN", r"D:\Programing\Tools\FFmpeg\bin"))
LIMIT = 500 * 1024**2
FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,wav,flac,ogg,aac,avi,asf,aiff,mpc,mpeg,mpegts"
INPUT = ["-protocol_whitelist", "file", "-format_whitelist", FORMATS]
COPY = {"aac": "m4a", "alac": "m4a", "flac": "flac", "opus": "opus",
        "vorbis": "ogg", "mp3": "mp3", "ac3": "ac3", "eac3": "eac3"}


def tool(name):
    path = BIN / (name + ".exe")
    return str(path) if path.is_file() else shutil.which(name) or name


def canonical(link):
    """Rebuild the URL from an exact host and video ID, discarding playlist parameters."""
    parts = urlsplit(link.strip())
    host, path = parts.netloc.lower(), parts.path.rstrip("/")
    video = ""
    if parts.scheme == "https":
        if host == "youtu.be":
            video = path[1:]
        elif host in {"youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com"}:
            if path == "/watch":
                video = parse_qs(parts.query).get("v", [""])[0]
            elif path.startswith(("/shorts/", "/embed/", "/live/")):
                video = path.split("/", 2)[2]
    if not re.fullmatch(r"[0-9A-Za-z_-]{11}", video):
        raise ValueError("Paste an HTTPS YouTube link to one video.")
    return "https://www.youtube.com/watch?v=" + video


def clean(title):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title)[:110].strip(" .")
    if not name or re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name, re.I):
        name = "Track " + name
    return name.strip()


def retrieve(url, directory, update):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    def hook(status):
        size = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
        done = status.get("downloaded_bytes", 0)
        if done > LIMIT:
            raise DownloadError("File too large")
        update("Receiving audio", min(64, int(60 * done / size) + 5) if size else 10)

    def check(info, *, incomplete=False):
        if info.get("is_live") or (info.get("duration") or 0) > 7200:
            return "Choose a recording up to two hours long."

    options = dict(format="bestaudio",
                   noplaylist=True, outtmpl=str(directory / "source.%(ext)s"),
                   max_filesize=LIMIT, socket_timeout=20, retries=2, fragment_retries=2,
                   js_runtimes={"node": {}}, ffmpeg_location=str(Path(tool("ffmpeg")).parent),
                   cachedir=False, quiet=True, no_warnings=True, match_filter=check,
                   progress_hooks=[hook])
    update("Finding audio", 4)
    try:
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
            if info and info.get("ext"):
                source = Path(downloader.prepare_filename(info))
                if source.is_file() and source.stat().st_size <= LIMIT:
                    return source, info.get("title") or "Audio"
    except DownloadError:
        pass
    raise ValueError("Could not retrieve this track. Check access and your connection, or use a local file. Live streams and videos over 2 hours are unsupported.")


def convert(source, title, fmt, update):
    update("Checking audio", 66)
    data = subprocess.run(
        [tool("ffprobe"), "-v", "error", *INPUT, "-select_streams", "a:0",
         "-show_entries", "stream=codec_name:format=duration", "-of", "json", str(source)],
        capture_output=True, timeout=30)
    tracks = json.loads(data.stdout or b"{}")
    if data.returncode or not tracks.get("streams"):
        raise ValueError("No readable audio track found. Try a different audio or video file.")
    duration = float(tracks.get("format", {}).get("duration", 0) or 0)
    if duration > 7200:
        raise ValueError("Choose a track up to two hours long.")
    if fmt == "original":
        codec = tracks["streams"][0]["codec_name"]
        ext = "wav" if codec.startswith("pcm_") else COPY.get(codec, "mka")
        encoder = ["-c:a", "copy"]
    else:
        ext = "mp3"
        encoder = ["-c:a", "libmp3lame", "-b:a", "192k", "-ac", "2", "-ar", "44100"]
    result = source.parent / ("result." + ext)
    update("Extracting audio" if fmt == "original" else "Encoding MP3", 75)
    cmd = [tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror", *INPUT, "-i", str(source),
           "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
           "-metadata", "title=" + clean(title), *encoder, "-t", "7201", str(result)]
    completed = subprocess.run(cmd, capture_output=True, timeout=600)
    if completed.returncode or not result.is_file() or result.stat().st_size < 32:
        raise ValueError("Conversion failed. Try another file or select MP3.")
    return result, duration


def save(source, folder, title):
    """Create a unique destination, including when another program saves concurrently."""
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, 10001):
        name = clean(title) + (f" ({number})" if number > 1 else "") + source.suffix
        path = folder / name
        try:
            with path.open("xb") as target:
                try:
                    with source.open("rb") as file:
                        shutil.copyfileobj(file, target)
                except Exception:
                    target.close()
                    path.unlink(missing_ok=True)
                    raise
            return path
        except FileExistsError:
            continue
    raise ValueError("Too many copies with this name.")
