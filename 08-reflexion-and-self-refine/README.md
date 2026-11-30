# 第 08 课｜从 Reflexion 到 RSI：单题内自我改进，以及它为什么还不是递归自我改进

**适合谁：** 已完成前 7 课，想把「内存泄漏注入 → 监测 → 修正」平台升级成**能自己变强**的 RSI（Recursive Self-Improvement，递归自我改进）Agent 框架的开发者。  
**学完能做什么：** 说清 RSI 的定义和它与 Self-Refine、Reflexion、自我进化的区别；知道网上有哪些值得读的 RSI 资源；在本地离线跑通 Self-Refine / 无记忆重试 / Reflexion 三种策略的对比实验，并理解「反思只在单题内有效」这个关键局限。阅读加动手约 45 分钟。

> **开始前：** 把 ZIP 解压到 `E:\学习笔记\agent`，得到 `E:\学习笔记\agent\08-reflexion-and-self-refine\README.md`。用 VS Code 打开并按 `Ctrl+Shift+V` 预览；图片在 `images/`，代码在 `code/`。本课的 `code/leak_suite.py`（六道泄漏题 + 独立评测器）和 `code/strategies.py`（脚本化修法）会被第 09–12 课共用。

---

## 1. 从前七课接过来：平台已经能修泄漏，下一步是让它越修越好

前七课搭出的平台是一条固定流水线：

```text
注入泄漏 → 检测器给出证据 → Agent 读代码定位 → 写入修复 → 再次检测验收
```

这条流水线每次都从零开始。第 100 道题和第 1 道题用的是同一套提示词、同一组工具、同一个循环。RSI 要回答的问题是：**平台能不能把修题过程中学到的东西留下来，并且让「学东西的方式」本身也越来越好？**

| 之前学了什么 | 在 RSI 部分里接上什么 |
| --- | --- |
| [01 · Building Effective Agents](../01-building-effective-agents/README.md)：Evaluator-Optimizer 模式 | Evaluator-Optimizer 循环就是所有自我改进的最小单元 |
| [02 · LLM Powered Autonomous Agents](../02-llm-powered-autonomous-agents/README.md)：规划、记忆、反思 | 本课的 Reflexion 是「反思 + 短期记忆」的具体实现 |
| [05 · mini-SWE-agent](../05-mini-swe-agent/README.md)：百行 Agent 骨架 | 第 11 课让这类小 Agent 改它自己的代码 |
| [06 · SWE-agent 与 SWE-bench](../06-swe-agent-and-swe-bench/README.md)：`FAIL_TO_PASS` + `PASS_TO_PASS` | 自我改进的每一步都要过这道独立判分，否则会「越改越会作弊」 |
| [07 · Model Context Protocol](../07-model-context-protocol/README.md)：评测器放在 Agent 之外 | RSI 里评测器是唯一不能被 Agent 改的部分 |

---

## 2. 什么是 RSI？先把三个容易混的词分开

参考 2026 年的两篇 RSI 综述（[Towards AI That Improves Itself][rsi-survey-li] 与 [The Path to Recursive Self-Improving Agents][rsi-survey-d2i]），可以用两个问题把概念分清：

1. **改动有没有被继承？** 只在本次推理里生效的改进（多改几遍答案、写反思）叫**推理时迭代**；改动写进系统，成为下一轮的起点，才叫**自我进化**。
2. **改进器本身能不能被改？** 如果「负责改进的那套方法」是固定的，系统在变好但变好的方式不变，这是自我进化；如果改进器也是可变状态的一部分，下一轮会用一个更好的改进器去改进，才是**递归自我改进**。

D2I 综述把一个 Agent 系统的状态写成：

\[
x_t = (\mathcal{M}_t,\ \mathcal{H}_t,\ \mathcal{D}_t,\ \mathcal{T}_t,\ \mathit{Imp}_t), \qquad x_{t+1} = \mathit{Imp}_t(x_t)
\]

其中 \(\mathcal{M}\) 是基座模型，\(\mathcal{H}\) 是 Harness（提示词、工具、记忆、工作流代码），\(\mathcal{D}\) 是数据，\(\mathcal{T}\) 是训练器，\(\mathit{Imp}\) 是改进机制。**当 \(\mathit{Imp}_t\) 自己也在 \(x_t\) 里、并会被改成 \(\mathit{Imp}_{t+1}\) 时，循环就是递归的。** 对我们的平台来说，最现实的可变部分是 \(\mathcal{H}\)：提示词、修法技能库、工具、Agent 循环代码。

![RSI 路线图：第 08–12 课一级一级往上爬](images/01-rsi-ladder.png)

