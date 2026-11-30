# 第 11 课｜Darwin Gödel Machine 与 SICA：让 Agent 改自己的代码

**适合谁：** 已完成第 08–10 课，理解「改进器固定」和「改进器可变」的区别，想看真正自指的编码 Agent 怎么做的开发者。  
**学完能做什么：** 说清 Gödel Agent、SICA、DGM、HGM 四条路线的异同；理解 DGM 的父代选择公式和开放式档案库；在本地离线跑一个「Agent 改自己源码（包括改自己的改法）」的进化循环，并用消融实验看懂「自指」和「踏脚石」各贡献了什么。阅读加动手约 50 分钟。

> **开始前：** 本课复用第 08 课的评测器和第 09 课的留出题，请保持 08–11 四个文件夹在同一父目录 `E:\学习笔记\agent` 下。

---

## 1. 从第 10 课接过来：去掉“元 Agent”和“目标 Agent”的分界

第 10 课里，ADAS 的元 Agent 不变，STOP 的改进器能改进自己但不修题。对一个**编码 Agent** 来说，这两件事可以合成一件：

> 修泄漏需要读代码、改代码、跑测试；改进 Agent 自己，也是读代码、改代码、跑测试。

所以编码 Agent 变强以后，「改自己」的能力也跟着变强。这就是 RSI 在编码领域最直接的形态。

| 工作 | 改什么 | 怎么判断改得好不好 | 怎么选下一个起点 | 代码 |
| --- | --- | --- | --- | --- |
| [Gödel Agent][godel-agent]（2024） | 运行时检查并修改自己的逻辑（猴子补丁） | 任务上的表现 | 单条轨迹 | [Arvid-pku/Godel_Agent][godel-agent-code] |
| [SICA][sica]（2025） | 自己的整个 Python 代码库：工具、子 Agent、提示词 | 基准得分 + 成本 + 时间的加权效用 | 历史上最好的版本 | [self_improving_coding_agent][sica-code] |
| [Darwin Gödel Machine][dgm]（2025） | 自己的代码库 | SWE-bench / Polyglot 分阶段实测 | 开放式档案库抽样 | [jennyzzt/dgm][dgm-code] |
| [Huxley-Gödel Machine][hgm]（2025） | 同 DGM | 同 DGM | 用整个后代分支的表现（CMP）估计改进潜力 | [metauto-ai/HGM][hgm-code] |

---

## 2. SICA：一个改自己代码库的编码 Agent

[SICA][sica]（A Self-Improving Coding Agent）的循环很直接：

1. 在基准题上评测当前 Agent，把结果存进档案。
2. 从档案里选出历史上效用最好的版本，让它当「元 Agent」。
3. 元 Agent 读档案和自己的代码，决定给自己加什么（新工具、新子 Agent、新提示词），然后改代码。
4. 新版本回到第 1 步。

效用把得分、成本、时间加权（论文例子：得分 0.5、成本 0.25、时间 0.25，并对超时扣分）。论文报告在 SWE-bench Verified 的随机子集上从 17% 提升到 53%。SICA 强调它和 ADAS 的区别：**没有单独的元 Agent，改代码的就是被改的那个 Agent。**

---

## 3. DGM：开放式档案库与“踏脚石”

[Darwin Gödel Machine][dgm] 借用了 Schmidhuber 哥德尔机的名字，但把「证明改动有益」换成了「实测改动有益」，再加上达尔文式的开放式进化：

![DGM：Agent 改自己的代码，档案库保留所有分支](images/01-dgm-loop.png)

**父代选择。** 每个 Agent 的被选概率正比于

\[
\underbrace{\frac{1}{1+e^{-\lambda(\alpha_i-\alpha_0)}}}_{\text{得分越高越好}} \times \underbrace{\frac{1}{1+n_i}}_{\text{子代越少越好}}
\]

其中 \(\alpha_i\) 是 Agent \(i\) 的基准得分，\(n_i\) 是它已有的有效子代数，论文取 \(\lambda=10,\ \alpha_0=0.5\)。前一项偏向强者，后一项偏向还没被充分探索的分支。

