import io
import json
import shutil
import subprocess
import time
import wave
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

LOCAL = "http://127.0.0.1:8000"
HEADERS = {"X-AudioDrop": "1", "Origin": LOCAL}


def app(tmp_path, **kwargs):
    from backend.app import create_app
    return create_app(tmp_path / "music", tmp_path / "temp", **kwargs)


def sound():
    data = io.BytesIO()
    with wave.open(data, "wb") as f:
        f.setparams((2, 2, 44100, 44100, "NONE", ""))
        f.writeframes(b"\x10\x00\x10\x00" * 44100)
    return data.getvalue()


def send(client, fmt="mp3", name="demo.wav", content=None):
    r = client.post("/api/upload", params={"name": name, "format": fmt},
                    content=sound() if content is None else content)
    assert r.status_code == 200, r.text
    for _ in range(150):
        job = client.get("/api/jobs/" + r.json()["id"]).json()
        if job["state"] in ("ready", "error"):
            return job
        time.sleep(.1)
    pytest.fail("Conversion timed out")


def test_mp3_bitrate_and_duplicate_names(tmp_path):
    with TestClient(app(tmp_path), base_url=LOCAL, headers=HEADERS) as client:
        assert client.get("/").status_code == 200
        j = send(client)
        assert j["state"] == "ready", j
        second = send(client)
        assert second["name"] == "demo (2).mp3"
        out = tmp_path / "music" / "demo.mp3"
        assert client.get("/api/files/" + j["id"]).content == out.read_bytes()
        probe = shutil.which("ffprobe") or r"D:\Programing\Tools\FFmpeg\bin\ffprobe.exe"
        info = json.loads(subprocess.check_output([probe, "-v", "error", "-show_streams",
                                                  "-of", "json", str(out)]))
        track, = info["streams"]
        assert track["codec_name"] == "mp3"
        assert track["bit_rate"] == "192000"
        assert not list((tmp_path / "temp").iterdir())


def test_original_preserves_samples_and_unicode(tmp_path):
    with TestClient(app(tmp_path), base_url=LOCAL, headers=HEADERS) as client:
        j = send(client, "original", "../เพลง.wav")
        assert j["name"] == "เพลง.wav"
        r = client.get("/api/files/" + j["id"])
        assert quote("เพลง.wav") in r.headers["content-disposition"]
        with wave.open(io.BytesIO(r.content)) as f:
            assert f.readframes(44100) == b"\x10\x00\x10\x00" * 44100


def test_failed_file_cleans_up(tmp_path):
    with TestClient(app(tmp_path), base_url=LOCAL, headers=HEADERS) as client:
        j = send(client, content=b"fake file")
        assert j["state"] == "error" and j["message"]
        assert not list((tmp_path / "temp").iterdir())
        assert not list((tmp_path / "music").iterdir())


def test_origin_and_host_checks(tmp_path):
    with TestClient(app(tmp_path), base_url=LOCAL) as client:
        assert client.get("/", headers={"Host": "external.example"}).status_code == 400
        assert client.post("/api/upload?name=test.wav", content=sound()).status_code == 403
        assert client.post("/api/upload?name=test.wav", content=sound(),
                           headers={**HEADERS, "Origin": "https://elsewhere.invalid"}).status_code == 403


def test_family_devices_are_isolated(tmp_path):
    api = app(tmp_path, code="secret-123")
    with TestClient(api, base_url=LOCAL, headers=HEADERS) as a:
        assert a.get("/api/jobs").status_code == 401
        assert a.post("/api/unlock", json={"code": "wrong"}).status_code == 401
        assert a.post("/api/unlock", json={"code": "secret-123"}).is_success
        j = send(a)
        assert a.get("/api/files/" + j["id"]).status_code == 200
        assert not list((tmp_path / "music").glob("*"))
        a.cookies.clear()
        assert a.post("/api/unlock", json={"code": "secret-123"}).is_success
        assert a.get("/api/jobs").json() == []
        assert a.get("/api/files/" + j["id"]).status_code == 404
        assert a.post("/api/folder").status_code == 403
    assert not list((tmp_path / "temp").iterdir())


def test_limit_and_bad_url(tmp_path):
    with TestClient(app(tmp_path), base_url=LOCAL, headers=HEADERS) as client:
        assert client.post("/api/upload?name=big.wav", content=b"x",
                           headers={"Content-Length": "600000000"}).status_code == 413
        assert client.post("/api/link", json={"url": "http://localhost/"}).status_code == 400


@pytest.mark.parametrize("link", ["https://youtu.be/dQw4w9WgXcQ?t=12",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ&list=more",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ"])
def test_one_video_only(link):
    from backend.media import canonical
    assert canonical(link) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.mark.parametrize("link", ["https://youtube.com.attacker.invalid/watch?v=dQw4w9WgXcQ",
    "file:///music.mp3", "https://www.youtube.com/playlist?list=more"])
def test_rejects_untrusted_links(link):
    from backend.media import canonical
    with pytest.raises(ValueError):
        canonical(link)


def test_personal_stop_requests_graceful_shutdown(tmp_path):
    api = app(tmp_path)
    with TestClient(api, base_url=LOCAL, headers=HEADERS) as client:
        stopped = []
        api.state.stop = lambda: stopped.append(True)
        assert client.post("/api/stop").status_code == 200
        assert stopped == [True]


def test_family_cannot_stop_server(tmp_path):
    with TestClient(app(tmp_path, code="home"), base_url=LOCAL, headers=HEADERS) as client:
        client.post("/api/unlock", json={"code": "home"})
        assert client.post("/api/stop").status_code == 403


def test_link_download_against_generated_media(tmp_path, monkeypatch):
    """Replace only external video metadata. Exercise real HTTP transfer and conversion."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from yt_dlp.extractor.youtube import YoutubeIE

    audio = sound()

    class File(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(audio)))
            self.end_headers()
            self.wfile.write(audio)

    with HTTPServer(("127.0.0.1", 0), File) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def metadata(self, url):
            return {"id": "abcdefghijk", "title": "Fixture", "duration": 1, "formats": [
                {"url": f"http://127.0.0.1:{server.server_port}/file.wav",
                 "ext": "wav", "vcodec": "none", "acodec": "pcm_s16le", "format_id": "test"}]}

        monkeypatch.setattr(YoutubeIE, "_real_extract", metadata)
        try:
            with TestClient(app(tmp_path), base_url=LOCAL, headers=HEADERS) as client:
                job = client.post("/api/link", json={"url": "https://youtu.be/abcdefghijk"}).json()
                for _ in range(100):
                    result = client.get("/api/jobs/" + job["id"]).json()
                    if result["state"] != "working":
                        break
                    time.sleep(.1)
                assert result["state"] == "ready", result
                assert result["name"] == "Fixture.mp3"
                assert client.get("/api/files/" + job["id"]).content.startswith(b"ID3")
        finally:
            server.shutdown()
            thread.join()
