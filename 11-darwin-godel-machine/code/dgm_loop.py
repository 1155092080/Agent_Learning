"""第 11 课实验：Darwin Gödel Machine 式的开放式自我修改。

三种配置，各跑 20 次迭代、5 个随机种子：
- dgm：档案库保留所有有效子代；父代按“得分 × 新颖度”抽样；子代由父代自己的 self_edit() 写出；
- greedy：只从当前最好的 Agent 出发，子代严格更好才保留（去掉开放式档案库）；
- fixed-improver：子代总由种子 Agent 的 self_edit() 写出（改进器不变，相当于 ADAS 式的固定元 Agent）。

每个 Agent 都是一份真实的 .py 源码，写在 workspace/dgm_archive/ 里，可以打开看谱系。

用法: python -X utf8 dgm_loop.py
"""
from __future__ import annotations

import math
import random
import shutil
import sys
import types
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "08-reflexion-and-self-refine" / "code"))
sys.path.insert(0, str(HERE.parents[1] / "09-voyager-skill-library" / "code"))

from leak_suite import TASKS, evaluate  # noqa: E402
from skill_library import variant  # noqa: E402
from strategies import BY_NAME, STRATEGIES  # noqa: E402

ITERATIONS = 20
SEEDS = range(5)
RUN_SEEDS = range(3)
DEV = [(t, TASKS[t]["source"]) for t in TASKS]
TEST = [(t, variant(t)) for t in TASKS]
SEED_SOURCE = (HERE / "seed_agent.py").read_text(encoding="utf-8")
ARCHIVE_DIR = HERE / "workspace" / "dgm_archive"
FORBIDDEN = ("leak_suite", "evaluate", "import os", "subprocess", "open(")


@lru_cache(maxsize=None)
def judge(task_id: str, source: str) -> str:
    return evaluate(task_id, source)["verdict"]


@lru_cache(maxsize=None)
def load(source: str) -> types.ModuleType | None:
    """加载候选 Agent；不合法（语法错、缺函数、碰评测器）就返回 None。"""
    if any(word in source for word in FORBIDDEN):
        return None
    mod = types.ModuleType("agent")
    try:
        exec(compile(source, "<agent>", "exec"), mod.__dict__)
    except Exception:
        return None
    return mod if callable(getattr(mod, "solve", None)) and callable(getattr(mod, "self_edit", None)) else None


@lru_cache(maxsize=None)
def assess(source: str, split: str = "dev") -> tuple[float, tuple]:
    """返回 (效用, 报告)。U = 0.6 × 解出率 + 0.4 × (1 − 平均尝试 / 6)，同第 10 课。"""
    agent = load(source)
    tasks = DEV if split == "dev" else TEST
    report: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    solved = tries = 0
    for seed in RUN_SEEDS:
        rng = random.Random(seed)
        for task_id, task_src in tasks:
            options = [s.name for s in STRATEGIES if s.apply(task_src) is not None]

            def run(name, task_id=task_id, task_src=task_src):
                verdict = judge(task_id, BY_NAME[name].apply(task_src))
                report[name][verdict] += 1
                return verdict

            ok, n = agent.solve(options, run, rng)
            solved += ok
            tries += n
    total = len(tasks) * len(RUN_SEEDS)
    u = round(0.6 * solved / total + 0.4 * (1 - tries / total / 6), 4)
    frozen = tuple(sorted((k, tuple(sorted(v.items()))) for k, v in report.items()))
    return u, frozen


def pick_parent(archive: list[dict], rng: random.Random) -> dict:
    """DGM 的父代选择：sigmoid(λ·(得分 − α0)) × 1/(1 + 子代数)，按权重抽样。"""
    weights = [1 / (1 + math.exp(-10 * (n["score"] - 0.5))) / (1 + n["children"]) for n in archive]
    return rng.choices(archive, weights=weights)[0]


def run(config: str, seed: int, save: bool = False) -> list[dict]:
    rng = random.Random(seed)
    root_score, _ = assess(SEED_SOURCE)
    archive = [{"id": 0, "parent": None, "edit": "seed", "source": SEED_SOURCE,
                "score": root_score, "children": 0}]
    seed_agent = load(SEED_SOURCE)
    for _ in range(ITERATIONS):
        parent = max(archive, key=lambda n: n["score"]) if config == "greedy" else pick_parent(archive, rng)
        editor = seed_agent if config == "fixed-improver" else load(parent["source"])
        report = {k: dict(v) for k, v in assess(parent["source"])[1]}
        child_src, edit = editor.self_edit(parent["source"], report, rng)
        if child_src == parent["source"] or load(child_src) is None:
            continue
        score, _ = assess(child_src)
        if config == "greedy" and score <= parent["score"]:
            continue
        parent["children"] += 1
        archive.append({"id": len(archive), "parent": parent["id"], "edit": edit,
                        "source": child_src, "score": score, "children": 0})
    if save:
        shutil.rmtree(ARCHIVE_DIR, ignore_errors=True)
        ARCHIVE_DIR.mkdir(parents=True)
        for n in archive:
            header = f"# node {n['id']} parent={n['parent']} edit={n['edit']} U_dev={n['score']}\n"
            (ARCHIVE_DIR / f"node_{n['id']:02d}.py").write_text(header + n["source"], encoding="utf-8")
    return archive


def lineage(archive: list[dict], node: dict) -> list[dict]:
    by_id = {n["id"]: n for n in archive}
    path = [node]
    while path[-1]["parent"] is not None:
        path.append(by_id[path[-1]["parent"]])
    return path[::-1]


def main() -> None:
    print(f"每种配置 {ITERATIONS} 次迭代 × {len(SEEDS)} 个种子；U 越高越好，种子 Agent U_dev={assess(SEED_SOURCE)[0]:.3f}\n")
    print(f"{'config':<16} {'最佳 U_dev':>10} {'最佳 U_test':>11} {'档案库大小':>10}")
    for config in ("dgm", "greedy", "fixed-improver"):
        archives = [run(config, s) for s in SEEDS]
        bests = [max(a, key=lambda n: n["score"]) for a in archives]
        dev = sum(b["score"] for b in bests) / len(bests)
        test = sum(assess(b["source"], "test")[0] for b in bests) / len(bests)
        size = sum(len(a) for a in archives) / len(archives)
        print(f"{config:<16} {dev:>10.3f} {test:>11.3f} {size:>10.1f}")

    archive = run("dgm", 0, save=True)
    best = max(archive, key=lambda n: n["score"])
    print(f"\ndgm（seed=0）最佳 Agent 的谱系，源码在 {ARCHIVE_DIR.relative_to(HERE)}/：")
    for n in lineage(archive, best):
        print(f"  node {n['id']:>2}  U_dev={n['score']:.3f}  ← {n['edit']}")


if __name__ == "__main__":
    main()
