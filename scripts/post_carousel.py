"""Publish today's queued Threads posts.

Every folder queue/<YYYY-MM-DD in Asia/Taipei>* is one post: 2-20 images = carousel,
1 image = single image, 0 images = text only (caption.txt). Writes posted/<folder>.json.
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

folders = sorted(d for d in (root / "queue").glob(f"{date}*") if d.is_dir())
if not folders:
    print(f"{date}: nothing queued"); sys.exit(0)
sha = os.environ.get("QUEUE_SHA") or os.environ.get("GITHUB_SHA", "main")
failed = False
for qdir in folders:
    marker = root / "posted" / f"{qdir.name}.json"
    if marker.exists():
        print(f"{qdir.name}: already posted"); continue
    imgs = sorted(p for p in qdir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    if len(imgs) > 20:
        print(f"{qdir.name}: too many images ({len(imgs)})"); failed = True; continue
    capfile = qdir / "caption.txt"
    caption = capfile.read_text(encoding="utf-8").strip() if capfile.exists() else ""
    urls = [f"https://raw.githubusercontent.com/{REPO}/{sha}/queue/{qdir.name}/{urllib.parse.quote(p.name)}" for p in imgs]
    if len(imgs) == 0:
        if not caption:
            print(f"{qdir.name}: empty"); failed = True; continue
        c = call("me/threads", {"media_type": "TEXT", "text": caption})
    elif len(imgs) == 1:
        c = call("me/threads", {"media_type": "IMAGE", "image_url": urls[0], "text": caption})
    else:
        children = []
        for p, url in zip(imgs, urls):
            ci = call("me/threads", {"media_type": "IMAGE", "is_carousel_item": "true", "image_url": url})
            wait(ci["id"]); children.append(ci["id"]); print("item ok", p.name)
        c = call("me/threads", {"media_type": "CAROUSEL", "children": ",".join(children), "text": caption})
    wait(c["id"]); print(f"{qdir.name}: container ok ({len(imgs)} images)")
    if DRY:
        print("DRY_RUN: not publishing"); continue
    pub = call("me/threads_publish", {"creation_id": c["id"]})
    info = call(f"{pub['id']}?fields=permalink,timestamp")
    meta = json.loads((qdir / "meta.json").read_text(encoding="utf-8")) if (qdir / "meta.json").exists() else {}
    marker.parent.mkdir(exist_ok=True)
    marker.write_text(json.dumps({"date": date, "folder": qdir.name, "id": pub["id"], **info, **meta}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{qdir.name}: published", info.get("permalink"))
    time.sleep(60)
sys.exit(1 if failed else 0)
