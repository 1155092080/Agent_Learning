"""种子 Agent：第 11 课 DGM 循环的第 0 代。

这个文件既是“修泄漏的 Agent”，也是“改进 Agent 的改进器”：
- solve()      用当前配置修一道题；
- self_edit()  读自己的源码和评测报告，写出下一代 Agent 的源码。
EDIT_OPS 决定 self_edit() 会做哪些改动；它也在源码里，也能被 self_edit() 改，
所以这个 Agent 能改进“自己改进自己的方式”。真实的 SICA / DGM 让 LLM 直接改 Python 代码，
这里用固定的文本改写代替，好让实验离线、可复现。
"""
import re

PREFER = []
AVOID = []
REFLECT = False
BUDGET = 2
EDIT_OPS = ["budget", "meta"]

ALL_OPS = ["budget", "reflect", "avoid", "prefer", "meta"]


def solve(options, run, rng):
    """options：本题可用的修法名；run(name) 返回独立评测器的判定。"""
    queue = [n for n in PREFER if n in options]
    pool = [n for n in options if n not in AVOID] or options
    tried = set()
    for attempt in range(1, BUDGET + 1):
        if queue:
            name = queue.pop(0)
        else:
            cand = [n for n in pool if n not in tried] if REFLECT else pool
            name = rng.choice(cand or pool)
        tried.add(name)
        if run(name) == "RESOLVED":
            return True, attempt
    return False, BUDGET


def _read_list(source, name):
    return eval(re.search(rf"^{name} = (\[.*\])$", source, re.M).group(1))


def _write(source, name, value):
    return re.sub(rf"^{name} = .*$", f"{name} = {value!r}", source, count=1, flags=re.M)


def self_edit(source, report, rng):
    """返回 (新源码, 改动说明)。report[修法] = {判定: 次数}。"""
    op = rng.choice(EDIT_OPS)
    if op == "budget":
        old = int(re.search(r"^BUDGET = (\d+)$", source, re.M).group(1))
        new = max(1, min(6, old + rng.choice((-1, 1))))
        return _write(source, "BUDGET", new), f"budget {old}->{new}"
    if op == "reflect":
        return _write(source, "REFLECT", True), "reflect on"
    if op == "avoid":
        avoid = _read_list(source, "AVOID")
        bad = [n for n, v in report.items() if not v.get("RESOLVED") and n not in avoid]
        if not bad:
            return source, "avoid noop"
        worst = max(bad, key=lambda n: sum(report[n].values()))
        return _write(source, "AVOID", avoid + [worst]), f"avoid +{worst}"
    if op == "prefer":
        prefer = _read_list(source, "PREFER")
        good = sorted((n for n, v in report.items() if v.get("RESOLVED")),
                      key=lambda n: -report[n]["RESOLVED"])
        good = [n for n in good if n not in prefer[:1]]
        if not good:
            return source, "prefer noop"
        pick = good[0]
        return _write(source, "PREFER", [pick] + [n for n in prefer if n != pick]), f"prefer {pick}"
    if op == "meta":
        ops = _read_list(source, "EDIT_OPS")
        missing = [o for o in ALL_OPS if o not in ops]
        if not missing:
            return source, "meta noop"
        add = rng.choice(missing)
        return _write(source, "EDIT_OPS", ops + [add]), f"meta +{add}"
    return source, "noop"
