import os, sys, json, requests, yt_dlp
from huggingface_hub import HfApi, hf_hub_url

HF_TOKEN = os.environ["HF_TOKEN"]
DATASET_ID = "prc477prc/vault2"
urls = [u.strip() for u in os.environ.get("VIDEO_URLS", "").splitlines() if u.strip()]
if not urls:
    sys.exit("No URLs provided.")

api = HfApi(token=HF_TOKEN)

try:
    url = hf_hub_url(repo_id=DATASET_ID, filename="videos.json", repo_type="dataset")
    r = requests.get(url, headers={"Authorization": f"Bearer {HF_TOKEN}"}, timeout=15)
    videos = r.json() if r.ok else []
except Exception:
    videos = []

for link in urls:
    try:
        ydl_opts = {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": "vid_%(id)s.%(ext)s",
            "merge_output_format": "mp4",
            "quiet": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=True)
            fname = os.path.splitext(ydl.prepare_filename(info))[0] + ".mp4"
            title = info.get("title", "Saved Video")

        api.upload_file(path_or_fileobj=fname, path_in_repo=fname, repo_id=DATASET_ID, repo_type="dataset")
        os.remove(fname)
        videos.insert(0, {"title": title, "file": fname})
        print(f"Uploaded: {title}")
    except Exception as e:
        print(f"Skipped {link}: {e}")

with open("videos.json", "w", encoding="utf-8") as f:
    json.dump(videos, f)
api.upload_file(path_or_fileobj="videos.json", path_in_repo="videos.json", repo_id=DATASET_ID, repo_type="dataset")
