"""Queue today's approved carousel straight from Notion (no Claude needed).

Reads the 💰澳打銷售內容日曆 database with the NOTION_TOKEN integration secret.
Picks rows dated today (Asia/Taipei), 平台 contains Threads, 形式 contains 輪播,
狀態 = 已排程, 主題 not starting with 里程碑｜. Takes the earliest-created row,
downloads the newest .zip in its page body, and writes queue/<date>/ with
01.png… + caption.txt + meta.json, plus reply.txt (first comment) when the page has a
「Threads 第一則留言」 section. Does nothing if today's folder or posted file
already exists, so it is safe next to the Claude backup task.
Exit code is always 0 so a Notion problem never blocks posting an already-queued folder.
"""
import datetime as dt, io, json, os, pathlib, re, sys, urllib.request, zipfile

DB = os.environ.get("NOTION_DB", "429a9e77c12c8153a06dfebe034d069f")
TOKEN = os.environ.get("NOTION_TOKEN", "").strip()
date = os.environ.get("POST_DATE") or (dt.datetime.utcnow() + dt.timedelta(hours=8)).strftime("%Y-%m-%d")
root = pathlib.Path(__file__).resolve().parent.parent
qdir = root / "queue" / date


def log(msg):
    print(f"[notion] {msg}")


def api(path, body=None):
    req = urllib.request.Request(
        f"https://api.notion.com/v1/{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={"Authorization": f"Bearer {TOKEN}", "Notion-Version": "2022-06-28",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def prop_names(p):
    t = p.get("type")
    v = p.get(t)
    if t in ("multi_select",):
        return [o["name"] for o in v]
    if t in ("select", "status"):
        return [v["name"]] if v else []
    if t in ("title", "rich_text"):
        return ["".join(x.get("plain_text", "") for x in v)]
    return []


def main():
    if not TOKEN:
        log("NOTION_TOKEN not set, skipping"); return
    if qdir.exists() or (root / "posted" / f"{date}.json").exists():
        log(f"{date} already queued/posted"); return
    res = api(f"databases/{DB}/query", {
        "filter": {"property": "日期", "date": {"equals": date}},
        "sorts": [{"timestamp": "created_time", "direction": "ascending"}]})
    rows = []
    for page in res.get("results", []):
        pr = page["properties"]
        title = prop_names(pr.get("主題", {}))[0] if pr.get("主題") else ""
        if ("Threads" in prop_names(pr.get("平台", {})) and "輪播" in prop_names(pr.get("形式", {}))
                and "已排程" in prop_names(pr.get("狀態", {})) and not title.startswith("里程碑｜")):
            rows.append((page, title))
    if not rows:
        log(f"{date}: no 已排程 carousel row"); return
    if len(rows) > 1:
        log("more than one row, using earliest: " + " / ".join(t for _, t in rows))
    page, title = rows[0]

    # newest .zip file block in the page body (top level)
    zips, cursor, reply, in_reply = [], None, "", False
    while True:
        r = api(f"blocks/{page['id']}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
        for b in r["results"]:
            words = "".join(x.get("plain_text", "") for x in b.get(b["type"], {}).get("rich_text", []))
            if b["type"].startswith("heading_"):
                in_reply = "第一則留言" in words
            elif in_reply and not reply and b["type"] in ("code", "paragraph") and words.strip():
                reply = words.strip()
            if b["type"] in ("file", "pdf"):
                f = b[b["type"]]
                url = f.get("file", {}).get("url") or f.get("external", {}).get("url", "")
                name = f.get("name") or url.split("?")[0].rsplit("/", 1)[-1]
                if name.lower().endswith(".zip"):
                    zips.append((name, url))
        if not r.get("has_more"):
            break
        cursor = r["next_cursor"]
    if not zips:
        log(f"{title}: no .zip in page body"); return
    name, url = zips[-1]
    with urllib.request.urlopen(url, timeout=120) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))

    files = {n: n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n}
    pick = lambda pat: sorted(n for n in files if re.fullmatch(pat, n, re.I))
    imgs = pick(r"(?:.*/)?Threads/\d+\.(png|jpe?g)") or pick(r"\d+\.(png|jpe?g)")
    if not 2 <= len(imgs) <= 20:
        log(f"{title}: need 2-20 images, found {len(imgs)}"); return
    capn = [n for n in files if n.rsplit("/", 1)[-1] == "caption.txt"]
    capn = sorted(capn, key=lambda n: ("Threads/" not in n, n.count("/")))
    if not capn:
        log(f"{title}: no caption.txt in zip"); return
    caption = z.read(capn[0]).decode("utf-8").strip()
    if "【補" in caption or not caption:
        log(f"{title}: caption has 【補：】 or is empty"); return
    if len(caption) > 500 or len(reply) > 500:
        log(f"{title}: over 500 characters (caption {len(caption)}, comment {len(reply)})"); return

    # duplicate check against posts from the last 30 days
    cutoff = (dt.date.fromisoformat(date) - dt.timedelta(days=30)).isoformat()
    for pf in (root / "posted").glob("*.json"):
        try:
            old = json.loads(pf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if old.get("date", "") >= cutoff and (old.get("topic") == title or old.get("notion_url", "").endswith(page["id"].replace("-", ""))):
            log(f"{title}: looks like a repeat of {pf.name}, skipping"); return

    qdir.mkdir(parents=True)
    for i, n in enumerate(imgs, 1):
        ext = n.rsplit(".", 1)[-1].lower().replace("jpeg", "jpg")
        (qdir / f"{i:02d}.{ext}").write_bytes(z.read(n))
    (qdir / "caption.txt").write_text(caption + "\n", encoding="utf-8")
    if reply:
        (qdir / "reply.txt").write_text(reply + "\n", encoding="utf-8")
    (qdir / "meta.json").write_text(json.dumps(
        {"notion_url": f"https://app.notion.com/p/{page['id'].replace('-', '')}", "topic": title},
        ensure_ascii=False), encoding="utf-8")
    log(f"queued {date}: {title} ({len(imgs)} images from {name})")
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write("queued=1\n")


try:
    main()
except Exception as e:  # never block the publish step
    msg = str(e).replace(TOKEN, "***") if TOKEN else str(e)
    log(f"failed: {type(e).__name__}: {msg[:300]}")
sys.exit(0)
