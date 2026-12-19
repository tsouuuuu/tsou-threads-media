#!/usr/bin/env python3
"""
Threads 自動化小幫手
  python threads_bot.py viral       # 檢查飄出去的貼文 → 補轉換連結留言（建議每小時跑）
  python threads_bot.py resurface   # 轉發超過 N 天的高品質舊文（建議每天跑一次）
  python threads_bot.py report      # 只印出近期貼文數據，不做任何動作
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
from datetime import datetime, timezone

API = "https://graph.threads.net/v1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
STATE_PATH = os.path.join(HERE, "state.json")
METRICS = "views,likes,replies,reposts,quotes,shares"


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
    fn = {"viral": run_viral, "resurface": run_resurface, "report": run_report, "refresh": run_refresh}.get(cmd)
    if not fn:
        sys.exit(__doc__)
    fn(cfg, state)
    if cmd in ("viral", "resurface"):
        save_json(STATE_PATH, state)


if __name__ == "__main__":
    main()
