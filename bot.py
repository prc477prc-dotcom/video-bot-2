import os, sys, json, subprocess, yt_dlp

urls = [u.strip() for u in os.environ.get("VIDEO_URLS", "").splitlines() if u.strip()]
folder = (os.environ.get("VIDEO_FOLDER") or "General").strip().strip("/") or "General"
if not urls:
    sys.exit("No URLs provided.")

subprocess.run(["gh", "release", "create", "vault", "--title", "Video Vault", "--notes", "Private video storage"], check=False)

videos = []
if subprocess.run(["gh", "release", "download", "vault", "-p", "videos.json", "--clobber"], check=False).returncode == 0:
    with open("videos.json", "r", encoding="utf-8") as f:
        videos = json.load(f)

for link in urls:
    try:
        ydl_opts = {
            "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
            "outtmpl": "vid_%(id)s.%(ext)s",
            "merge_output_format": "mp4",
            "noplaylist": True,
            "http_headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Referer": link,
            },
            "quiet": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=True)
            if "entries" in info:
                info = info["entries"][0]
            fname = os.path.splitext(ydl.prepare_filename(info))[0] + ".mp4"
            title = info.get("title") or link

        subprocess.run(["gh", "release", "upload", "vault", fname, "--clobber"], check=True)
        os.remove(fname)
        videos = [v for v in videos if v["file"] != fname]
        videos.insert(0, {"title": title, "file": fname, "folder": folder, "source": link})
        print(f"Saved to [{folder}]: {title}")
    except Exception as e:
        print(f"Skipped {link}: {e}")

with open("videos.json", "w", encoding="utf-8") as f:
    json.dump(videos, f)
subprocess.run(["gh", "release", "upload", "vault", "videos.json", "--clobber"], check=True)