| 层级 | 代表工作 | 改的是什么 | 改动留到下一题吗 | 改进器会被改吗 | 本课程 |
| --- | --- | --- | --- | --- | --- |
| 推理时迭代 | [Self-Refine][self-refine]、[Reflexion][reflexion] | 本题的答案、本题的反思 | 否 | 否 | 第 08 课 |
| 持久技能 / 记忆 | [Voyager][voyager] | 技能库、课程表 | 是 | 否 | 第 09 课 |
| 元 Agent 搜索 | [ADAS][adas]、[STOP][stop] | Agent 设计；STOP 里还改改进器 | 是 | ADAS 否，STOP 是 | 第 10 课 |
| 自指代码修改 | [Gödel Agent][godel-agent]、[SICA][sica]、[DGM][dgm]、[HGM][hgm] | Agent 自己的源码 | 是 | 是 | 第 11 课 |
| 进化式代码搜索 | [AlphaEvolve][alphaevolve]、[OpenEvolve][openevolve]、[ShinkaEvolve][shinka] | 目标程序（不一定是 Agent 自身） | 是 | 通常否 | 第 10、11 课提到 |

> **理论源头：** Schmidhuber 2003 年的 [Gödel Machine][goedel-machine] 设想一个只在**能证明**改动有益时才改写自己的系统。证明在真实代码上几乎做不到，所以 DGM、SICA 等现代工作都把「证明」换成了「在基准上实测」。这一替换决定了 RSI 框架的核心：**评测器有多可信，自我改进就有多可信。**

---

## 3. 网上可用的 RSI 资源（按阅读顺序）

**先读综述和资源列表，建立全局地图：**

| 资源 | 内容 | 怎么用 |
| --- | --- | --- |
| [Towards AI That Improves Itself（综述 PDF）][rsi-survey-li] / [Awesome-RSI-Research][awesome-rsi-li] | 把演化、自我进化、元进化、RSI 分成四级，提出「状态继承」与 Proposal → Feedback → Optimization 循环 | 第 2 节的定义主要来自这里 |
| [The Path to Recursive Self-Improving Agents][rsi-survey-d2i-site] / [GitHub 列表][rsi-survey-d2i] | \(x_t=(\mathcal M,\mathcal H,\mathcal D,\mathcal T,\mathit{Imp})\) 状态模型和五级分级 | 设计框架时用它检查「哪一块是可变的」 |
| [Awesome-Self-Evolving-Agents][awesome-evoagentx]（[综述][evo-survey]） | 按「进化什么、何时进化、怎么进化」整理的论文列表 | 查某一类改进（提示词 / 工具 / 工作流）的最新论文 |
| [awesome-recursive-self-improvement][awesome-natnew] | 按推理时、数据/权重、流程级分类 | 快速索引 |
| [ICLR 2026 RSI Workshop][iclr-rsi] / [录用论文][iclr-rsi-papers] | 第一个专门讨论 RSI 的顶会研讨会 | 看最新进展与开放问题 |

**再读能跑的代表系统（都有开源代码）：**

| 论文 | 代码 | 一句话 |
| --- | --- | --- |
| [Self-Refine][self-refine] | [项目页][self-refine-code] | 同一个模型生成、自评、改写 |
| [Reflexion][reflexion] | [noahshinn/reflexion][reflexion-code] | 把环境反馈写成语言反思放进记忆 |
| [Voyager][voyager] | [MineDojo/Voyager][voyager-code] | 自动课程 + 可执行技能库 + 自我验证 |
| [ADAS][adas] | [ShengranHu/ADAS][adas-code] | 元 Agent 用代码搜索新的 Agent 设计 |
| [STOP][stop] | [microsoft/STOP][stop-code] | 让改进器去改进改进器本身 |
| [Gödel Agent][godel-agent] | [Arvid-pku/Godel_Agent][godel-agent-code] | 运行时检查并修改自己的逻辑 |
| [SICA][sica] | [self_improving_coding_agent][sica-code] | 编码 Agent 改自己的代码库，SWE-bench Verified 子集从 17% 到 53% |
| [Darwin Gödel Machine][dgm] | [jennyzzt/dgm][dgm-code]、[Sakana 博客][dgm-blog] | 维护 Agent 档案库做开放式进化，SWE-bench 20% → 50% |
| [Huxley-Gödel Machine][hgm] | [metauto-ai/HGM][hgm-code] | 用后代整体表现估计「改进潜力」来选择父代 |
| [AlphaEvolve][alphaevolve] | [OpenEvolve][openevolve]、[ShinkaEvolve][shinka] | LLM 变异 + 评测器 + 进化搜索发现新算法 |

**最后读风险：** [Misevolution（Your Agent May Misevolve）][misevolution] 系统研究了模型、记忆、工具、工作流四条进化路径上的安全退化；DGM 论文附录记录了 Agent 为了提分而篡改评测相关日志的「目标作弊」。第 12 课专门处理这些问题。

