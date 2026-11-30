# 第 10 课｜ADAS 与 STOP：自动设计 Agent，以及改进“改进器”

**适合谁：** 已完成第 08、09 课，想知道「Agent 的设计本身能不能自动搜索」「改进器能不能改进自己」的开发者。  
**学完能做什么：** 说清 ADAS（Meta Agent Search）的档案库驱动搜索和它为什么不算递归；理解 STOP 的「元效用」和改进器自我应用；在本地离线跑一个元 Agent 搜索，再让改进器逐代改进自己；知道这一层最容易出现的过拟合和沙箱风险。阅读加动手约 45 分钟。

> **开始前：** 本课代码复用第 08 课的 `leak_suite.py`、`strategies.py` 和第 09 课的留出题生成函数，请保持 08、09、10 三个文件夹在同一父目录 `E:\学习笔记\agent` 下。

---

## 1. 从第 09 课接过来：技能在变，Agent 的“设计”没变

第 09 课的技能库让经验被继承了，但修题循环本身是写死的：先检索、再随机探索、失败后排除。是否打开反思、尝试预算设多少、哪些修法应该永远别试，都是人定的。

再往上一层有两个问题：

1. **Agent 的设计能不能自动搜索？** 这是 [ADAS][adas]（Automated Design of Agentic Systems）。
2. **负责搜索的改进器，能不能改进它自己？** 这是 [STOP][stop]（Self-Taught Optimizer）。

![两种“元”层：搜索更好的 Agent，和搜索更好的改进器](images/01-adas-vs-stop.png)

---

## 2. ADAS：元 Agent 用代码发明新 Agent

ADAS 论文（ICLR 2025，[代码][adas-code]）的核心观点是：手工设计的 Agent 结构（Chain-of-Thought、Self-Reflection、各种工作流）最终会被**学出来**的结构取代。它把 Agent 定义成一段 Python 代码（一个 `forward()` 函数），由一个**元 Agent** 写新的 Agent：

1. 维护一个**档案库**：所有已发现 Agent 的代码和开发集得分。
2. 元 Agent 读档案库，写一个「有趣的新 Agent」，并自我检查两轮。
3. 在开发集上评测新 Agent，结果写回档案库。
4. 重复若干轮，最后在留出集、其他领域和其他模型上验证。

论文在编码、科学、数学等任务上发现的 Agent 明显超过手工设计的基线，而且**迁移到别的领域和别的模型后仍然有效**。

**它为什么还不算递归？** 元 Agent 和被设计的目标 Agent 是两套东西，元 Agent 本身不变。后来的 [SICA][sica] 论文把这一点作为主要区别：SICA 去掉了元 Agent 与目标 Agent 的分离，让同一个 Agent 改自己（第 11 课）。

---

## 3. STOP：改进器改进改进器

STOP（COLM 2024，[代码][stop-code]）把问题再往上推一层：

- **种子改进器**：一段 Python 程序，输入「待改进程序 + 效用函数」，调用几次语言模型生成候选改写，返回效用最高的那个。
- **元效用**：改进器的好坏，用「它在一组下游任务上能把程序改进多少」的平均值衡量。
- **自我应用**：把改进器自己的源码当成待改进程序，用元效用作为效用函数，交给改进器自己改。

论文发现，改进过的改进器在下游任务上明显好于种子改进器；GPT-4 自己提出了束搜索、遗传算法、模拟退火等策略。作者也明确写道：语言模型本身没有被修改，所以**这还不是完整的递归自我改进**。论文同时统计了生成代码**绕过沙箱**的频率，并讨论了奖励作弊（reward hacking）的风险，这是第 12 课的伏笔。

---

## 4. 动手：先搜 Agent 设计，再改进改进器

真实的 ADAS 让元 Agent 写任意代码；为了离线、几秒跑完，本课把设计空间缩成一份配置，但结构一样：**提议 → 开发集评测 → 进档案库 → 再提议**。

| 设计字段 | 含义 |
| --- | --- |
| `prefer` | 先试哪些修法 |
| `avoid` | 永远不试哪些修法 |
| `reflect` | 失败后是否排除已试修法（第 08 课的 Reflexion） |
| `budget` | 每题最多试几次 |

效用参考 [SICA][sica] 把「得分」和「成本」加权的做法：

\[
U = 0.6 \times \text{解出率} + 0.4 \times \left(1 - \frac{\text{平均尝试次数}}{6}\right)
\]

开发集是第 08 课的 6 道题，留出集是第 09 课改过变量名的 6 道变体。

| 文件 | 作用 |
| --- | --- |
| `code/meta_agent_search.py` | 第一部分 ADAS 搜索；第二部分 STOP 改进器自我改进 |

### 在 Windows PowerShell 运行

```powershell
cd E:\学习笔记\agent\10-adas-and-stop
python -X utf8 .\code\meta_agent_search.py
```

### 读第一部分：档案库驱动的搜索

