"""AudioDrop runs as one local FastAPI process."""
import asyncio
import os
import secrets
import shutil
import tempfile
import time
from contextlib import asynccontextmanager, nullcontext, suppress
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import media

ROOT = Path(__file__).resolve().parents[1]
Format = Literal["mp3", "original"]


class Link(BaseModel):
    url: str
    format: Format = "mp3"


class Unlock(BaseModel):
    code: str


def create_app(library, temp, code=None, host="127.0.0.1"):
    jobs, sessions, attempts = {}, set(), {}
    pending = set()
    worker = asyncio.Semaphore(1)
    temp.mkdir(parents=True, exist_ok=True)
    if not code:
        library.mkdir(parents=True, exist_ok=True)
    allowed = {host} if code else {"127.0.0.1", "localhost"}

    def expire():
        for key, job in list(jobs.items()):
            if job["state"] in ("ready", "error") and time.monotonic() - job["finished"] > 3600:
                if code and job.get("file"):
                    shutil.rmtree(job["file"].parent, ignore_errors=True)
                del jobs[key]

    async def sweep():
        while True:
            await asyncio.sleep(60)
            expire()

    @asynccontextmanager
    async def lifespan(api):
        # Keep private working directories unique across separate app sessions.
        scope = tempfile.TemporaryDirectory(dir=temp, ignore_cleanup_errors=True) if code else nullcontext(temp)
        with scope as root:
            api.state.root = Path(root)
            task = asyncio.create_task(sweep())
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                await asyncio.gather(*pending, return_exceptions=True)

    api = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @api.middleware("http")
    async def guard(request: Request, call_next):
        authority = request.headers.get("host", "").lower()
        if authority.split(":")[0] not in allowed:
            return JSONResponse({"detail": "Invalid host"}, 400)
        if request.method != "GET" and request.method != "HEAD":
            if (request.headers.get("x-audiodrop") != "1" or
                    request.headers.get("origin") != "http://" + authority):
                return JSONResponse({"detail": "Request blocked. Reload AudioDrop."}, 403)
        token = request.cookies.get("ad_session")
        request.state.owner = token if code else "personal"
        if (code and request.url.path.startswith("/api/") and
                request.url.path not in ("/api/unlock", "/api/status") and token not in sessions):
            return JSONResponse({"detail": "Enter the family access code."}, 401)
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        })
        return response

    @api.get("/api/status")
    async def status(request: Request):
        return {"family": bool(code), "locked": bool(code and request.state.owner not in sessions),
                "folder": None if code else str(library)}

    @api.post("/api/unlock")
    async def unlock(request: Request, body: Unlock):
        ip = request.client.host
        now = time.monotonic()
        attempts[ip] = [t for t in attempts.get(ip, []) if now - t < 60]
        if len(attempts[ip]) >= 8:
            raise HTTPException(429, "Try again in a minute.")
        if not code or not secrets.compare_digest(body.code.strip().encode(), code.encode()):
            attempts[ip].append(now)
            raise HTTPException(401, "Incorrect access code.")
        token = secrets.token_urlsafe(32)
        sessions.add(token)
        response = JSONResponse({"ok": True})
        response.set_cookie("ad_session", token, httponly=True, samesite="strict")
        return response

    def public(job):
        return {k: v for k, v in job.items() if k not in ("file", "owner", "finished")}

    def find(key, request):
        job = jobs.get(key)
        if job is None or job["owner"] != request.state.owner:
            raise HTTPException(404, "Track unavailable or expired.")
        return job

    def reserve(request, fmt):
        if sum(j["state"] == "working" for j in jobs.values()) >= 4:
            raise HTTPException(429, "The queue is full. Try again shortly.")
        key = secrets.token_hex(16)
        work = api.state.root / key
        work.mkdir()
        job = dict(id=key, owner=request.state.owner, format=fmt, state="working",
                   message="Queued", percent=1)
        jobs[key] = job
        return job, work

    def process(job, work, src, title, url):
        def update(message, percent):
            job.update(message=message, percent=percent)

        try:
            if url:
                src, title = media.retrieve(url, work, update)
            result, duration = media.convert(src, title, job["format"], update)
            folder = api.state.root / (job["id"] + "-out") if code else library
            saved = media.save(result, folder, title)
            job.update(name=saved.name, file=saved, size=saved.stat().st_size, duration=duration)
        except ValueError as err:
            job["message"] = str(err)
        except Exception:
            job["message"] = "Processing failed. Check free space and FFmpeg, then try again."
        finally:
            shutil.rmtree(work, ignore_errors=True)
            job["finished"] = time.monotonic()
        if "file" in job:
            job.update(state="ready", percent=100, message="Ready")
        else:
            job["state"] = "error"

    def start(job, *args):
        async def run():
            async with worker:
                await run_in_threadpool(process, job, *args)
        task = asyncio.create_task(run())
        pending.add(task)
        task.add_done_callback(pending.discard)
        return {"id": job["id"]}

    @api.post("/api/link")
    async def link(request: Request, body: Link):
        try:
            url = media.canonical(body.url)
        except ValueError:
            raise HTTPException(400, "Paste an HTTPS YouTube link to one video.")
        job, work = reserve(request, body.format)
        return start(job, work, None, None, url)

    @api.post("/api/upload")
    async def upload(request: Request, name: str, format: Format = "mp3"):
        if int(request.headers.get("content-length", 0)) > media.LIMIT:
            raise HTTPException(413, "Choose a file under 500 MB.")
        job, work = reserve(request, format)
        source = work / "input"
        try:
            with source.open("wb") as stream:
                async for chunk in request.stream():
                    if stream.tell() + len(chunk) > media.LIMIT:
                        raise HTTPException(413, "Choose a file under 500 MB.")
                    stream.write(chunk)
                if not stream.tell():
                    raise HTTPException(400, "The selected file is empty.")
        except BaseException:
            jobs.pop(job["id"], None)
            shutil.rmtree(work, ignore_errors=True)
            raise
        return start(job, work, source, Path(name).stem, None)

    @api.get("/api/jobs")
    async def history(request: Request):
        return [public(job) for job in reversed(jobs.values())
                if job["owner"] == request.state.owner and job["state"] == "ready"][:20]

    @api.get("/api/jobs/{key}")
    async def check(key: str, request: Request):
        return public(find(key, request))

    @api.get("/api/files/{key}")
    async def download(key: str, request: Request, preview: bool = False):
        job = find(key, request)
        if job["state"] != "ready" or not job["file"].is_file():
            raise HTTPException(404, "File unavailable.")
        return FileResponse(job["file"], filename=job["name"],
                            content_disposition_type="inline" if preview else "attachment")

    @api.post("/api/stop")
    async def stop():
        if code:
            raise HTTPException(403)
        if any(job["state"] == "working" for job in jobs.values()):
            raise HTTPException(409, "Wait for active conversions to finish.")
        api.state.stop()
        return {"ok": True}

    @api.post("/api/folder")
    async def folder():
        if code:
            raise HTTPException(403)
        library.mkdir(parents=True, exist_ok=True)
        os.startfile(str(library))
        return {"ok": True}

    api.mount("/", StaticFiles(directory=ROOT / "frontend", html=True))
    return api