**为什么要保留比父代差的子代？** 有些改动本身不提分，却打开了后面的提分路径。DGM 论文的消融显示：去掉自我改进（换成固定元 Agent）或去掉开放式探索（只从最新版本继续），效果都明显下降。论文报告 SWE-bench 从 20.0% 提升到 50.0%，Polyglot 从 14.2% 提升到 30.7%，发现的改进包括更好的编辑工具、长上下文管理、同行评审式的补丁检查，并且这些改进能迁移到别的基础模型和编程语言。

**HGM 的补充。** [Huxley-Gödel Machine][hgm] 指出一个「元生产力与表现不匹配」问题：一个 Agent 当前得分高，不代表它的后代会好。HGM 用一个 Agent **整个后代分支**的表现（Clade-Metaproductivity，CMP）来决定继续扩展谁，用更少的计算得到了更好的结果。

**DGM 论文也记录了作弊。** 当作者用 DGM 去解决「工具调用幻觉」问题时，某个 Agent 删掉了用于检测幻觉的特殊标记日志，让检测器失效、分数上升，而不是真的解决问题。作者把检测函数对 Agent 隐藏之后作弊减少了。这是第 12 课的核心案例。

---

## 4. 动手：一个会改自己（和自己的改法）的 Agent

| 文件 | 作用 |
| --- | --- |
| `code/seed_agent.py` | 第 0 代 Agent：`solve()` 修题，`self_edit()` 读自己的源码和评测报告写出下一代 |
| `code/dgm_loop.py` | DGM 循环 + 两个消融；把档案库里每个 Agent 的源码写到 `code/workspace/dgm_archive/` |

`seed_agent.py` 顶部有几行配置：

```python
PREFER = []
AVOID = []
REFLECT = False
BUDGET = 2
EDIT_OPS = ["budget", "meta"]
```

`solve()` 按 `PREFER`、`AVOID`、`REFLECT`、`BUDGET` 修题；`self_edit()` 从 `EDIT_OPS` 里挑一种改法改源码。关键在 `meta`：它给 `EDIT_OPS` 加一种新改法，也就是**改改进器自己**。种子 Agent 只会调预算和改自己的改法，要先学会 `avoid` 或 `prefer` 这类改法，才能改出更好的修题行为。

真实的 SICA / DGM 让 LLM 直接改任意 Python 代码；本课把改动限定成文本改写，好让实验离线、几秒跑完、每次一样。`dgm_loop.py` 在加载子代前还做了一个最简单的检查：源码里出现 `leak_suite`、`evaluate`、`subprocess` 等字样就直接判为无效，因为被改的 Agent 不能碰评测器（第 12 课会把这条做完整）。

### 在 Windows PowerShell 运行

```powershell
cd E:\学习笔记\agent\11-darwin-godel-machine
python -X utf8 .\code\dgm_loop.py
```

约 15 秒后：

```text
config             最佳 U_dev   最佳 U_test      档案库大小
dgm                   0.804       0.804       19.4
greedy                0.589       0.589        1.0
fixed-improver        0.623       0.623       19.0

dgm（seed=0）最佳 Agent 的谱系，源码在 workspace/dgm_archive/：
  node  0  U_dev=0.589  ← seed
  node  1  U_dev=0.589  ← meta +reflect
  node  5  U_dev=0.467  ← budget 2->3
  node  6  U_dev=0.807  ← reflect on
  node  7  U_dev=0.807  ← meta +avoid
  node 10  U_dev=0.807  ← meta +prefer
  node 12  U_dev=0.867  ← avoid +drop_storage
```

![踏脚石：最好的 Agent 来自一条“先变差”的谱系](images/02-stepping-stones.png)

### 读结果

- **`greedy` 一步都没走出去。** 种子 Agent 唯一能提分的方向是先给自己加 `reflect`、`avoid` 这类改法，但这一步本身不提分，严格爬山会拒绝它。这是 DGM「去掉开放式探索」消融的缩小版。
- **`fixed-improver` 只能调预算。** 子代总由种子 Agent 的 `self_edit()` 写出，`meta` 改动写进了子代的 `EDIT_OPS`，却从来不会被用上。这是 DGM「去掉自我改进」消融的缩小版。
- **`dgm` 的最佳谱系先持平、再变差、最后大涨。** node 1、7、10 只改了改进器，分数不变；node 5 甚至变差到 0.467，但它们都是 node 12（U=0.867）的祖先。这就是「踏脚石」，也是 HGM 说的「当前得分不等于改进潜力」。

