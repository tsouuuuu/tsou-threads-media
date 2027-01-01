"""Publish today's queued Threads posts.

Every folder queue/<YYYY-MM-DD in Asia/Taipei>* is one post: 2-20 images = carousel,
1 image = single image, 0 images = text only (caption.txt). Writes posted/<folder>.json.
If the folder has reply.txt, it is published as the first comment right after the post.
The access token comes from the THREADS_TOKEN env var and is never printed.

Guards:
- Automatic runs only publish between 20:00 and 23:00 Taipei time. GitHub's own schedule
  often starts 5-10 hours late, which used to publish the NEXT day's folder at 2-7 am.
  Passing POST_DATE explicitly (manual run) skips this check.
- caption.txt and reply.txt must be 500 characters or fewer (Threads limit).
- One bad folder does not stop the others; any problem makes the run fail (red) at the end.
- A post whose first comment failed is never published twice: the next run only adds the comment.

Set DRY_RUN=1 to build containers without publishing.
"""
import datetime as dt, json, os, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request

API = "https://graph.threads.net/v1.0"
REPO = os.environ.get("GITHUB_REPOSITORY", "tsouuuuu/tsou-threads-media")
TOKEN = os.environ["THREADS_TOKEN"].strip()
DRY = os.environ.get("DRY_RUN") == "1"
LIMIT = 500
WINDOW = (20, 23)  # Taipei hours: 20:00 <= now < 23:00
PROMISES_COMMENT = re.compile(r"放在留言|留言放了|放留言|連結在留言|在留言區")
now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)
explicit_date = os.environ.get("POST_DATE", "").strip()
date = explicit_date or now.strftime("%Y-%m-%d")
root = pathlib.Path(__file__).resolve().parent.parent


class PostError(Exception):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def call(path, data=None):
    url = f"{API}/{path}"
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace").replace(TOKEN, "***")
        try:
            code = json.loads(msg)["error"]["code"]
        except Exception:
            code = None
        raise PostError(f"API error {e.code} on {path.split('?')[0]}: {msg[:300]}", code)


def wait(cid):
    for _ in range(24):
        s = call(f"{cid}?fields=status,error_message")
        if s.get("status") == "FINISHED":
            return
        if s.get("status") in ("ERROR", "EXPIRED"):
            raise PostError(f"container {cid} {s}")
        time.sleep(5)
    raise PostError(f"container {cid} not ready")


def publish(cid):
    """Publish a container. Threads sometimes answers 'Media Not Found' (code 24) for a
    container that is ready; a container can only be published once, so retrying is safe."""
    for attempt in range(4):
        try:
            return call("me/threads_publish", {"creation_id": cid})["id"]
        except PostError as e:
            if e.code != 24 or attempt == 3:
                raise
            print(f"publish: media not found yet, retry {attempt + 1}")
            time.sleep(15)


def read(path):
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def save(marker, data):
    marker.parent.mkdir(exist_ok=True)
    marker.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def add_reply(qdir, marker, data, reply):
    c = call("me/threads", {"media_type": "TEXT", "text": reply, "reply_to_id": data["id"]})
    wait(c["id"])
    data["reply_id"] = publish(c["id"])
    save(marker, data)
    print(f"{qdir.name}: first comment published")


def build(qdir, imgs, caption, sha):
    urls = [f"https://raw.githubusercontent.com/{REPO}/{sha}/queue/{qdir.name}/{urllib.parse.quote(p.name)}" for p in imgs]
    if not imgs:
        c = call("me/threads", {"media_type": "TEXT", "text": caption})
    elif len(imgs) == 1:
        c = call("me/threads", {"media_type": "IMAGE", "image_url": urls[0], "text": caption})
    else:
        children = []
        for p, url in zip(imgs, urls):
            ci = call("me/threads", {"media_type": "IMAGE", "is_carousel_item": "true", "image_url": url})
            wait(ci["id"]); children.append(ci["id"]); print("item ok", p.name)
        c = call("me/threads", {"media_type": "CAROUSEL", "children": ",".join(children), "text": caption})
    wait(c["id"])
    return c["id"]


def handle(qdir, sha):
    """Returns True if this folder published a new post."""
    marker = root / "posted" / f"{qdir.name}.json"
    caption, reply = read(qdir / "caption.txt"), read(qdir / "reply.txt")
    if len(reply) > LIMIT:
        raise PostError(f"reply.txt is {len(reply)} characters (limit {LIMIT})")
    if marker.exists():
        data = json.loads(marker.read_text(encoding="utf-8"))
        if reply and not data.get("reply_id") and not DRY:
            print(f"{qdir.name}: already posted, adding the missing first comment")
            add_reply(qdir, marker, data, reply)
        else:
            print(f"{qdir.name}: already posted")
        return False
    imgs = sorted(p for p in qdir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    if len(imgs) > 20:
        raise PostError(f"too many images ({len(imgs)})")
    if not imgs and not caption:
        raise PostError("empty folder")
    if len(caption) > LIMIT:
        raise PostError(f"caption.txt is {len(caption)} characters (limit {LIMIT})")
    cid = build(qdir, imgs, caption, sha)
    print(f"{qdir.name}: container ok ({len(imgs)} images, caption {len(caption)}, comment {len(reply)})")
    if DRY:
        if reply:
            print(f"{qdir.name}: would add first comment")
        print("DRY_RUN: not publishing"); return False
    post_id = publish(cid)
    meta = json.loads(read(qdir / "meta.json") or "{}")
    data = {"date": date, "folder": qdir.name, "id": post_id, **meta}
    save(marker, data)  # first of all, so a later error can never cause a second post
    try:
        data.update(call(f"{post_id}?fields=permalink,timestamp")); save(marker, data)
    except PostError as e:
        print(f"{qdir.name}: posted, but could not read its link: {e}")
    print(f"{qdir.name}: published", data.get("permalink"))
    if reply:
        time.sleep(5)
        add_reply(qdir, marker, data, reply)
    elif PROMISES_COMMENT.search(caption):
        raise PostError("posted, but the caption promises a link in the comments and there is no reply.txt")
    return True


def main():
    if not explicit_date and not DRY and not WINDOW[0] <= now.hour < WINDOW[1]:
        print(f"{now:%Y-%m-%d %H:%M} Taipei is outside {WINDOW[0]}:00-{WINDOW[1]}:00, not publishing"); return 0
    folders = sorted(d for d in (root / "queue").glob(f"{date}*") if d.is_dir())
    if not folders:
        print(f"{date}: nothing queued"); return 0
    sha = os.environ.get("QUEUE_SHA") or os.environ.get("GITHUB_SHA", "main")
    failed = False
    for i, qdir in enumerate(folders):
        try:
            if handle(qdir, sha) and i < len(folders) - 1:
                time.sleep(60)
        except (PostError, OSError, ValueError, KeyError) as e:
            print(f"::error::{qdir.name}: {str(e).replace(TOKEN, '***')}"); failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
