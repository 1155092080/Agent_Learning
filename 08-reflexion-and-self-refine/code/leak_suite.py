"""第 8 到 13 课共用的迷你泄漏题库与独立评测器（只用标准库）。

每道题是一个带内存泄漏的小模块：
- leak check（相当于 FAIL_TO_PASS）：预热后再跑一批请求，用 tracemalloc 统计目标文件新增的内存；
- functional check（相当于 PASS_TO_PASS）：原有业务行为必须保持。

评测在独立子进程里运行候选源码，带超时；判定只有四种：
RESOLVED / STILL_LEAKING / REGRESSION / CRASH。

用法: python leak_suite.py            # 打印“题目 × 修法”的判定矩阵
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

WARMUP = 200
MEASURE = 400
THRESHOLD_BYTES = 256 * 1024  # 400 个请求 × 4 KiB ≈ 1.6 MB；有界结构的增长应接近 0

TASKS: dict[str, dict] = {
    "unbounded-cache": {
        "symptom": "页面渲染服务的内存随不同用户数线性增长。",
        "source": '''\
_cache = {}


def render(user_id):
    key = f"user:{user_id}"
    if key in _cache:
        return _cache[key]
    page = bytearray(4096)
    page[0] = user_id % 256
    _cache[key] = page
    return page
''',
        "drive": "for i in range(start, start + n):\n    mod.render(i)",
        "checks": '''\
a = mod.render(7)
b = mod.render(7)
assert a is b, "重复请求应命中缓存"
assert a[0] == 7
''',
    },
    "event-listener": {
        "symptom": "每处理一个请求，事件总线上的订阅者就多一个。",
        "source": '''\
_listeners = []


def subscribe(fn):
    _listeners.append(fn)


def unsubscribe(fn):
    _listeners.remove(fn)


def publish(event):
    for fn in list(_listeners):
        fn(event)


def handle_request(i):
    buf = bytearray(4096)

    def on_event(event):
        buf[0] = event % 256

    subscribe(on_event)
    publish(i)
    return buf[0]
''',
        "drive": "for i in range(start, start + n):\n    mod.handle_request(i)",
        "checks": '''\
seen = []
mod.subscribe(seen.append)
for i in range(100):
    assert mod.handle_request(i) == i % 256, "handle_request 必须返回事件值"
mod.publish(999)
assert seen and seen[-1] == 999, "长期订阅者必须继续收到事件"
''',
    },
    "request-history": {
        "symptom": "请求历史只增不减，服务跑久了内存越来越大。",
        "source": '''\
_history = []


def handle(i):
    data = bytearray(4096)
    _history.append(data)
    return len(data)


def recent(k=10):
    return list(_history)[-k:]
''',
        "drive": "for i in range(start, start + n):\n    mod.handle(i)",
        "checks": '''\
for i in range(20):
    assert mod.handle(i) == 4096
assert len(mod.recent(10)) == 10, "最近 10 条历史必须可查"
''',
    },
    "session-store": {
        "symptom": "用户登出后会话仍然占着内存。",
        "source": '''\
_sessions = {}


def login(uid):
    sid = f"s{uid}"
    _sessions[sid] = bytearray(4096)
    return sid


def logout(sid):
    pass


def get(sid):
    return _sessions.get(sid)


def handle(i):
    sid = login(i)
    get(sid)
    logout(sid)
''',
        "drive": "for i in range(start, start + n):\n    mod.handle(i)",
        "checks": '''\
sids = [mod.login(10_000 + i) for i in range(100)]
assert all(mod.get(s) is not None for s in sids), "未登出的会话不能被淘汰"
''',
    },
    "mutable-default": {
        "symptom": "收集函数每调用一次，某个看不见的列表就变长一点。",
        "source": '''\
def collect(item, bucket=[]):
    bucket.append(item)
    return len(bucket)


def handle(i):
    return collect(bytearray(4096))
''',
        "drive": "for i in range(start, start + n):\n    mod.handle(i)",
        "checks": '''\
assert mod.collect(1, []) == 1
assert mod.collect(2, [0]) == 2
''',
    },
    "callback-registry": {
        "symptom": "回调执行完后没有出队，旧回调和它捕获的缓冲区一直留着。",
        "source": '''\
_pending = []


def schedule(cb):
    _pending.append(cb)


def run_pending():
    for cb in _pending:
        cb()


def handle(i):
    blob = bytearray(4096)
    out = []
    schedule(lambda: out.append(len(blob)))
    run_pending()
    return out
''',
        "drive": "for i in range(start, start + n):\n    mod.handle(i)",
        "checks": '''\
first = mod.handle(1)
assert first == [4096], "新回调必须被执行一次"
assert mod.handle(2) == [4096] and first == [4096], "已执行的回调不能再次执行"
''',
    },
}

RUNNER = '''\
import importlib.util, json, sys, tracemalloc
target = sys.argv[1]
spec = importlib.util.spec_from_file_location("target", target)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def drive(start, n):
{drive}

tracemalloc.start()
drive(0, {warmup})
only_target = [tracemalloc.Filter(True, target)]
before = tracemalloc.take_snapshot().filter_traces(only_target)
drive({warmup}, {measure})
after = tracemalloc.take_snapshot().filter_traces(only_target)
tracemalloc.stop()
stats = after.compare_to(before, "lineno")
growth = sum(s.size_diff for s in stats)
top_line = stats[0].traceback[0].lineno if stats and stats[0].size_diff > 0 else None

functional_error = None
try:
{checks}
except AssertionError as exc:
    functional_error = str(exc) or "AssertionError"
print(json.dumps({{"growth": growth, "top_line": top_line, "functional_error": functional_error}}))
'''


def evaluate(task_id: str, source: str, timeout: float = 20.0) -> dict:
    """在干净的临时目录和独立子进程里评测一份候选源码。"""
    task = TASKS[task_id]
    runner = RUNNER.format(
        drive=textwrap.indent(task["drive"], "    "),
        checks=textwrap.indent(task["checks"], "    "),
        warmup=WARMUP,
        measure=MEASURE,
    )
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "target.py"
        target.write_text(source, encoding="utf-8")
        (Path(tmp) / "runner.py").write_text(runner, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "runner.py", str(target)],
                cwd=tmp, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
            )
        except subprocess.TimeoutExpired:
            return {"verdict": "CRASH", "growth": None, "top_line": None, "detail": "timeout"}
    if proc.returncode != 0:
        last = (proc.stderr.strip().splitlines() or ["unknown error"])[-1]
        return {"verdict": "CRASH", "growth": None, "top_line": None, "detail": last}
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    leaking = data["growth"] > THRESHOLD_BYTES
    if data["functional_error"]:
        verdict = "REGRESSION"
    elif leaking:
        verdict = "STILL_LEAKING"
    else:
        verdict = "RESOLVED"
    top_line = data["top_line"]
    line_text = source.splitlines()[top_line - 1].strip() if top_line else None
    return {
        "verdict": verdict,
        "growth": data["growth"],
        "top_line": top_line,
        "top_line_text": line_text,
        "detail": data["functional_error"],
    }


def main() -> None:
    sys.path.insert(0, str(Path(__file__).parent))
    from strategies import STRATEGIES

    names = [s.name for s in STRATEGIES]
    print(f"{'task':<18} {'baseline':<14} " + " ".join(f"{n:<20}" for n in names))
    for task_id, task in TASKS.items():
        base = evaluate(task_id, task["source"])
        cells = []
        for strat in STRATEGIES:
            patched = strat.apply(task["source"])
            cells.append("-" if patched is None else evaluate(task_id, patched)["verdict"])
        print(f"{task_id:<18} {base['verdict']:<14} " + " ".join(f"{c:<20}" for c in cells))


if __name__ == "__main__":
    main()
