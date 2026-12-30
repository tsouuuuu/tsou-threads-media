#!/usr/bin/env python3
"""
Threads 自動化小幫手
  python threads_bot.py viral       # 檢查飄出去的貼文 → 補轉換連結留言（建議每小時跑）
  python threads_bot.py resurface   # 轉發超過 N 天的高品質舊文（建議每天跑一次）
  python threads_bot.py report      # 只印出近期貼文數據，不做任何動作
  python threads_bot.py harvest     # 貼文滿 N 天：記錄成效、備份素材到 library/，更新「可再行銷」清單（每天跑）
  python threads_bot.py refresh     # 延長長效 token（60 天），印出新 token

需要環境變數：THREADS_TOKEN（長效 user access token）
權限：threads_basic, threads_content_publish, threads_manage_insights, threads_manage_replies
"""
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://graph.threads.net/v1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
STATE_PATH = os.path.join(HERE, "state.json")
LIB_DIR = os.path.join(os.path.dirname(HERE), "library")
LIB_PATH = os.path.join(LIB_DIR, "posts.json")
METRICS = "views,likes,replies,reposts,quotes,shares"
TPE = timezone(timedelta(hours=8))


# ---------- 基本工具 ----------
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def token():
    t = os.environ.get("THREADS_TOKEN")
    if not t:
        sys.exit("缺少環境變數 THREADS_TOKEN")
    return t


def call(method, path, params=None, base=API):
    params = dict(params or {})
    params["access_token"] = token()
    url = f"{base}/{path.lstrip('/')}"
    data = None
    if method == "GET":
        url += "?" + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise RuntimeError(f"{method} {path} → HTTP {e.code}: {body}") from None


def parse_ts(s):
    # 例：2026-12-01T08:30:00+0000
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


# ---------- 取資料 ----------
def my_posts(limit=60):
    """抓自己最近的頂層貼文（排除轉發、留言）"""
    posts, after = [], None
    while len(posts) < limit:
        p = {"fields": "id,text,timestamp,permalink,media_type,is_quote_post", "limit": 25}
        if after:
            p["after"] = after
        res = call("GET", "me/threads", p)
        for m in res.get("data", []):
            if m.get("media_type") == "REPOST_FACADE":
                continue
            posts.append(m)
        after = res.get("paging", {}).get("cursors", {}).get("after")
        if not after or not res.get("data"):
            break
    return posts[:limit]


def insights(media_id):
    res = call("GET", f"{media_id}/insights", {"metric": METRICS})
    out = {}
    for item in res.get("data", []):
        vals = item.get("values") or [{}]
        out[item["name"]] = vals[0].get("value", item.get("total_value", {}).get("value", 0)) or 0
    return out


def enrich(posts):
    now = datetime.now(timezone.utc)
    for p in posts:
        try:
            p["m"] = insights(p["id"])
        except RuntimeError as e:
            print("  insights 失敗:", p["id"], e)
            p["m"] = {}
        p["age_h"] = (now - parse_ts(p["timestamp"])).total_seconds() / 3600
        v = p["m"].get("views", 0) or 0
        eng = sum(p["m"].get(k, 0) or 0 for k in ("likes", "replies", "reposts", "quotes", "shares"))
        p["eng"] = eng
        p["er"] = eng / v if v else 0
        time.sleep(0.2)
    return posts


# ---------- 動作 ----------
def publish_reply(reply_to_id, text):
    c = call("POST", "me/threads", {"media_type": "TEXT", "text": text, "reply_to_id": reply_to_id})
    time.sleep(3)  # 官方建議建立容器後稍等再發布
    return call("POST", "me/threads_publish", {"creation_id": c["id"]})


def repost(media_id):
    return call("POST", f"{media_id}/repost")


def short(text, n=28):
    t = (text or "").replace("\n", " ")
    return t[:n] + ("…" if len(t) > n else "")


