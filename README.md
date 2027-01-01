# tsou-threads-media

Public image host and posting queue for TSOU Threads carousels.

- `queue/YYYY-MM-DD/` — approved cards (`01.png`…) and `caption.txt`, added after review in Notion (status 已排程). Optional `reply.txt` = first comment, published right after the post.
- Every day at 20:30 and 21:00 (Asia/Taipei) the **Post Threads carousel** workflow publishes that day's folder and writes `posted/YYYY-MM-DD.json`. The second run only fills in what the first one missed.
- Automatic runs outside 20:00–23:00 publish nothing (GitHub's own schedule often starts hours late). To publish at another time, run the workflow by hand with `post_date` filled in and `dry_run` = 0.
- `caption.txt` and `reply.txt` over 500 characters are refused, and the run turns red.
- The Threads token lives only in the repository secret `THREADS_TOKEN`.

To stop auto-posting: Actions → Post Threads carousel → ⋯ → Disable workflow.

## Threads autopilot（autopilot/）
- 每小時：澳洲相關貼文爆了（觀看 > 近期中位數 ×3 且 ≥3000）→ 自動留指南針連結，每篇一次
- 每天 12:07：轉發一篇 3–30 天前互動率最高、還沒轉過的貼文
- 每天 23:43：貼文滿 3 天 → 記錄成效、備份圖片／影片到 `library/`；`library/README.md` 列出「可以再行銷」的貼文（滿 10 天、前 20%）
- 每篇貼文會依開頭的關鍵字自動標主題（`config.json` 的 `topics`），素材庫和週報都會列出「哪個主題最受歡迎」
- 規則與文案在 `autopilot/config.json`；`dry_run: true` 時只列出會做什麼
- 停用：Actions → Threads autopilot → ⋯ → Disable workflow
- 每週日 08:13：脆週報寫到 `reports/threads-YYYY-MM-DD.md`（09:23 Claude 會整理成 Notion 週報）