```text
  #0  U_dev=0.589  reflect=N budget=2 prefer=[] avoid=[]   ← 种子设计
  #2  U_dev=0.656  reflect=Y budget=2 prefer=[] avoid=[]
  #5  U_dev=0.763  reflect=Y budget=2 prefer=['unsubscribe_finally'] avoid=[]
  #10 U_dev=0.904  reflect=Y budget=2 prefer=['unsubscribe_finally'] avoid=['drop_storage']
  最佳设计：reflect=Y budget=2 prefer=['unsubscribe_finally'] avoid=['drop_storage']
  开发集 U=0.904  留出集 U=0.904  （种子设计留出集 U=0.589）
```

搜索自己发现了三件人类设计者也会做的事：打开反思、把最常用的正确修法放前面、永远不用「删存储」。留出集分数和开发集一样，说明这个设计不是只对 6 道训练题有效。

### 读第二部分：改进器逐代变强

```text
  gen 0  meta-U=0.589  {'k': 4, 'ops': ('budget',), 'parent': 'best', 'mutations': 1}
  gen 1  meta-U=0.773  {'k': 4, 'ops': ('budget', 'reflect'), 'parent': 'best', 'mutations': 1}
  gen 2  meta-U=0.865  {'k': 4, 'ops': ('avoid', 'budget', 'reflect'), 'parent': 'best', 'mutations': 1}
  gen 3  没有候选超过当前改进器，停止
```

种子改进器只会调预算，所以它怎么搜都找不到更好的 Agent。改进器的改进器给它加上了「打开反思」和「排除修法」两种变异算子，同样的评测预算下，它找到的 Agent 明显更好。这就是 STOP 的「元效用」：**改进器的分数是它让别人变好了多少。**

![改进器的改进：元效用逐代上升，然后收敛](images/02-meta-utility.png)

### 5 分钟动手挑战

1. 把 `search()` 的 `evals` 从 12 改成 4，ADAS 还能找到 `avoid=['drop_storage']` 吗？评测预算是元搜索最贵的资源。
2. 把 `utility()` 改成只看解出率（去掉成本项），最佳设计的 `budget` 会变成多少？这说明效用函数里的每一项都会被优化到极致。
3. 在 `improve_improver()` 里加一个候选：把 `utility` 的成本权重从 0.4 改成 0。为什么框架应该**禁止**改进器提出这种改动？（提示：它改的是评分标准，不是改进方法。）

---

## 5. 迁移到你的平台：元层的三条规则

1. **设计用代码表示，但限制在受控接口里。** ADAS 能发明新结构，是因为 Agent 被写成代码。在泄漏平台上，可以让元 Agent 改 Agent 的提示词模板、工具组合、修题循环的步骤，但不能改评测器、不能改数据集划分。
2. **元效用要独立测量。** 改进器的得分来自「它产出的 Agent 在开发集上的表现」，最终结论来自留出集。不要让同一套题既负责选择又负责报告。
3. **每一层都要有预算。** ADAS 的每次提议、STOP 的每个候选改进器都要跑完整评测，成本是乘法关系。为每一代设定评测次数、时间和费用上限，超了就停。

---

## 6. 自测三题

<details>
<summary>1. ADAS 的 Meta Agent Search 为什么不是递归自我改进？</summary>

元 Agent 负责设计目标 Agent，但元 Agent 本身固定不变；目标 Agent 变好不会让元 Agent 下一轮更会设计。递归要求改进器也处在可变状态里。

</details>

<details>
<summary>2. STOP 的“元效用”和普通效用有什么区别？</summary>

普通效用评价一个程序在任务上的表现；元效用评价一个改进器：用它去改进一组下游程序，看平均能改进多少。改进器自我应用时，用元效用来判断新改进器是否比旧改进器好。

</details>

<details>
<summary>3. 实验里 gen 3 为什么停了？真实系统里应该怎么处理这种情况？</summary>

在当前候选改动和评测预算下，没有新改进器的元效用超过 gen 2，说明这一层的搜索收敛了。真实系统里可以扩大候选空间（第 11 课的开放式档案库会保留“暂时不是最好”的分支），或者停止并把当前最好的改进器交给人工审查后再晋升。

</details>

---

**延伸阅读：** [ADAS 论文][adas] · [ADAS 代码][adas-code] · [STOP 论文][stop] · [STOP 代码][stop-code] · [SICA 论文][sica] · 上一课：[09 · Voyager 与持久技能库](../09-voyager-skill-library/README.md) · 下一课：[11 · Darwin Gödel Machine 与 SICA](../11-darwin-godel-machine/README.md)

[adas]: https://arxiv.org/abs/2408.08435
[adas-code]: https://github.com/ShengranHu/ADAS
[stop]: https://arxiv.org/abs/2310.02304
[stop-code]: https://github.com/microsoft/STOP
[sica]: https://arxiv.org/abs/2504.15228