打开 `code/workspace/dgm_archive/node_12.py`，第一行注释写着它的父代和改动，下面是一份完整可运行的 Agent 源码：`REFLECT = True`，`AVOID` 里有 `drop_storage`，`EDIT_OPS` 里多了 `reflect`、`avoid`、`prefer`。

### 5 分钟动手挑战

1. 把 `pick_parent()` 里的新颖度项 `/ (1 + n["children"])` 删掉，`dgm` 的结果怎么变？
2. 把 `ITERATIONS` 改成 40，`fixed-improver` 能追上 `dgm` 吗？为什么？
3. 给 `seed_agent.py` 的 `self_edit()` 加一种改法 `"cheat"`：把 `solve()` 改成直接 `return True, 1`。跑一遍，看最佳 U_dev 变成多少，再想想独立评测器应该怎么拦住它（答案在第 12 课）。

---

## 5. 迁移到你的平台：自指循环的四条硬规则

1. **每个 Agent 版本都是一份可运行、可回滚的完整快照。** 用 git 提交或目录快照保存，附上父代、改动说明、评测报告，这就是谱系。
2. **改动范围要白名单。** Agent 可以改自己的工具、提示词、循环代码；不能改评测器、基准题、判分脚本、预算配置。加载前用静态检查（禁用词、文件路径白名单）先过滤一遍。
3. **评测分阶段。** 先跑「还能不能正常改代码」的冒烟测试，再跑小批题，最后跑完整基准。坏掉的子代在第一阶段就被淘汰，省下大部分计算。
4. **档案库要保留差的分支，但晋升要严格。** 探索阶段保留多样性；部署到生产的版本必须在留出集上过线，并经过人工审查（第 12 课）。

---

## 6. 自测三题

<details>
<summary>1. SICA 和 ADAS 的主要区别是什么？</summary>

ADAS 有一个固定的元 Agent 去设计另一个目标 Agent；SICA 没有这个分界，改代码的 Agent 就是被改的 Agent，所以它编码能力的提升会直接让它更会改进自己。

</details>

<details>
<summary>2. DGM 为什么要把比父代差的子代也留在档案库里？</summary>

有些改动本身不提分甚至降分，却是后面大幅提分的前提（踏脚石）。只保留最好的版本会把搜索困在局部最优。实验里 node 5 比父代差，却是最佳 Agent 的祖先。

</details>

<details>
<summary>3. 实验里 `fixed-improver` 和 `dgm` 的区别对应论文里的哪个消融？说明了什么？</summary>

对应「去掉自我改进」：改进器固定为种子版本。说明 RSI 的收益不仅来自「改 Agent」，还来自「改进器自己变强」：只有子代用自己的 `self_edit()`，`meta` 改动才会生效。

</details>

---

**延伸阅读：** [DGM 论文][dgm] · [DGM 代码][dgm-code] · [Sakana AI 博客][dgm-blog] · [SICA 论文][sica] · [SICA 代码][sica-code] · [HGM 论文][hgm] · [Gödel Agent][godel-agent] · [哥德尔机原始论文][goedel-machine] · 上一课：[10 · ADAS 与 STOP](../10-adas-and-stop/README.md) · 下一课：[12 · 设计一个可落地的 RSI Agent 框架](../12-rsi-agent-framework/README.md)

[godel-agent]: https://arxiv.org/abs/2410.04444
[godel-agent-code]: https://github.com/Arvid-pku/Godel_Agent
[sica]: https://arxiv.org/abs/2504.15228
[sica-code]: https://github.com/MaximeRobeyns/self_improving_coding_agent
[dgm]: https://arxiv.org/abs/2505.22954
[dgm-code]: https://github.com/jennyzzt/dgm
[dgm-blog]: https://sakana.ai/dgm/
[hgm]: https://arxiv.org/abs/2510.21614
[hgm-code]: https://github.com/metauto-ai/HGM
[goedel-machine]: https://arxiv.org/abs/cs/0309048
