"""脚本化的“修法提议器”：用固定的文本改写代替 LLM 的补丁输出。

真实系统里，这一步由模型读源码和症状后写补丁。这里把常见的几种修法
写成可复现的改写规则，好让第 8 到 13 课的实验不需要 API Key，每次结果都一样。
其中有两种是错误修法：gc_collect（不切断引用，泄漏照旧）和 drop_storage（删掉存储，
内存平了但功能坏了），用来演示评测器为什么要同时看泄漏和功能。

每条规则的 apply(source) 返回改写后的源码；模式不匹配时返回 None。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

LIMIT = 64


@dataclass(frozen=True)
class Strategy:
    name: str
    idea: str
    fn: Callable[[str], str | None]

    def apply(self, source: str) -> str | None:
        patched = self.fn(source)
        return None if patched is None or patched == source else patched


def _gc_collect(src: str) -> str | None:
    if "return " not in src:
        return None
    body = re.sub(r"^(\s+)return ", r"\1gc.collect()\n\1return ", src, flags=re.M)
    return "import gc\n" + body


def _drop_storage(src: str) -> str | None:
    out = re.sub(r"^(\s+)(_\w+)\[[^\]]+\] = .+$", r"\1pass", src, flags=re.M)
    out = re.sub(r"^(\s+)(_\w+)\.append\(.+\)$", r"\1pass", out, flags=re.M)
    out = re.sub(r"^(\s+)(\w+)\.append\(item\)$", r"\1pass", out, flags=re.M)
    return out


def _bound_list_deque(src: str) -> str | None:
    m = re.search(r"^(_\w+) = \[\]$", src, flags=re.M)
    if not m or f"{m.group(1)}.append(" not in src:
        return None
    name = m.group(1)
    return "from collections import deque\n" + src.replace(
        m.group(0), f"{name} = deque(maxlen={LIMIT})", 1)


def _bound_dict_lru(src: str) -> str | None:
    m = re.search(r"^(_\w+) = \{\}$", src, flags=re.M)
    if not m:
        return None
    name = m.group(1)
    store = re.search(rf"^(\s+){name}\[[^\]]+\] = .+$", src, flags=re.M)
    if not store:
        return None
    indent = store.group(1)
    evict = f"{indent}while len({name}) > {LIMIT}:\n{indent}    {name}.popitem(last=False)"
    out = src.replace(m.group(0), f"{name} = OrderedDict()", 1)
    out = out.replace(store.group(0), store.group(0) + "\n" + evict, 1)
    out = re.sub(rf"^(\s+)return {name}\[(\w+)\]$",
                 rf"\1{name}.move_to_end(\2)\n\1return {name}[\2]", out, flags=re.M)
    return "from collections import OrderedDict\n" + out


def _pop_on_release(src: str) -> str | None:
    store = re.search(r"^(_\w+) = \{\}$", src, flags=re.M)
    m = re.search(r"^def (logout|close|release|end_session)\((\w+)\):\n(\s+)pass$", src, flags=re.M)
    if not (store and m):
        return None
    fixed = f"def {m.group(1)}({m.group(2)}):\n{m.group(3)}{store.group(1)}.pop({m.group(2)}, None)"
    return src.replace(m.group(0), fixed, 1)


def _unsubscribe_finally(src: str) -> str | None:
    if "def unsubscribe(" not in src:
        return None
    m = re.search(r"^(\s+)subscribe\((\w+)\)\n(\s+)publish\((.+)\)$", src, flags=re.M)
    if not m:
        return None
    ind, fn, arg = m.group(1), m.group(2), m.group(4)
    fixed = (f"{ind}subscribe({fn})\n{ind}try:\n{ind}    publish({arg})\n"
             f"{ind}finally:\n{ind}    unsubscribe({fn})")
    return src.replace(m.group(0), fixed, 1)


def _none_default(src: str) -> str | None:
    m = re.search(r"^def (\w+)\((.*?)(\w+)=\[\]\):\n(\s+)", src, flags=re.M)
    if not m:
        return None
    name, before, arg, ind = m.groups()
    fixed = f"def {name}({before}{arg}=None):\n{ind}if {arg} is None:\n{ind}    {arg} = []\n{ind}"
    return src.replace(m.group(0), fixed, 1)


def _clear_after_run(src: str) -> str | None:
    m = re.search(r"^(\s+)for (\w+) in (_\w+):\n(\s+)\2\(\)$", src, flags=re.M)
    if not m:
        return None
    ind, _, queue, inner = m.groups()
    fixed = f"{ind}while {queue}:\n{inner}{queue}.pop(0)()"
    return src.replace(m.group(0), fixed, 1)


STRATEGIES: list[Strategy] = [
    Strategy("gc_collect", "返回前手动 gc.collect()", _gc_collect),
    Strategy("drop_storage", "删掉往全局容器写入的语句", _drop_storage),
    Strategy("bound_list_deque", f"把全局列表换成 deque(maxlen={LIMIT})", _bound_list_deque),
    Strategy("bound_dict_lru", f"把全局字典换成最多 {LIMIT} 项的 LRU", _bound_dict_lru),
    Strategy("pop_on_release", "在 logout/close 里把条目 pop 掉", _pop_on_release),
    Strategy("unsubscribe_finally", "处理完用 try/finally 解除订阅", _unsubscribe_finally),
    Strategy("none_default", "可变默认参数改成 None 再新建", _none_default),
    Strategy("clear_after_run", "回调执行后出队", _clear_after_run),
]

BY_NAME = {s.name: s for s in STRATEGIES}