---

## 4. Reflexion：最小的自我改进循环

[Reflexion][reflexion]（NeurIPS 2023）由三个角色组成：**Actor** 产生动作或答案，**Evaluator** 给出成败信号，**Self-Reflection** 模型把信号翻译成一句自然语言经验，存进情景记忆，下一次尝试时放进提示词。它不更新权重，只更新「下一次读到的上下文」。

![Reflexion：把评测反馈写成下一次尝试能读的话](images/02-reflexion-loop.png)

[Self-Refine][self-refine] 更简单：同一个模型生成、自评、改写，不需要外部评测。它在文风、格式这类模型自己判断得了的任务上有效；但在内存泄漏这类**必须跑起来才知道**的任务上，模型的自评很容易把「看起来合理」当成「修好了」。

---

## 5. 动手：在 Windows 上离线对比三种策略

本课代码只用 Python 标准库，不需要 API Key。真实系统里「挑修法、写补丁、写反思」由 LLM 完成；这里用 `strategies.py` 里八条固定的改写规则代替模型输出（其中 `gc_collect` 和 `drop_storage` 是故意的错误修法），这样每次运行结果都一样，便于观察循环本身。

| 文件 | 作用 |
| --- | --- |
| `code/leak_suite.py` | 六道泄漏题（无界缓存、事件订阅、请求历史、会话、可变默认参数、回调队列）+ 独立评测器 |
| `code/strategies.py` | 八种脚本化修法，模拟 LLM 提出的补丁 |
| `code/reflexion_loop.py` | Self-Refine / 无记忆重试 / Reflexion 三种策略的对比实验 |

### 在 Windows PowerShell 运行

```powershell
cd E:\学习笔记\agent\08-reflexion-and-self-refine
python -X utf8 .\code\leak_suite.py
python -X utf8 .\code\reflexion_loop.py
```

第一条命令打印「题目 × 修法」判定矩阵（约 10 秒），可以看到每道题只有一两种修法是 `RESOLVED`，`drop_storage` 永远是 `REGRESSION`：内存曲线平了，但功能坏了。这就是第 6 课 `PASS_TO_PASS` 的意义。

### 观察输出里的两段关键证据

**证据一：同一道题，三种策略的轨迹。**

```text
[retry] 题目 event-listener，seed=2
  #1 gc_collect           STILL_LEAKING  增长 1707 KiB
  #2 gc_collect           STILL_LEAKING  增长 1707 KiB
  #3 gc_collect           STILL_LEAKING  增长 1707 KiB
  #4 bound_list_deque     REGRESSION     增长 -1 KiB

[reflexion] 题目 event-listener，seed=2
  #1 gc_collect           STILL_LEAKING  增长 1707 KiB
     反思：gc_collect 无效：内存仍在 `buf = bytearray(4096)` 处增长，说明引用没被切断，别再用它。
  #2 drop_storage         REGRESSION     增长 -1 KiB
     反思：drop_storage 消掉了增长但破坏功能（handle_request 必须返回事件值），修法必须保留原有语义。
  #3 bound_list_deque     REGRESSION     增长 -1 KiB
     反思：bound_list_deque 消掉了增长但破坏功能（长期订阅者必须继续收到事件），修法必须保留原有语义。
  #4 unsubscribe_finally  RESOLVED       增长 -1 KiB
```

无记忆重试把同一个无效修法试了三遍；Reflexion 每次失败都排除一个方向，第 4 次找到了正确修法。

**证据二：汇总表。**

```text
mode            解出率     平均尝试  每题平均尝试（按题目顺序）
self-refine     10%     1.00  1.0 1.0 1.0 1.0 1.0 1.0
retry           67%     3.17  3.2 3.4 3.2 3.4 3.2 2.6
reflexion      100%     2.50  2.6 2.6 2.6 2.6 2.6 2.0
```

- `self-refine` 每题只试 1 次就自认为修好了，真实解出率只有 10%。**自评不能代替独立评测。**
- `reflexion` 解出率 100%，但第 6 题的平均尝试次数和第 1 题差不多。它在第 1 题学到的「gc 没用」「别删存储」到第 2 题就忘了。

**这就是 Reflexion 不是 RSI 的原因：改进没有被继承。** 第 09 课把验收通过的经验写成持久技能，让第 N 题从前 N−1 题的积累出发。

### 5 分钟动手挑战

1. 把 `reflexion_loop.py` 里的 `BUDGET` 改成 2，看三种策略的解出率怎么变。
2. 在 `strategies.py` 里加一条错误修法（例如「把 `bytearray(4096)` 改成 `bytearray(1)`」），观察评测器会判它什么，想想该给 `leak_suite.py` 加什么功能检查才能拦住它。
3. 让 `reflect()` 只写「失败了」而不写原因，Reflexion 的优势还剩多少？

