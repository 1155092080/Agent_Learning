"""第 10 课实验：ADAS 式元 Agent 搜索，以及 STOP 式“改进器改进改进器”。

Agent 设计（design）是一份可执行配置，决定修题循环怎么跑：
    prefer  先试哪些修法        avoid   永远不试哪些修法
    reflect 失败后是否排除已试修法（第 08 课的 Reflexion）
    budget  每题最多试几次
真实的 ADAS 让元 Agent 直接写 Python 的 forward() 函数；这里把设计空间缩成配置，
好在几秒内离线跑完，结构是一样的：提议 → 在开发集评测 → 进档案库 → 再提议。

第二部分把“改进器”也写成配置（每轮提几个候选、用哪些变异算子、怎么选父代），
用元效用（meta-utility）评价改进器，再让改进器去改进改进器，这就是 STOP 的思路。

用法: python -X utf8 meta_agent_search.py
"""
from __future__ import annotations

import random
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "08-reflexion-and-self-refine" / "code"))
sys.path.insert(0, str(HERE.parents[1] / "09-voyager-skill-library" / "code"))

from leak_suite import TASKS, evaluate  # noqa: E402
from skill_library import variant  # noqa: E402
from strategies import STRATEGIES  # noqa: E402

NAMES = [s.name for s in STRATEGIES]
BY_NAME = {s.name: s for s in STRATEGIES}
MAX_BUDGET = 6
RUN_SEEDS = range(3)
DEV = [(t, TASKS[t]["source"]) for t in TASKS]
TEST = [(t, variant(t)) for t in TASKS]
SEED_DESIGN = (("prefer", ()), ("avoid", ()), ("reflect", False), ("budget", 2))


@lru_cache(maxsize=None)
def judge(task_id: str, source: str) -> str:
    return evaluate(task_id, source)["verdict"]


def solve(design: dict, task_id: str, source: str, rng: random.Random) -> tuple[bool, int]:
    options = [s for s in STRATEGIES if s.apply(source) is not None and s.name not in design["avoid"]]
    if not options:
        return False, 1
    queue = [BY_NAME[n] for n in design["prefer"] if BY_NAME[n] in options]
    tried: set[str] = set()
    for attempt in range(1, design["budget"] + 1):
        if queue:
            strat = queue.pop(0)
        else:
            pool = [s for s in options if s.name not in tried] if design["reflect"] else options
            strat = rng.choice(pool or options)
        tried.add(strat.name)
        if judge(task_id, strat.apply(source)) == "RESOLVED":
            return True, attempt
    return False, design["budget"]


@lru_cache(maxsize=None)
def utility(design_key: tuple, split: str = "dev") -> float:
    """U = 0.6 × 解出率 + 0.4 × (1 − 平均尝试 / MAX_BUDGET)，参考 SICA 的“得分 + 成本”加权。"""
    design = dict(design_key)
    tasks = DEV if split == "dev" else TEST
    solved = tries = 0
    for seed in RUN_SEEDS:
        rng = random.Random(seed)
        for task_id, source in tasks:
            ok, n = solve(design, task_id, source, rng)
            solved += ok
            tries += n
    total = len(tasks) * len(RUN_SEEDS)
    return round(0.6 * solved / total + 0.4 * (1 - tries / total / MAX_BUDGET), 4)


def key(design: dict) -> tuple:
    return tuple(sorted(design.items()))


# ---------- 变异算子：真实系统里由元 Agent（LLM）读档案库后写出新设计 ----------
def op_reflect(d, rng):
    return {**d, "reflect": not d["reflect"]}


def op_budget(d, rng):
    return {**d, "budget": max(1, min(MAX_BUDGET, d["budget"] + rng.choice((-1, 1))))}


def op_avoid(d, rng):
    n = rng.choice(NAMES)
    avoid = tuple(sorted(set(d["avoid"]) ^ {n}))
    return {**d, "avoid": avoid, "prefer": tuple(p for p in d["prefer"] if p not in avoid)}


