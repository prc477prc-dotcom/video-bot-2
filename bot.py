import os
import re
import json
import time
import base64
import subprocess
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


def upload_release_asset(release_id, filepath, name, content_type="video/mp4"):
    with open(filepath, "rb") as f:
        requests.post(
            f"https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets?name={name}",
            headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": content_type},
            data=f,
        )


def upload_repo_file(repo_path, raw_bytes, message):
    api_url = f"https://api.github.com/repos/{REPO}/contents/{repo_path}"
    r = requests.get(api_url, headers=HEADERS)
    sha = r.json().get("sha") if r.status_code == 200 else None
    payload = {
        "message": message,
        "content": base64.b64encode(raw_bytes).decode("utf-8"),
    }
    if sha:
        payload["sha"] = sha
    res = requests.put(api_url, headers=HEADERS, json=payload)
    return res.status_code in (200, 201)


def load_repo_index(existing_assets):
    r = requests.get(f"https://api.github.com/repos/{REPO}/contents/videos.json", headers=HEADERS)
    if r.status_code == 200:
        data = r.json()
        raw = base64.b64decode(data["content"]).decode("utf-8")
        return json.loads(raw), data["sha"]
    if "videos.json" in existing_assets:
        dl = requests.get(f"https://github.com/{REPO}/releases/download/vault/videos.json?t={int(time.time())}")
        if dl.ok:
            return dl.json(), None
    return [], None


def make_thumbnail(video_path, jpg_path):
    for ts in ("00:00:02", "00:00:00"):
        subprocess.run(
            ["ffmpeg", "-y", "-ss", ts, "-i", video_path, "-vframes", "1", "-q:v", "5", "-vf", "scale=480:-1", jpg_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if os.path.exists(jpg_path) and os.path.getsize(jpg_path) > 0:
            return True
    return False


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
videos, index_sha = load_repo_index(existing_assets)
changed = index_sha is None and len(videos) > 0

# Generate fast CDN thumbnails inside repo thumbs/ folder for existing videos
for v in videos:
    v_file = v.get("file", "")
    t_name = os.path.splitext(v_file)[0] + ".jpg"
    repo_thumb = f"thumbs/{t_name}"
    if v_file and v.get("thumb_repo") != repo_thumb:
        vid_url = f"https://github.com/{REPO}/releases/download/vault/{v_file}"
        r = requests.get(vid_url, stream=True)
        if r.ok:
            with open(v_file, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    f.write(chunk)
            if make_thumbnail(v_file, t_name):
                with open(t_name, "rb") as img_f:
                    if upload_repo_file(repo_thumb, img_f.read(), f"Add thumbnail {t_name}"):
                        v["thumb_repo"] = repo_thumb
                        changed = True
                os.remove(t_name)
            os.remove(v_file)

known_sources = {v.get("source_url") for v in videos if v.get("source_url")}
known_titles = {v.get("title") for v in videos if v.get("title")}

ydl_opts = {
    "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best",
    "merge_output_format": "mp4",
    "outtmpl": "dl_%(id)s.%(ext)s",
    "quiet": True,
    "no_warnings": True,
    "ignoreerrors": True,
}

for raw_url in URLS:
    if raw_url in known_sources:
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
                    continue
                fname = ydl.prepare_filename(entry)
                mp4_name = os.path.splitext(fname)[0] + ".mp4"
                local_file = mp4_name if os.path.exists(mp4_name) else fname
                if os.path.exists(local_file):
                    base_id = f"vid_{int(time.time())}_{entry.get('id', 'file')}"
                    asset_name = f"{base_id}.mp4"
                    thumb_name = f"{base_id}.jpg"
                    repo_thumb = f"thumbs/{thumb_name}"
                    if asset_name not in existing_assets:
                        upload_release_asset(rel_id, local_file, asset_name, "video/mp4")
                        saved_thumb = ""
                        if make_thumbnail(local_file, thumb_name):
                            with open(thumb_name, "rb") as img_f:
                                if upload_repo_file(repo_thumb, img_f.read(), f"Add thumbnail {thumb_name}"):
                                    saved_thumb = repo_thumb
                            os.remove(thumb_name)
                        videos.insert(0, {
                            "title": title,
                            "file": asset_name,
                            "thumb_repo": saved_thumb,
                            "folder": FOLDER,
                            "source_url": raw_url,
                        })
                        known_sources.add(raw_url)
                        known_titles.add(title)
                        changed = True
                    os.remove(local_file)
            break

if changed:
    upload_repo_file("videos.json", json.dumps(videos, indent=2).encode("utf-8"), "Update videos.json")
    print("Updated videos.json and thumbs/ successfully.")