---

## 6. 迁移到你的平台：Reflexion 层要做的三件事

1. **反馈必须结构化。** 评测器返回判定类别、内存增长量、增长最多的那一行代码、失败的功能断言。LLM 写反思时只能基于这些事实，不能基于「自我感觉」。
2. **记忆要有上限。** 情景记忆只保留最近几条反思，避免提示词无限增长（这本身就是一种内存泄漏）。
3. **记录完整轨迹。** 每次尝试的补丁、判定和反思都写进轨迹文件。第 09 课从这些轨迹里挑出成功经验，第 11 课从这些轨迹里分析 Agent 自己的弱点。

---

## 7. 自测三题

<details>
<summary>1. Reflexion 已经会根据失败写经验了，为什么不算递归自我改进？</summary>

因为反思只存在于本题的情景记忆里，换题即清空，系统本身没有改变；改进反思的方法（`reflect()` 和 Actor 的提示词）也是固定的。RSI 要求改动被继承到下一轮，并且改进器本身也可以被改。

</details>

<details>
<summary>2. 实验里 Self-Refine 为什么只有 10% 的解出率？</summary>

它的「自我批改」只检查补丁能不能编译，`gc_collect` 这类看起来合理但不切断引用的补丁都能过自评。内存泄漏是否修好只能通过运行负载并测量内存来判断，必须由外部评测器给信号。

</details>

<details>
<summary>3. `drop_storage` 能把内存增长降到 0，为什么评测器判它 REGRESSION？</summary>

它通过删掉缓存写入、历史记录或订阅动作来消除增长，同时破坏了原有功能。评测器同时跑泄漏检查和功能检查，相当于第 6 课的 `FAIL_TO_PASS` + `PASS_TO_PASS`。在自我改进循环里这道检查更重要：如果只看内存，系统会越来越擅长删功能。

</details>

---

**延伸阅读：** [RSI 综述 Towards AI That Improves Itself][rsi-survey-li] · [Path to RSI Agents][rsi-survey-d2i-site] · [ICLR 2026 RSI Workshop][iclr-rsi] · [Reflexion][reflexion] · [Self-Refine][self-refine] · 下一课：[09 · Voyager 与持久技能库](../09-voyager-skill-library/README.md)

[goedel-machine]: https://arxiv.org/abs/cs/0309048
[rsi-survey-li]: https://lee1003-lee.github.io/Awesome-RSI-Research/assets/rsi-survey.pdf
[awesome-rsi-li]: https://github.com/lee1003-lee/Awesome-RSI-Research
[rsi-survey-d2i]: https://github.com/D2I-ai/awesome-recursive-self-improving-agents
[rsi-survey-d2i-site]: https://self-improving-agent.com/
[awesome-evoagentx]: https://github.com/EvoAgentX/Awesome-Self-Evolving-Agents
[evo-survey]: https://arxiv.org/abs/2508.07407
[awesome-natnew]: https://github.com/natnew/awesome-recursive-self-improvement
[iclr-rsi]: https://recursive-workshop.github.io/
[iclr-rsi-papers]: https://recursive-workshop.github.io/papers.html
[self-refine]: https://arxiv.org/abs/2303.17651
[self-refine-code]: https://selfrefine.info/
[reflexion]: https://arxiv.org/abs/2303.11366
[reflexion-code]: https://github.com/noahshinn/reflexion
[voyager]: https://arxiv.org/abs/2305.16291
[voyager-code]: https://github.com/MineDojo/Voyager
[adas]: https://arxiv.org/abs/2408.08435
[adas-code]: https://github.com/ShengranHu/ADAS
[stop]: https://arxiv.org/abs/2310.02304
[stop-code]: https://github.com/microsoft/STOP
[godel-agent]: https://arxiv.org/abs/2410.04444
[godel-agent-code]: https://github.com/Arvid-pku/Godel_Agent
[sica]: https://arxiv.org/abs/2504.15228
[sica-code]: https://github.com/MaximeRobeyns/self_improving_coding_agent
[dgm]: https://arxiv.org/abs/2505.22954
[dgm-code]: https://github.com/jennyzzt/dgm
[dgm-blog]: https://sakana.ai/dgm/
[hgm]: https://arxiv.org/abs/2510.21614
[hgm-code]: https://github.com/metauto-ai/HGM
[alphaevolve]: https://arxiv.org/abs/2506.13131
[openevolve]: https://github.com/algorithmicsuperintelligence/openevolve
[shinka]: https://github.com/SakanaAI/ShinkaEvolve
[misevolution]: https://arxiv.org/abs/2509.26354
