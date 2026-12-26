# AudioDrop

A small, self-hosted Windows web app for turning a local file or one authorized YouTube video into an audio track. The source code is public. Each installation runs on its own PC, and personal mode only accepts connections from that computer.

## Personal use

1. Double-click **start.bat**. Leave its window open. The page opens at [127.0.0.1 on port 8000](http://127.0.0.1:8000).
2. Paste a video link, or choose **Local file** and select or drop an audio or video file.
3. Choose **MP3** for 192 kbps stereo at 44.1 kHz. **Original audio** copies the first audio stream without another lossy encode. The container or metadata may change.
4. Click **Convert to MP3** or **Extract audio**. The newest file appears under **Recent tracks** with preview and download controls.
5. **Open folder** shows tracks saved automatically in the project's `Music/` folder. Git ignores this entire folder. The download button saves another copy through your browser. Existing names receive a number.
6. Use **? → Stop personal server** or press Ctrl+C in the launcher. Closing the browser alone leaves the server running.

Personal mode binds to 127.0.0.1. Any user or program on the same computer can reach this local service. Recent tracks shows the last 20 completed jobs from the past hour in this process. Personal files stay on disk when the list clears.

## Occasional family access

1. Start **family.bat** on a trusted private home network. Select the home Wi-Fi or Ethernet IPv4 address from the numbered list. Check the adapter in Windows network settings if several addresses appear.
2. Give family members the displayed address including port 8001 and the session code. They open that address in a browser on the same network. They do not need GitHub or Python.
3. Each browser signs in with the code and gets its own session. Download the results before the hour expires or the host stops. This mode does not expose your personal music folder.
4. Press Ctrl+C in the family window to end sharing and discard temporary results. A new launch generates a new code.

The connection uses HTTP. People on the network could intercept the code or media. Use only trusted home Wi-Fi, keep the firewall enabled and avoid port forwarding. Windows Firewall or guest Wi-Fi isolation can prevent a connection. If Windows prompts for access, restrict it to your trusted private network. The Paste button may need clipboard permission or localhost. Standard paste works in the input.

## Limits and privacy

- Single recorded videos only. Playlist parameters are discarded. The input limits are 500 MiB and two hours. Up to four jobs can be active or waiting, with one conversion at a time per server.
- Only use media you have permission to download and convert. Review the [YouTube Terms](https://www.youtube.com/static?template=terms). For your own videos, [YouTube Studio](https://support.google.com/youtube/answer/56100?hl=en) can provide a local file.
- Link processing contacts YouTube through yt-dlp and requires internet. Access restrictions, changes to YouTube or network issues can cause failure. No browser cookies or account passwords are imported. Local conversion works offline.
- Local files travel to the host PC in family mode. Temporary working files are under `temp` and excluded from Git. After a crash, close both servers before clearing any leftover temporary files.
- Keep FFmpeg and yt-dlp current. Use only trusted files. There is no public hosting or telemetry.

## Setup on another Windows computer

Install Python 3.12, Node.js 22 or newer and a Windows FFmpeg build with ffprobe and libmp3lame. [FFmpeg's download page](https://ffmpeg.org/download.html) links to Windows builds. The [Gyan essentials package](https://www.gyan.dev/ffmpeg/builds/) includes the required tools.

The launcher looks in `D:\Programing\Tools\FFmpeg\bin` and then PATH. Set `AUDIODROP_BIN` to choose a different bin directory. Set `AUDIODROP_MUSIC` to choose a different personal output directory. The default `Music/` folder is created beside `start.bat` on first launch. Back it up separately before deleting or replacing the project directory.

Clone this repository or download and extract the source ZIP. Run **setup.bat** once, then **start.bat**. Setup creates an isolated Python environment. To update yt-dlp, update the pin in requirements.txt, rerun setup and test before sharing.

## Development

Run in PowerShell from the project root.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run.py --no-browser
```

FastAPI serves the frontend and job API in one process. FFmpeg and yt-dlp run off the request loop. Job history and session tokens are in memory. Use one worker per app instance.

Tests cover link validation, local HTTP retrieval using generated media and simulated video metadata, transcoding, audio copying, Unicode filenames, collisions, cleanup, session isolation and launch policies. They do not download songs or require live YouTube access.