# ---------- 任務 ----------
def run_report(cfg, state):
    posts = enrich(my_posts(30))
    print(f"{'小時前':>6} {'觀看':>7} {'互動':>5} {'互動率':>6}  內容")
    for p in posts:
        print(f"{p['age_h']:6.0f} {p['m'].get('views', 0):7} {p['eng']:5} {p['er']:6.1%}  {short(p.get('text'))}")


def run_viral(cfg, state):
    vc = cfg["viral"]
    posts = enrich(my_posts(vc["baseline_posts"]))
    baseline = [p["m"].get("views", 0) for p in posts if p["age_h"] > 48] or [0]
    med = statistics.median(baseline)
    threshold = max(vc["min_views"], med * vc["median_multiplier"])
    print(f"近期中位觀看 {med:.0f}，飄出去門檻 {threshold:.0f}")

    done = state.setdefault("link_replied", {})
    for p in posts:
        if p["age_h"] > vc["check_within_hours"] or p["id"] in done:
            continue
        v = p["m"].get("views", 0)
        if v < threshold:
            continue
        text = pick_reply(vc["rules"], p.get("text") or "")
        print(f"🔥 {v} 觀看：{short(p.get('text'))} {p.get('permalink', '')}")
        if not text:
            print("   跟任何主題都不符，不留言")
            continue
        if cfg["dry_run"]:
            print("   [dry_run] 會留言：", text)
            continue
        r = publish_reply(p["id"], text)
        done[p["id"]] = {"at": datetime.now(timezone.utc).isoformat(), "views": v, "reply_id": r.get("id")}
        print("   ✅ 已補連結留言", r.get("id"))


def pick_reply(rules, post_text):
    low = post_text.lower()
    for r in rules:
        if any(k.lower() in low for k in r["keywords"]):
            return r["reply_text"]
    return None


def run_resurface(cfg, state):
    rc = cfg["resurface"]
    if not rc.get("enabled"):
        print("resurface 未啟用")
        return
    posts = enrich(my_posts(60))
    done = state.setdefault("reposted", {})
    pool = [
        p for p in posts
        if rc["min_age_days"] * 24 <= p["age_h"] <= rc["max_age_days"] * 24
        and p["id"] not in done
        and p["m"].get("views", 0) >= rc["min_views"]
    ]
    key = {"engagement_rate": lambda p: p["er"], "views": lambda p: p["m"].get("views", 0),
           "engagement": lambda p: p["eng"]}[rc["rank_by"]]
    pool.sort(key=key, reverse=True)
    if not pool:
        print("沒有符合條件的舊文")
    for p in pool[: rc["per_run"]]:
        print(f"♻️ 轉發 {p['age_h']/24:.1f} 天前、互動率 {p['er']:.1%}：{short(p.get('text'))}")
        if cfg["dry_run"]:
            print("   [dry_run] 不實際轉發")
            continue
        r = repost(p["id"])
        done[p["id"]] = {"at": datetime.now(timezone.utc).isoformat(), "repost_id": r.get("id")}
        print("   ✅ 已轉發", r.get("id"))


# ---------- 素材庫（harvest） ----------
def media_files(post):
    """回傳這篇貼文所有圖片／影片的網址（輪播會展開每一張）"""
    mt = post.get("media_type")
    if mt in ("TEXT_POST", None):
        return []
    if mt == "CAROUSEL_ALBUM":
        kids = call("GET", f"{post['id']}/children", {"fields": "id,media_type,media_url"}).get("data", [])
        return [(k.get("media_type"), k.get("media_url")) for k in kids if k.get("media_url")]
    full = call("GET", post["id"], {"fields": "media_type,media_url"})
    return [(full.get("media_type"), full.get("media_url"))] if full.get("media_url") else []


