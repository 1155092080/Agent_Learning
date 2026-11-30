"""第 09 课实验：把验收通过的修法存成持久技能，让下一题从积累出发。

对比三种配置，在 6 道训练题上依次学习，再在 6 道改了变量名的留出题（held-out）上测试：
- no-library：第 08 课的 Reflexion，每题从零开始；
- library+gate：只有独立评测器判 RESOLVED 的修法才能入库（Voyager 的自我验证）；
- library-leak-only：入库只看“内存不涨了”，不看功能回归，演示记忆被污染。

技能库写到 workspace/skills_<配置>.json，可以打开看每条技能的触发特征和证据。

用法: python -X utf8 skill_library.py
"""
from __future__ import annotations

import json
import random
import re
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "08-reflexion-and-self-refine" / "code"))

from leak_suite import TASKS, evaluate  # noqa: E402
from strategies import BY_NAME, STRATEGIES  # noqa: E402

BUDGET = 4
SEEDS = range(5)
WORKSPACE = HERE / "workspace"

# 留出题：同一类 bug，换了内部变量名并加了文档字符串，检验技能能否迁移而不是背答案。
RENAMES = {
    "unbounded-cache": {"_cache": "_rendered", "key": "cache_key", "page": "html"},
    "event-listener": {"_listeners": "_handlers", "buf": "scratch", "on_event": "on_tick"},
    "request-history": {"_history": "_access_log", "data": "payload"},
    "session-store": {"_sessions": "_active", "sid": "token"},
    "mutable-default": {"bucket": "acc", "item": "item"},
    "callback-registry": {"_pending": "_todo", "blob": "frame", "cb": "job"},
}


def variant(task_id: str) -> str:
    src = TASKS[task_id]["source"]
    for old, new in RENAMES[task_id].items():
        src = re.sub(rf"\b{re.escape(old)}\b", new, src)
    return f'"""{task_id} 的线上变体。"""\n' + src


def features(src: str) -> frozenset[str]:
    """代码的“症状特征”。真实系统里由 LLM 总结 bug 模式再做向量检索。"""
    checks = {
        "module_dict": r"^_\w+ = \{\}$",
        "module_list": r"^_\w+ = \[\]$",
        "dict_store": r"^[ \t]+_\w+\[[^\]]+\] = ",
        "list_append": r"^[ \t]+_\w+\.append\(",
        "cache_lookup": r"if \w+ in _\w+:",
        "pubsub": r"^def (un)?subscribe\(",
        "noop_release": r"^def (logout|close|release|end_session)\(\w+\):\n\s+pass$",
        "mutable_default": r"=\[\]\):",
        "callback_loop": r"for (\w+) in _\w+:\n\s+\1\(\)",
        "closure": r"lambda|^[ \t]+def \w+\(",
    }
    return frozenset(k for k, pat in checks.items() if re.search(pat, src, flags=re.M))


def jaccard(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


@lru_cache(maxsize=None)
def judge(task_id: str, source: str) -> str:
    return evaluate(task_id, source)["verdict"]


class SkillLibrary:
    def __init__(self, gate: str):
        self.gate = gate  # "independent" | "leak-only"
        self.skills: list[dict] = []

    def retrieve(self, feats: frozenset, source: str, k: int = 2) -> list[dict]:
        usable = [s for s in self.skills if BY_NAME[s["strategy"]].apply(source) is not None]
        usable.sort(key=lambda s: (jaccard(feats, frozenset(s["trigger"])), s["successes"]), reverse=True)
        return usable[:k]

    def admit(self, strategy: str, feats: frozenset, task_id: str) -> None:
        for s in self.skills:
            if s["strategy"] == strategy and frozenset(s["trigger"]) == feats:
                s["successes"] += 1
                s["evidence"].append(task_id)
                return
        self.skills.append({"name": f"skill-{len(self.skills) + 1}", "strategy": strategy,
                            "idea": BY_NAME[strategy].idea, "trigger": sorted(feats),
                            "successes": 1, "evidence": [task_id]})


def accepted(verdict: str, gate: str) -> bool:
    if gate == "leak-only":
        return verdict in ("RESOLVED", "REGRESSION")  # 只看内存曲线
    return verdict == "RESOLVED"


def solve(task_id: str, source: str, lib: SkillLibrary | None, rng: random.Random,
          learn: bool) -> tuple[bool, int]:
    """返回 (独立评测是否真的解出, 尝试次数)。"""
    feats = features(source)
    gate = lib.gate if lib else "independent"
    plan = [BY_NAME[s["strategy"]] for s in lib.retrieve(feats, source)] if lib else []
    options = [s for s in STRATEGIES if s.apply(source) is not None]
    tried: set[str] = set()
    for attempt in range(1, BUDGET + 1):
        if plan:
            strat = plan.pop(0)
        else:
            strat = rng.choice([s for s in options if s.name not in tried] or options)
        tried.add(strat.name)
        verdict = judge(task_id, strat.apply(source))
        if accepted(verdict, gate):
            if lib and learn:
                lib.admit(strat.name, feats, task_id)
            return verdict == "RESOLVED", attempt
    return False, BUDGET


def run(config: str, seed: int) -> dict:
    rng = random.Random(seed)
    lib = None if config == "no-library" else SkillLibrary(
        "independent" if config == "library+gate" else "leak-only")
    train = [solve(t, TASKS[t]["source"], lib, rng, learn=True) for t in TASKS]
    test = [solve(t, variant(t), lib, rng, learn=False) for t in TASKS]
    return {"lib": lib, "train": train, "test": test}


def main() -> None:
    WORKSPACE.mkdir(exist_ok=True)
    print(f"6 道训练题 → 6 道留出题，{len(SEEDS)} 个随机种子取平均，每题最多 {BUDGET} 次尝试\n")
    print(f"{'config':<18} {'训练尝试/题':>10} {'留出尝试/题':>10} {'留出真实解出率':>12} {'技能数':>6}")
    for config in ("no-library", "library+gate", "library-leak-only"):
        runs = [run(config, s) for s in SEEDS]
        n = len(TASKS) * len(SEEDS)
        train_tries = sum(t for r in runs for _, t in r["train"]) / n
        test_tries = sum(t for r in runs for _, t in r["test"]) / n
        test_ok = sum(ok for r in runs for ok, _ in r["test"]) / n
        lib = runs[0]["lib"]
        size = len(lib.skills) if lib else 0
        print(f"{config:<18} {train_tries:>10.2f} {test_tries:>10.2f} {test_ok:>12.0%} {size:>6}")
        if lib:
            path = WORKSPACE / f"skills_{config}.json"
            path.write_text(json.dumps(lib.skills, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n技能库（seed=0）已写入 {WORKSPACE.name}/ 目录。")
    lib = run("library-leak-only", 0)["lib"]
    bad = [s for s in lib.skills if s["strategy"] == "drop_storage"]
    covered = sorted({t for s in bad for t in s["evidence"]})
    print(f"library-leak-only 的 {len(lib.skills)} 条技能里有 {len(bad)} 条是“删存储”，"
          f"来自：{', '.join(covered)}")


if __name__ == "__main__":
    main()
