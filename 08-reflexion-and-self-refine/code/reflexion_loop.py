"""第 08 课实验：Self-Refine、无记忆重试、Reflexion 三种“单题内自我改进”的对比。

- self-refine：模型自己批改自己（这里只检查补丁能否编译），没有外部评测；
- retry：每次失败后重新随机挑一种修法，不记得之前试过什么；
- reflexion：每次失败后把评测器的反馈写成一句“反思”，下一次尝试先读反思。

三种方法的记忆都只活在一道题里：换下一题时清空。这正是第 09 课要解决的问题。

用法: python -X utf8 reflexion_loop.py [--show session-store]
"""
from __future__ import annotations

import argparse
import random
from functools import lru_cache

from leak_suite import TASKS, evaluate
from strategies import STRATEGIES, Strategy

BUDGET = 4
SEEDS = range(5)


@lru_cache(maxsize=None)
def judge(task_id: str, source: str) -> tuple:
    r = evaluate(task_id, source)
    return r["verdict"], r["growth"], r.get("top_line_text"), r.get("detail")


def applicable(source: str) -> list[Strategy]:
    return [s for s in STRATEGIES if s.apply(source) is not None]


def reflect(strat: Strategy, verdict: str, top_line: str | None, detail: str | None) -> str:
    """把评测器的结构化反馈翻译成一句可复用的经验（真实系统里由 LLM 写）。"""
    if verdict == "STILL_LEAKING":
        return f"{strat.name} 无效：内存仍在 `{top_line}` 处增长，说明引用没被切断，别再用它。"
    if verdict == "REGRESSION":
        return f"{strat.name} 消掉了增长但破坏功能（{detail}），修法必须保留原有语义。"
    return f"{strat.name} 让补丁崩溃（{detail}），换一种修法。"


def solve(task_id: str, mode: str, seed: int, show: bool = False) -> tuple[bool, int]:
    """返回 (是否真的解出, 用掉的尝试次数)。"""
    rng = random.Random(seed)
    source = TASKS[task_id]["source"]
    options = applicable(source)
    reflections: list[str] = []
    banned: set[str] = set()
    for attempt in range(1, BUDGET + 1):
        pool = [s for s in options if s.name not in banned] or options
        strat = rng.choice(pool)
        patch = strat.apply(source)
        if mode == "self-refine":
            compile(patch, "<patch>", "exec")  # 自我批改：语法没问题就“通过”
            verdict = judge(task_id, patch)[0]
            if show:
                print(f"  #{attempt} {strat.name:<20} 自评通过 → 独立评测: {verdict}")
            return verdict == "RESOLVED", attempt
        verdict, growth, top_line, detail = judge(task_id, patch)
        if show:
            g = "-" if growth is None else f"{growth / 1024:.0f} KiB"
            print(f"  #{attempt} {strat.name:<20} {verdict:<14} 增长 {g}")
        if verdict == "RESOLVED":
            return True, attempt
        if mode == "reflexion":
            reflections.append(reflect(strat, verdict, top_line, detail))
            banned.add(strat.name)
            if show:
                print(f"     反思：{reflections[-1]}")
    return False, BUDGET


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", default="event-listener", help="打印这道题每次尝试的细节")
    parser.add_argument("--seed", type=int, default=2)
    args = parser.parse_args()

    for mode in ("self-refine", "retry", "reflexion"):
        print(f"\n[{mode}] 题目 {args.show}，seed={args.seed}")
        solve(args.show, mode, seed=args.seed, show=True)

    print(f"\n汇总：6 道题 × {len(SEEDS)} 个随机种子，每题最多 {BUDGET} 次尝试")
    print(f"{'mode':<12} {'解出率':>6} {'平均尝试':>8}  每题平均尝试（按题目顺序）")
    for mode in ("self-refine", "retry", "reflexion"):
        solved, tries, per_task = 0, 0, []
        for task_id in TASKS:
            results = [solve(task_id, mode, s) for s in SEEDS]
            solved += sum(ok for ok, _ in results)
            tries += sum(n for _, n in results)
            per_task.append(sum(n for _, n in results) / len(SEEDS))
        total = len(TASKS) * len(SEEDS)
        cells = " ".join(f"{x:.1f}" for x in per_task)
        print(f"{mode:<12} {solved / total:>6.0%} {tries / total:>8.2f}  {cells}")
    print("\nself-refine 每题只试 1 次就自认为修好了；reflexion 每题的尝试次数只取决于这道题")
    print("有几种候选修法，和前面做过几道题无关：反思只在单题内有效，换题就清空。")


if __name__ == "__main__":
    main()
