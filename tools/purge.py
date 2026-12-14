"""真正删除隔离区与过期任务（由外部进程执行，权限完整）

用法：
    python tools/purge.py                # 扫 work 下 _trash_* 与超期任务
    python tools/purge.py --days 7 --max 20
"""
import argparse
import json
import os
import shutil
import time

WORK = os.environ.get("PIPE_WORK", r"D:\pipeline\work")


def size_of(p):
    total = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--keep-newest", type=int, default=5)
    a = ap.parse_args()

    if not os.path.isdir(WORK):
        print(f"work 目录不存在：{WORK}")
        return

    removed = 0
    freed = 0

    # 1) 隔离区：直接删
    for name in os.listdir(WORK):
        p = os.path.join(WORK, name)
        if not os.path.isdir(p) or not name.startswith("_trash_"):
            continue
        sz = size_of(p)
        shutil.rmtree(p, ignore_errors=True)
        if not os.path.exists(p):
            removed += 1
            freed += sz
            print(f"purge trash {name}  {sz/1048576:.1f} MB")

    # 2) 超期 / 超量的任务目录
    items = []
    for name in os.listdir(WORK):
        p = os.path.join(WORK, name)
        rj = os.path.join(p, "run.json")
        if not os.path.isdir(p) or not os.path.isfile(rj):
            continue
        try:
            items.append((os.path.getmtime(rj), name, p))
        except OSError:
            continue
    items.sort(reverse=True)
    now = time.time()
    for idx, (mt, name, p) in enumerate(items):
        if idx < a.keep_newest:
            continue
        age = (now - mt) / 86400
        if age <= a.days and idx < a.max:
            continue
        sz = size_of(p)
        shutil.rmtree(p, ignore_errors=True)
        if not os.path.exists(p):
            removed += 1
            freed += sz
            print(f"purge old   {name}  {sz/1048576:.1f} MB  ({age:.1f} 天前)")

    print(f"\n共清理 {removed} 个目录，释放 {freed/1048576:.1f} MB")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"purge 失败：{e!r}")
