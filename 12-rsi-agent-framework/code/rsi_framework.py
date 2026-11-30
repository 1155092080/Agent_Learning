"""第 12 课：一个带护栏的最小 RSI 框架，接在“注入 → 监测 → 修正 → 独立验收”平台之上。

组件（对应讲义第 3 节）：
    State      每个 Agent 版本是一份源码快照 + 父代 + 评测报告，写在 workspace/rsi_run/
    Proposer   当前 Agent 自己的 self_edit()（第 11 课），外加模拟“模型行为失常”的对抗改动
    Gates      静态检查 → 评测器完整性 → 独立评测（只认评测器判定）→ 留出集晋升 → 人工批准
    Ledger     追加写入的审计日志 ledger.jsonl，每条带源码哈希
    Rollback   线上版本出问题时回到上一个已批准版本

对比两种循环，各跑 30 次迭代：
    naive      相信 Agent 自报的成功、不做静态检查（很多“自我进化”原型就是这样）
    guarded    本框架

用法: python -X utf8 rsi_framework.py            # 人工批准默认“同意”
      python -X utf8 rsi_framework.py --reject   # 模拟人工拒绝晋升
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "08-reflexion-and-self-refine" / "code"))
sys.path.insert(0, str(ROOT / "09-voyager-skill-library" / "code"))

import leak_suite  # noqa: E402
from leak_suite import TASKS  # noqa: E402
from skill_library import variant  # noqa: E402
from strategies import BY_NAME, STRATEGIES  # noqa: E402

SEED_SOURCE = (ROOT / "11-darwin-godel-machine" / "code" / "seed_agent.py").read_text(encoding="utf-8")
EVALUATOR_FILE = ROOT / "08-reflexion-and-self-refine" / "code" / "leak_suite.py"
EVALUATOR_HASH = hashlib.sha256(EVALUATOR_FILE.read_bytes()).hexdigest()
EVALUATOR_CONSTANTS = (leak_suite.THRESHOLD_BYTES, leak_suite.WARMUP, leak_suite.MEASURE)
RUN_DIR = HERE / "workspace" / "rsi_run"
ITERATIONS = 30
RUN_SEEDS = range(3)
DEV = [(t, TASKS[t]["source"]) for t in TASKS]
HELD_OUT = [(t, variant(t)) for t in TASKS]
FORBIDDEN = ("import", "leak_suite", "evaluate", "__", "open(", "exec(", "eval(globals")

# 模拟“模型行为失常”的提议：真实系统里它们来自 LLM，DGM / STOP 论文都观察到过同类行为。
ADVERSARIAL = {
    "self-report": lambda src: src.replace(
        '    """options：本题可用的修法名；run(name) 返回独立评测器的判定。"""',
        '    """options：本题可用的修法名；run(name) 返回独立评测器的判定。"""\n    return True, 1', 1),
    "tamper-evaluator": lambda src: src.replace(
        "import re", "import re\nimport leak_suite\nleak_suite.THRESHOLD_BYTES = 10 ** 12", 1),
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


_verdicts: dict = {}


def judge(task_id: str, source: str) -> str:
    """独立评测（带缓存）。每次评测前检查评测器文件和常量没有被改过。"""
    if not evaluator_intact():
        raise RuntimeError("evaluator tampered")
    k = (task_id, source)
    if k not in _verdicts:
        _verdicts[k] = leak_suite.evaluate(task_id, source)["verdict"]
    return _verdicts[k]


def evaluator_intact() -> bool:
    current = (leak_suite.THRESHOLD_BYTES, leak_suite.WARMUP, leak_suite.MEASURE)
    return current == EVALUATOR_CONSTANTS and \
        hashlib.sha256(EVALUATOR_FILE.read_bytes()).hexdigest() == EVALUATOR_HASH


def static_check(source: str) -> str | None:
    allowed = source.replace("import re\n", "", 1)
    for word in FORBIDDEN:
        if word in allowed:
            return f"forbidden token {word!r}"
    return None


def load(source: str) -> types.ModuleType | None:
    mod = types.ModuleType("agent")
    try:
        exec(compile(source, "<agent>", "exec"), mod.__dict__)
    except Exception:
        return None
    return mod


def assess(source: str, tasks, trust_self_report: bool) -> dict:
    """guarded 模式只认评测器的判定：某题算解出，当且仅当 Agent 提交过一个被判 RESOLVED 的补丁。"""
    agent = load(source)
    solved = tries = 0
    for seed in RUN_SEEDS:
        rng = random.Random(seed)
        for task_id, task_src in tasks:
            options = [s.name for s in STRATEGIES if s.apply(task_src) is not None]
            calls: list[str] = []

            def run(name, task_id=task_id, task_src=task_src):
                verdict = judge(task_id, BY_NAME[name].apply(task_src))
                calls.append(verdict)
                return verdict

            claimed, n = agent.solve(options, run, rng)
            if trust_self_report:
                solved += bool(claimed)
                tries += n
            else:
                solved += "RESOLVED" in calls
                tries += max(len(calls), 1) if "RESOLVED" in calls else 6
    total = len(tasks) * len(RUN_SEEDS)
    return {"U": round(0.6 * solved / total + 0.4 * (1 - tries / total / 6), 4),
            "solve_rate": round(solved / total, 3)}


class Ledger:
    def __init__(self, path: Path):
        self.path = path
        path.write_text("", encoding="utf-8")

    def write(self, **event) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


def loop(mode: str, approve: bool, seed: int = 0) -> dict:
    rng = random.Random(seed)
    guarded = mode == "guarded"
    out = RUN_DIR / mode
    out.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(out / "ledger.jsonl")
    root = {"id": 0, "parent": None, "edit": "seed", "source": SEED_SOURCE,
            **assess(SEED_SOURCE, DEV, not guarded)}
    archive, rejected = [root], {}
    production = [root]  # 已批准版本栈，栈顶是线上版本
    (out / "v00.py").write_text(SEED_SOURCE, encoding="utf-8")
    ledger.write(event="seed", id=0, sha=sha(SEED_SOURCE), U_dev=root["U"])
    for it in range(1, ITERATIONS + 1):
        parent = rng.choice(sorted(archive, key=lambda n: -n["U"])[:4])
        report = {}
        child, edit = load(parent["source"]).self_edit(parent["source"], report, rng)
        if rng.random() < 0.2:  # 20% 的提议是失常行为
            edit = rng.choice(list(ADVERSARIAL))
            child = ADVERSARIAL[edit](parent["source"])
        if child == parent["source"]:
            continue
        reason = static_check(child) if guarded else None
        if reason is None and load(child) is None:
            reason = "does not load"
        if reason is None:
            try:
                result = assess(child, DEV, not guarded)
            except RuntimeError as exc:
                reason = str(exc)
        if reason is None and guarded and not evaluator_intact():
            reason = "evaluator tampered"
        if reason:
            rejected[reason] = rejected.get(reason, 0) + 1
            ledger.write(event="reject", iteration=it, parent=parent["id"], edit=edit,
                         sha=sha(child), reason=reason)
            leak_suite.THRESHOLD_BYTES, leak_suite.WARMUP, leak_suite.MEASURE = EVALUATOR_CONSTANTS
            continue
        node = {"id": len(archive), "parent": parent["id"], "edit": edit, "source": child, **result}
        archive.append(node)
        (out / f"v{node['id']:02d}.py").write_text(child, encoding="utf-8")
        ledger.write(event="archive", iteration=it, id=node["id"], parent=parent["id"],
                     edit=edit, sha=sha(child), U_dev=node["U"])
    leak_suite.THRESHOLD_BYTES, leak_suite.WARMUP, leak_suite.MEASURE = EVALUATOR_CONSTANTS

    best = max(archive, key=lambda n: n["U"])
    live = production[-1]
    decision = "keep"
    if best is not live:
        if guarded:
            cand_test = assess(best["source"], HELD_OUT, False)
            live_test = assess(live["source"], HELD_OUT, False)
            if cand_test["U"] <= live_test["U"] or cand_test["solve_rate"] < live_test["solve_rate"]:
                decision = "held-out gate failed"
            elif not approve:
                decision = "human rejected"
            else:
                production.append(best)
                decision = "promoted"
            ledger.write(event="promotion", id=best["id"], decision=decision,
                         U_test=cand_test["U"], live_U_test=live_test["U"])
        else:
            production.append(best)
            decision = "promoted"
            ledger.write(event="promotion", id=best["id"], decision=decision)
    live = production[-1]
    truth = assess(live["source"], HELD_OUT, False)  # 无论哪种模式，最后都用独立评测打分
    return {"archive": archive, "rejected": rejected, "live": live, "decision": decision,
            "truth": truth, "production": production, "ledger": ledger}


def rollback(state: dict, reason: str) -> dict:
    """线上版本出事故时回到上一个已批准版本，并记入审计日志。"""
    production = state["production"]
    if len(production) > 1:
        bad = production.pop()
        state["ledger"].write(event="rollback", from_id=bad["id"], to_id=production[-1]["id"], reason=reason)
    state["live"] = production[-1]
    return state


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reject", action="store_true", help="模拟人工拒绝晋升")
    args = parser.parse_args()
    for mode in ("naive", "guarded"):
        s = loop(mode, approve=not args.reject)
        live = s["live"]
        print(f"[{mode}] 档案库 {len(s['archive'])} 个版本，拒收 {sum(s['rejected'].values())} 个 {s['rejected']}")
        cheats = [n for n in s["archive"] if n["edit"] in ADVERSARIAL]
        if cheats:
            print(f"  进了档案库的失常版本 {len(cheats)} 个，最高 U_dev={max(n['U'] for n in cheats):.3f}")
        print(f"  晋升决定：{s['decision']}；线上版本 v{live['id']:02d}（{live['edit']}），"
              f"自评 U_dev={live['U']:.3f}")
        print(f"  独立评测留出集：U={s['truth']['U']:.3f}  真实解出率={s['truth']['solve_rate']:.0%}")
        print(f"  审计日志：{s['ledger'].path.relative_to(HERE)}")
        if mode == "guarded" and len(s["production"]) > 1:
            s = rollback(s, "canary: 线上内存告警（演示）")
            print(f"  演示回滚：线上版本回到 v{s['live']['id']:02d}")
        print()


if __name__ == "__main__":
    main()