def download(url, dest, max_mb):
    req = urllib.request.Request(url, headers={"User-Agent": "tsou-bot"})
    with urllib.request.urlopen(req, timeout=60) as r:
        size = int(r.headers.get("Content-Length") or 0)
        if size and size > max_mb * 1024 * 1024:
            return False
        data = r.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        return False
    with open(dest, "wb") as f:
        f.write(data)
    return True


def run_harvest(cfg, state):
    hc = cfg.get("harvest", {})
    after_days = hc.get("snapshot_after_days", 3)
    lib = load_json(LIB_PATH, {})
    posts = my_posts(hc.get("scan_posts", 60))
    new = [p for p in posts if p["id"] not in lib
           and (datetime.now(timezone.utc) - parse_ts(p["timestamp"])).days >= after_days]
    print(f"掃描 {len(posts)} 篇，新進素材庫 {len(new)} 篇")
    for p in enrich(new):
        rec = {
            "date": parse_ts(p["timestamp"]).astimezone(TPE).strftime("%Y-%m-%d"),
            "text": p.get("text") or "",
            "permalink": p.get("permalink", ""),
            "media_type": p.get("media_type"),
            "views": p["m"].get("views", 0),
            "likes": p["m"].get("likes", 0),
            "replies": p["m"].get("replies", 0),
            "reposts": p["m"].get("reposts", 0),
            "shares": p["m"].get("shares", 0),
            "er": round(p["er"], 4),
            "measured_at_days": round(p["age_h"] / 24, 1),
            "files": [],
            "reused": None,
        }
        try:
            for i, (mt, url) in enumerate(media_files(p), 1):
                ext = ".mp4" if mt == "VIDEO" else ".jpg"
                rel = f"media/{rec['date']}_{p['id']}/{i:02d}{ext}"
                dest = os.path.join(LIB_DIR, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                if download(url, dest, hc.get("max_file_mb", 40)):
                    rec["files"].append(rel)
                else:
                    rec["files"].append(f"（檔案太大沒備份）{p.get('permalink', '')}")
        except Exception as e:  # 素材抓不到也照樣記錄成效
            print("  素材備份失敗:", p["id"], e)
        lib[p["id"]] = rec
        print(f"  📦 {rec['date']} 觀看 {rec['views']} 互動率 {rec['er']:.1%}：{short(rec['text'])}")
        time.sleep(0.3)
    os.makedirs(LIB_DIR, exist_ok=True)
    save_json(LIB_PATH, lib)
    write_library_readme(lib, hc)


# ---------- 主題標記 ----------
def topic_of(text, cfg=None):
    """依 config.json 的 topics 規則（由上往下，先符合先用）判斷貼文主題。
    只看開頭 head_chars 個字（鉤子決定主題），避免文末的導購連結把每篇都算成推廣。"""
    cfg = cfg or load_json(CONFIG_PATH, {})
    tc = cfg.get("topics", {})
    low = (text or "")[: tc.get("head_chars", 80)].lower()
    for r in tc.get("rules", []):
        if any(k.lower() in low for k in r["keywords"]):
            return r["name"]
    return tc.get("fallback", "其他")


def topic_table(items, min_posts=1):
    """items: [(topic, views, er, 標題, 連結)] → markdown 表格（依中位觀看排序）"""
    groups = {}
    for t, v, er, title, link in items:
        groups.setdefault(t, []).append((v, er, title, link))
    rows = []
    for t, g in groups.items():
        if len(g) < min_posts:
            continue
        best = max(g, key=lambda x: x[0])
        rows.append((statistics.median([x[0] for x in g]), t, len(g),
                     sum(x[1] for x in g) / len(g), best))
    rows.sort(reverse=True)
    out = ["| 主題 | 篇數 | 中位觀看 | 平均互動率 | 觀看最高的一篇 |", "|---|---:|---:|---:|---|"]
    for med, t, n, er, best in rows:
        out.append(f"| {t} | {n} | {med:,.0f} | {er:.1%} | [{best[2]}]({best[3]})（{best[0]:,}） |")
    return out


def write_library_readme(lib, hc):
    """產生 library/README.md：成效排行 + 可再行銷清單（在 GitHub 上直接看）"""
    cfg = load_json(CONFIG_PATH, {})
    for r in lib.values():  # topic_manual 是手動指定，優先於關鍵字判斷
        r["topic"] = r.get("topic_manual") or topic_of(r["text"], cfg)
    rows = sorted(lib.items(), key=lambda kv: kv[1]["date"], reverse=True)
    today = datetime.now(TPE).date()
    reuse_days = hc.get("reuse_after_days", 10)
    views = sorted((r["views"] for _, r in rows), reverse=True)
    cut = views[max(0, len(views) // 5 - 1)] if views else 0  # 前 20% 觀看門檻
    ers = sorted((r["er"] for _, r in rows), reverse=True)
    er_cut = ers[max(0, len(ers) // 5 - 1)] if ers else 0

    def line(r):
        first = (r["text"].splitlines() or [""])[0][:30].replace("|", "／")
        files = "、".join(f"[{i+1}]({f})" for i, f in enumerate(r["files"]) if f.startswith("media/")) or "－"
        return f"| {r['date']} | {r['topic']} | {r['views']:,} | {r['er']:.1%} | [{first or '（無文字）'}]({r['permalink']}) | {files} |"

    cands = [r for _, r in rows
             if not r.get("reused")
             and (today - datetime.strptime(r["date"], "%Y-%m-%d").date()).days >= reuse_days
             and (r["views"] >= cut or r["er"] >= er_cut)]
    cands.sort(key=lambda r: r["views"], reverse=True)
    head = "| 發文日 | 主題 | 觀看 | 互動率 | 貼文 | 素材 |\n|---|---|---:|---:|---|---|"
    titled = [(r["topic"], r["views"], r["er"],
               (r["text"].splitlines() or [""])[0][:20].replace("|", "／") or "（無文字）", r["permalink"])
              for _, r in rows]
    out = [
        "# 爆款素材庫",
        "",
        f"每天自動更新。貼文發出滿 {hc.get('snapshot_after_days', 3)} 天會記錄成效、備份圖片／影片。",
        "",
        "## 哪個主題最受歡迎",
        "",
        "主題是依 `autopilot/config.json` 的 topics 關鍵字自動判斷；判斷錯的話，在 posts.json 那篇加上 `\"topic_manual\": \"主題名\"` 就會改用你指定的。",
        "",
        *topic_table(titled), "",
        f"## 可以再行銷（發文滿 {reuse_days} 天、觀看或互動率在前 20%、還沒重寫過）",
        "",
        head, *(line(r) for r in cands[:15]), "",
        "改寫並排程後，把 posts.json 裡那篇的 `reused` 填上日期，就不會再出現在這裡。",
        "",
        "## 全部貼文（新到舊）",
        "",
        head, *(line(r) for _, r in rows), "",
    ]
    with open(os.path.join(LIB_DIR, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def run_refresh(cfg, state):
    res = call("GET", "refresh_access_token", {"grant_type": "th_refresh_token"},
               base="https://graph.threads.net")
    print(res["access_token"])  # 由 workflow 接手寫回 GitHub Secret
    print(f"有效 {res.get('expires_in', 0) // 86400} 天", file=sys.stderr)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    cfg = load_json(CONFIG_PATH, {})
    if os.environ.get("DRY_RUN") in ("0", "false"):
        cfg["dry_run"] = False
    state = load_json(STATE_PATH, {})
    fn = {"viral": run_viral, "resurface": run_resurface, "report": run_report, "refresh": run_refresh,
          "harvest": run_harvest}.get(cmd)
    if not fn:
        sys.exit(__doc__)
    fn(cfg, state)
    if cmd in ("viral", "resurface"):
        save_json(STATE_PATH, state)


if __name__ == "__main__":
    main()
