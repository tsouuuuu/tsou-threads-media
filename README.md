# tsou-threads-media

Public image host and posting queue for TSOU Threads carousels.

- `queue/YYYY-MM-DD/` — approved cards (`01.png`…) and `caption.txt`, added after review in Notion (status 已排程).
- Every day at 20:30 (Asia/Taipei) the **Post Threads carousel** workflow publishes that day's folder and writes `posted/YYYY-MM-DD.json`.
- The Threads token lives only in the repository secret `THREADS_TOKEN`.

To stop auto-posting: Actions → Post Threads carousel → ⋯ → Disable workflow.
