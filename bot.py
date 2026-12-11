import os
import re
import json
import time
import urllib.parse
import requests
import yt_dlp

REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GITHUB_TOKEN"]
URLS = [u.strip() for u in os.environ.get("INPUT_URLS", "").splitlines() if u.strip()]
FOLDER = os.environ.get("INPUT_FOLDER", "General").strip().strip("/") or "General"
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github.v3+json"}


def get_or_create_release():
    r = requests.get(f"https://api.github.com/repos/{REPO}/releases/tags/vault", headers=HEADERS)
    if r.status_code == 200:
        return r.json()
    return requests.post(
        f"https://api.github.com/repos/{REPO}/releases",
        headers=HEADERS,
        json={"tag_name": "vault", "name": "Video Vault"},
    ).json()


def upload_asset(release_id, filepath, name, content_type="video/mp4"):
    with open(filepath, "rb") as f:
        requests.post(
            f"https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets?name={name}",
            headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": content_type},
            data=f,
        )


def find_video_urls_on_page(page_url):
    found = [page_url]
    try:
        html = requests.get(page_url, timeout=15, headers={"User-Agent": "Mozilla/5.0"}).text
        for match in re.findall(r'https?://[^\s"\'<>]+?\.(?:mp4|m3u8|webm)(?:\?[^\s"\'<>]*)?', html, re.I):
            found.append(urllib.parse.unquote(match))
        for match in re.findall(r'<(?:video|source|iframe)[^>]+src=["\']([^"\']+)["\']', html, re.I):
            full = urllib.parse.urljoin(page_url, match)
            if full.startswith("http"):
                found.append(full)
    except Exception:
        pass
    return list(dict.fromkeys(found))


release = get_or_create_release()
rel_id = release["id"]
existing_assets = {a["name"]: a["id"] for a in release.get("assets", [])}

videos = []
if "videos.json" in existing_assets:
    dl = requests.get(f"https://github.com/{REPO}/releases/download/vault/videos.json?t={int(time.time())}")
    if dl.ok:
        videos = dl.json()

known_sources = {v.get("source_url") for v in videos if v.get("source_url")}
known_titles = {v.get("title") for v in videos if v.get("title")}

ydl_opts = {
    "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
    "merge_output_format": "mp4",
    "outtmpl": "dl_%(id)s.%(ext)s",
    "quiet": True,
    "no_warnings": True,
    "ignoreerrors": True,
}

new_count = 0
for raw_url in URLS:
    if raw_url in known_sources:
        print(f"Skipping already saved URL: {raw_url}")
        continue

    candidates = find_video_urls_on_page(raw_url)
    for target_url in candidates:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_url, download=True)
            if not info:
                continue
            entries = info["entries"] if "entries" in info else [info]
            for entry in entries:
                if not entry:
                    continue
                title = entry.get("title", "Saved Video")
                if title in known_titles:
                    print(f"Skipping duplicate title: {title}")
                    continue
                fname = ydl.prepare_filename(entry)
                mp4_name = os.path.splitext(fname)[0] + ".mp4"
                local_file = mp4_name if os.path.exists(mp4_name) else fname
                if os.path.exists(local_file):
                    asset_name = f"vid_{int(time.time())}_{entry.get('id', 'file')}.mp4"
                    if asset_name not in existing_assets:
                        upload_asset(rel_id, local_file, asset_name)
                        videos.insert(0, {
                            "title": title,
                            "file": asset_name,
                            "folder": FOLDER,
                            "source_url": raw_url,
                        })
                        known_sources.add(raw_url)
                        known_titles.add(title)
                        new_count += 1
                    os.remove(local_file)
            break

if new_count > 0:
    with open("videos.json", "w", encoding="utf-8") as f:
        json.dump(videos, f, indent=2)
    if "videos.json" in existing_assets:
        requests.delete(
            f"https://api.github.com/repos/{REPO}/releases/assets/{existing_assets['videos.json']}",
            headers=HEADERS,
        )
    upload_asset(rel_id, "videos.json", "videos.json", "application/json")
    print(f"Added {new_count} new videos.")
else:
    print("No new videos to add.")
