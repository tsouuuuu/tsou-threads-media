"""Publish today's queued Threads carousel.

Reads queue/<YYYY-MM-DD in Asia/Taipei>/ (01.png..NN.png + caption.txt),
creates a carousel through the Threads API and writes posted/<date>.json.
The access token comes from the THREADS_TOKEN env var and is never printed.
Set DRY_RUN=1 to build containers without publishing.
"""
import datetime as dt, json, os, pathlib, sys, time, urllib.parse, urllib.request

API = "https://graph.threads.net/v1.0"
REPO = os.environ.get("GITHUB_REPOSITORY", "tsouuuuu/tsou-threads-media")
TOKEN = os.environ["THREADS_TOKEN"].strip()
DRY = os.environ.get("DRY_RUN") == "1"
date = os.environ.get("POST_DATE") or (dt.datetime.utcnow() + dt.timedelta(hours=8)).strftime("%Y-%m-%d")
root = pathlib.Path(__file__).resolve().parent.parent
qdir, marker = root / "queue" / date, root / "posted" / f"{date}.json"

def call(path, data=None):
    url = f"{API}/{path}"
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace").replace(TOKEN, "***")
        sys.exit(f"API error {e.code} on {path.split('?')[0]}: {msg[:300]}")

def wait(cid):
    for _ in range(24):
        s = call(f"{cid}?fields=status,error_message")
        if s.get("status") == "FINISHED":
            return
        if s.get("status") in ("ERROR", "EXPIRED"):
            sys.exit(f"container {cid} {s}")
        time.sleep(5)
    sys.exit(f"container {cid} not ready")

if marker.exists():
    print(f"{date}: already posted, nothing to do"); sys.exit(0)
if not qdir.is_dir():
    print(f"{date}: nothing queued"); sys.exit(0)

imgs = sorted(p for p in qdir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
if not 2 <= len(imgs) <= 20:
    sys.exit(f"{date}: need 2-20 images, found {len(imgs)}")
caption = (qdir / "caption.txt").read_text(encoding="utf-8").strip()
sha = os.environ.get("GITHUB_SHA", "main")

children = []
for p in imgs:
    url = f"https://raw.githubusercontent.com/{REPO}/{sha}/queue/{date}/{urllib.parse.quote(p.name)}"
    c = call("me/threads", {"media_type": "IMAGE", "is_carousel_item": "true", "image_url": url})
    wait(c["id"]); children.append(c["id"]); print("item ok", p.name)

car = call("me/threads", {"media_type": "CAROUSEL", "children": ",".join(children), "text": caption})
wait(car["id"]); print("carousel container ok")
if DRY:
    print("DRY_RUN: not publishing"); sys.exit(0)

pub = call("me/threads_publish", {"creation_id": car["id"]})
info = call(f"{pub['id']}?fields=permalink,timestamp")
marker.parent.mkdir(exist_ok=True)
meta = {}
if (qdir / "meta.json").exists():
    meta = json.loads((qdir / "meta.json").read_text(encoding="utf-8"))
marker.write_text(json.dumps({"date": date, "id": pub["id"], **info, **meta}, ensure_ascii=False, indent=2), encoding="utf-8")
print("published", info.get("permalink"))
