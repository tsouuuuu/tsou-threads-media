#!/usr/bin/env python3
"""脆週報：整理過去 7 天的貼文數據，寫成 reports/threads-YYYY-MM-DD.md 和 .json
用法：THREADS_TOKEN=... python3 autopilot/weekly_report.py
"""
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import threads_bot as tb  # 共用 API 工具

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(ROOT, "reports")
TPE = timezone(timedelta(hours=8))


def followers():
    res = tb.call("GET", "me/threads_insights", {"metric": "followers_count"})
    for item in res.get("data", []):
        if item["name"] == "followers_count":
            return item.get("total_value", {}).get("value", 0)
    return None


def previous_report():
    files = sorted(glob.glob(os.path.join(REPORTS, "threads-*.json")))
    if not files:
        return None
    with open(files[-1], encoding="utf-8") as f:
        return json.load(f)


def pct(a, b):
    if not b:
        return ""
    d = (a - b) / b
    return f"（{'+' if d >= 0 else ''}{d:.0%}）"


def main():
    os.makedirs(REPORTS, exist_ok=True)
    now = datetime.now(TPE)
    posts = [p for p in tb.enrich(tb.my_posts(80)) if p["age_h"] <= 24 * 7]
    total_views = sum(p["m"].get("views", 0) for p in posts)
    total_eng = sum(p["eng"] for p in posts)
    fc = followers()
    prev = previous_report()

    data = {
        "date": now.strftime("%Y-%m-%d"),
        "followers": fc,
        "post_count": len(posts),
        "views": total_views,
        "engagement": total_eng,
        "posts": [
            {"text": (p.get("text") or "")[:80], "permalink": p.get("permalink"),
             "posted": p["timestamp"], "metrics": p["m"], "engagement_rate": round(p["er"], 4)}
            for p in posts
        ],
    }

    L = [f"# 脆週報 {data['date']}", ""]
    L.append(f"- 粉絲：**{fc}**" + (f"（本週 {fc - prev['followers']:+d}）" if prev and prev.get("followers") is not None and fc is not None else ""))
    L.append(f"- 發文：{len(posts)} 篇")
    L.append(f"- 總觀看：{total_views:,}" + (pct(total_views, prev["views"]) if prev else ""))
    L.append(f"- 總互動：{total_eng:,}" + (pct(total_eng, prev["engagement"]) if prev else ""))
    L += ["", "## 觀看最多 Top 3"]
    for p in sorted(posts, key=lambda p: p["m"].get("views", 0), reverse=True)[:3]:
        L.append(f"- {p['m'].get('views', 0):,} 觀看｜{tb.short(p.get('text'), 40)}｜{p.get('permalink', '')}")
    L += ["", "## 互動率最高 Top 3（大家真的有感的）"]
    for p in sorted([p for p in posts if p["m"].get("views", 0) >= 300], key=lambda p: p["er"], reverse=True)[:3]:
        L.append(f"- {p['er']:.1%}｜{tb.short(p.get('text'), 40)}｜{p.get('permalink', '')}")
    L += ["", "## 本週各主題表現", ""]
    L += tb.topic_table([(tb.topic_of(p.get("text")), p["m"].get("views", 0), p["er"],
                          tb.short(p.get("text"), 20).replace("|", "／"), p.get("permalink", ""))
                         for p in posts])
    L += ["", "## 全部貼文", "", "| 發文時間 | 觀看 | 互動 | 互動率 | 內容 |", "|---|---|---|---|---|"]
    for p in sorted(posts, key=lambda p: p["timestamp"]):
        t = tb.parse_ts(p["timestamp"]).astimezone(TPE).strftime("%m/%d %H:%M")
        L.append(f"| {t} | {p['m'].get('views', 0):,} | {p['eng']} | {p['er']:.1%} | {tb.short(p.get('text'), 30)} |")

    base = os.path.join(REPORTS, f"threads-{data['date']}")
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main()
