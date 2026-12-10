# notify_run.py - workhub LINE 推播執行腳本（v0.5）
# 用法：
#   python notify_run.py              檢查一遍，該發的就發（給 Windows 工作排程器每 10～15 分鐘跑一次）
#   python notify_run.py --dry-run    只預覽「會發什麼」，不連 LINE
#   python notify_run.py --test       發一則測試訊息，確認 token／userId
#   python notify_run.py --preview    印出今天的晨間簡報文字（不發、不記錄）
#   python notify_run.py --sync       發之前先同步 Gmail／日曆並分析信件（簡報資料才是新的）
#   python notify_run.py --loop       常駐，每 60 秒檢查一次（Ctrl+C 結束）
# 設定都在 config.py 第 13 節（真實 token 放 config_local.py）。

import argparse
import sys
import time

from database.db_schema import init_db
from modules.timeutil import now_local
from services.notifiers import get_notifier
from services import notify_jobs
from services.secretary import gather, build_briefing


def _sync():
    from services.calendar_sync import sync_calendar
    from services.gmail_sync import sync_gmail
    from services.mail_ai import summarize_pending
    for label, fn in (("Gmail", sync_gmail), ("日曆", sync_calendar), ("AI 分析", summarize_pending)):
        r = fn()
        print(f"[sync] {label}：{'失敗 ' + r['error'] if r.get('error') else '完成'}")


def _print_results(results, mode_text):
    print(f"[{now_local():%Y-%m-%d %H:%M}] 模式：{mode_text}")
    if not results:
        print("  沒有需要發送的訊息")
    for r in results:
        print(f"  ▸ {r['type']}：{r['status']}" + (f"（{r['error']}）" if r["error"] else ""))
        for line in r["text"].splitlines():
            print(f"      {line}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="workhub LINE 推播")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    args = ap.parse_args(argv)

    init_db()
    notifier, mode_text = get_notifier(force_dry=args.dry_run)

    if args.preview:
        print(notify_jobs.build_morning_text(build_briefing(gather())))
        return 0
    if args.test:
        _print_results([notify_jobs.send_test(notifier)], mode_text)
        return 0

    def once():
        if args.sync:
            _sync()
        _print_results(notify_jobs.run_once(notifier=notifier), mode_text)

    if not args.loop:
        once()
        return 0
    print(f"常駐模式：每 {args.interval} 秒檢查一次，Ctrl+C 結束")
    try:
        while True:
            once()
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
