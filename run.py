"""Start a personal instance, or explicitly opt in to family sharing."""
import argparse
import ipaddress
import os
import secrets
import shutil
import socket
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from backend.app import ROOT, create_app
from backend.media import tool


def binding(address):
    if address is None:
        return "127.0.0.1", 8000
    ip = ipaddress.IPv4Address(address)
    if not any(ip in ipaddress.ip_network(block) for block in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Select an address on your private home network.")
    return str(ip), 8001


def open_when_ready(url):
    for _ in range(100):
        try:
            with urllib.request.urlopen(url + "/api/status", timeout=.4) as result:
                if result.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(.1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool(name)):
            parser.error(f"{name} is missing. See README.md for installation.")
    address = None
    if args.family:
        addresses = []
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            try:
                binding(ip)
                addresses.append(ip)
            except ValueError:
                pass
        print("Only share on trusted home Wi-Fi. This connection uses plain HTTP.")
        if not addresses:
            parser.error("No private IPv4 address found.")
        for i, ip in enumerate(addresses, 1):
            print(f"  {i}. {ip}")
        choice = input("Choose your home network address by number, or Enter to cancel: ")
        if not choice.isdecimal() or not 1 <= int(choice) <= len(addresses):
            return
        address = addresses[int(choice) - 1]

    host, port = binding(address)
    url = f"http://{host}:{port}"
    code = secrets.token_hex(5) if address else None
    music = Path(os.environ.get("AUDIODROP_MUSIC", r"D:\Music\AudioDrop" if Path("D:/").exists()
                                else str(Path.home() / "Music" / "AudioDrop")))
    app = create_app(music, ROOT / "temp", code=code, host=host)
    print(f"\n  AudioDrop   {url}")
    if code:
        print(f"  Family access code for this session: {code}")
    else:
        print("  Personal mode. Files save to", music)
    print("  Keep this window open. Press Ctrl+C to stop.\n")
    with socket.socket() as sock:
        try:
            sock.bind((host, port))
        except OSError:
            if not args.no_browser and not code:
                try:
                    import json
                    with urllib.request.urlopen(url + "/api/status", timeout=1) as result:
                        if "locked" in json.load(result):
                            webbrowser.open(url)
                            return
                except (OSError, ValueError):
                    pass
            parser.error(f"{url} is already in use. If AudioDrop is running, open that address.")
        if not args.no_browser:
            threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        config = uvicorn.Config(app, host=host, port=port, access_log=False, proxy_headers=False)
        server = uvicorn.Server(config)
        app.state.stop = lambda: setattr(server, "should_exit", True)
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
