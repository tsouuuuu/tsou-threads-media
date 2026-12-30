#!/usr/bin/env python3
"""IG 週報：python3 autopilot/ig_report.py [test]
test：只確認鑰匙能用，印出帳號名稱與粉絲數，不寫檔。
需要環境變數 IG_TOKEN（權限 instagram_business_basic、instagram_business_manage_insights）。
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(ROOT, "reports")
TPE = timezone(timedelta(hours=8))
BASES = ["https://graph.facebook.com/v23.0"]
IG_ID = os.environ.get("IG_USER_ID", "17841413955821284")  # tsouuuuu_tsou（經由 Tsou. 粉專）
BASE = None


def get(path, params=None):
    global BASE
    tok = "".join((os.environ.get("IG_TOKEN") or "").split())
    if not tok:
        sys.exit("缺少 IG_TOKEN")
    params = dict(params or {}, access_token=tok)
    last = None
    for base in ([BASE] if BASE else BASES):
        url = f"{base}/{path}?" + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                BASE = base
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"
    raise RuntimeError(f"{path} 失敗 → {last}")


def media_insights(mid, mtype):
    for metrics in ("reach,likes,comments,saved,shares,views,total_interactions",
                    "reach,likes,comments,saved,shares", "reach"):
        try:
            res = get(f"{mid}/insights", {"metric": metrics})
            return {d["name"]: (d.get("values") or [{}])[0].get("value", d.get("total_value", {}).get("value", 0))
                    for d in res.get("data", [])}
        except RuntimeError:
            continue
    return {}


def main():
    me = get(IG_ID, {"fields": "id,username,followers_count,media_count"})
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        print(f"IG 鑰匙可以用 ✅ 帳號 {me.get('username')}｜粉絲 {me.get('followers_count')}｜貼文 {me.get('media_count')}")
        return
    since = datetime.now(timezone.utc) - timedelta(days=7)
    res = get(f"{me['id']}/media", {"fields": "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count", "limit": 50})
    posts = []
    for m in res.get("data", []):
        ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if ts < since:
            continue
        m["insights"] = media_insights(m["id"], m.get("media_type"))
        posts.append(m)
    now = datetime.now(TPE)
    data = {"date": now.strftime("%Y-%m-%d"), "username": me.get("username"),
            "followers": me.get("followers_count"), "post_count": len(posts), "posts": posts}
    reach = sum((p["insights"].get("reach") or 0) for p in posts)
    L = [f"# IG 週報 {data['date']}", "", f"- 粉絲：**{data['followers']}**", f"- 發文：{len(posts)} 篇", f"- 總觸及：{reach:,}", "",
         "| 發文時間 | 類型 | 觸及 | 讚 | 留言 | 收藏 | 分享 | 內容 |", "|---|---|---|---|---|---|---|---|"]
    for p in sorted(posts, key=lambda p: p["timestamp"]):
        i = p["insights"]
        t = datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(TPE).strftime("%m/%d %H:%M")
        cap = (p.get("caption") or "").replace("\n", " ")[:24]
        L.append(f"| {t} | {p.get('media_product_type', p.get('media_type'))} | {i.get('reach', '')} | {i.get('likes', p.get('like_count', ''))} | "
                 f"{i.get('comments', p.get('comments_count', ''))} | {i.get('saved', '')} | {i.get('shares', '')} | {cap} |")
    os.makedirs(REPORTS, exist_ok=True)
    base = os.path.join(REPORTS, f"ig-{data['date']}")
    json.dump(data, open(base + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(base + ".md", "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L[:6]))


if __name__ == "__main__":
    main()