def op_prefer(d, rng):
    n = rng.choice([x for x in NAMES if x not in d["avoid"]])
    return {**d, "prefer": (n,) + tuple(p for p in d["prefer"] if p != n)}


OPS = {"reflect": op_reflect, "budget": op_budget, "avoid": op_avoid, "prefer": op_prefer}


def search(improver: dict, seed: int, evals: int = 12, log: bool = False) -> tuple[float, dict]:
    """用给定改进器做元 Agent 搜索；返回开发集最好效用和对应设计。"""
    rng = random.Random(seed)
    archive = [(utility(SEED_DESIGN), dict(SEED_DESIGN))]
    ops = [OPS[o] for o in improver["ops"]]
    used = 0
    while used < evals:
        if improver["parent"] == "best":
            parent = max(archive, key=lambda x: x[0])[1]
        else:
            parent = rng.choice(sorted(archive, key=lambda x: -x[0])[:3])[1]
        for _ in range(min(improver["k"], evals - used)):
            child = parent
            for _ in range(improver["mutations"]):
                child = rng.choice(ops)(child, rng)
            u = utility(key(child))
            archive.append((u, child))
            used += 1
            if log:
                print(f"  #{used:<2} U_dev={u:.3f}  {describe(child)}")
    best = max(archive, key=lambda x: x[0])
    return best[0], best[1]


def describe(d: dict) -> str:
    return (f"reflect={'Y' if d['reflect'] else 'N'} budget={d['budget']} "
            f"prefer={list(d['prefer'])} avoid={list(d['avoid'])}")


def meta_utility(improver_key: tuple) -> float:
    improver = dict(improver_key)
    return round(sum(search(improver, s)[0] for s in range(8)) / 8, 4)


def improve_improver(imp: dict, rng: random.Random) -> list[dict]:
    """STOP：改进器的候选改动。真实 STOP 里是把改进器自己的源码交给它自己改。"""
    cands = [{**imp, "k": max(1, imp["k"] + rng.choice((-1, 1, 2)))},
             {**imp, "parent": "top3" if imp["parent"] == "best" else "best"},
             {**imp, "mutations": 1 if imp["mutations"] == 2 else 2}]
    for op in OPS:
        if op not in imp["ops"]:
            cands.append({**imp, "ops": tuple(sorted(imp["ops"] + (op,)))})
    return cands


def main() -> None:
    seed_improver = {"k": 4, "ops": ("budget",), "parent": "best", "mutations": 1}
    print("第一部分：ADAS 元 Agent 搜索（12 次提议，seed=0）")
    print(f"  #0  U_dev={utility(SEED_DESIGN):.3f}  {describe(dict(SEED_DESIGN))}   ← 种子设计")
    adas_improver = {"k": 3, "ops": tuple(OPS), "parent": "best", "mutations": 1}
    best_u, best = search(adas_improver, seed=0, log=True)
    print(f"  最佳设计：{describe(best)}")
    print(f"  开发集 U={best_u:.3f}  留出集 U={utility(key(best), 'test'):.3f}"
          f"  （种子设计留出集 U={utility(SEED_DESIGN, 'test'):.3f}）")

    print("\n第二部分：STOP，改进器改进改进器（元效用 = 8 次独立搜索的平均最佳 U_dev）")
    rng = random.Random(0)
    imp = seed_improver
    score = meta_utility(key(imp))
    print(f"  gen 0  meta-U={score:.3f}  {imp}")
    for gen in range(1, 6):
        best_cand, best_score = imp, score
        for cand in improve_improver(imp, rng):
            s = meta_utility(key(cand))
            if s > best_score:
                best_cand, best_score = cand, s
        if best_cand is imp:
            print(f"  gen {gen}  没有候选超过当前改进器，停止")
            break
        imp, score = best_cand, best_score
        print(f"  gen {gen}  meta-U={score:.3f}  {imp}")
    print("\n注意：每一代改进器都只在开发集上被评价；最终设计仍要用留出集确认。")


if __name__ == "__main__":
    main()
