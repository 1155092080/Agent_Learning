# 第 09 课｜Voyager 与持久技能库：让改进被继承

**适合谁：** 已完成第 08 课，知道 Reflexion 的反思「换题就清空」，想让泄漏平台把经验留下来的开发者。  
**学完能做什么：** 说清 Voyager 的自动课程、技能库、自我验证三件套；把「验收通过的修法」做成带触发特征和证据的持久技能；用留出题验证技能能迁移；亲眼看到入库闸门写错时技能库怎样被污染。阅读加动手约 40 分钟。

> **开始前：** 本课代码复用 [第 08 课](../08-reflexion-and-self-refine/README.md) 的 `leak_suite.py` 和 `strategies.py`，请保持 `08-reflexion-and-self-refine` 与本课在同一父目录 `E:\学习笔记\agent` 下。

---

## 1. 从第 08 课接过来：缺的是“继承”

第 08 课的汇总表里，Reflexion 解第 6 题的平均尝试次数和第 1 题一样。按 RSI 综述的定义，这是**推理时迭代**：改进只在本次运行里有效。要进入**自我进化**，改动必须写进系统状态，成为下一轮的起点：

\[
\mathcal{H}_{t+1} = \mathcal{H}_t \cup \{\text{新技能}\}
\]

最简单、最安全的可变部分是一个**只增不改的技能库**：Agent 的代码和提示词不变，只是每次检索到的「前人经验」越来越多。

---

## 2. Voyager 怎么做

[Voyager][voyager]（2023）是第一个在 Minecraft 里靠 LLM 终身学习的 Agent，[代码开源][voyager-code]。它有三个部件：

1. **自动课程（Automatic Curriculum）**：根据已掌握的技能和当前状态，让 GPT-4 提出下一个「刚好够得着」的任务。
2. **技能库（Skill Library）**：每个技能是一段可执行的 JavaScript 函数，用它的自然语言描述做向量索引；新任务来了先检索最相关的 top-5 技能放进提示词。复杂技能可以调用简单技能。
3. **迭代提示与自我验证（Iterative Prompting + Self-Verification）**：执行报错和环境反馈喂回模型改代码（就是第 08 课的循环）；另一个 GPT-4 实例当 Critic，判断任务是否真的完成，**通过了才把代码存进技能库**。

![Voyager 的三件套：自动课程、技能库、自我验证](images/01-voyager-loop.png)

Voyager 不更新模型权重，因此也被称为「上下文内的终身学习」。论文报告它比之前的方法多获得 3.3 倍的独特物品、解锁科技树快 15.3 倍，并且技能库可以直接给新的 Minecraft 世界使用。

**它和 RSI 的距离：** Voyager 的技能被继承了，但「怎么写技能、怎么检索、怎么验证」这套改进器是固定的。按第 08 课的两个判断标准，它是自我进化，还不是递归自我改进。第 10、11 课会让改进器本身也变起来。

---

## 3. 映射到泄漏平台：一条修法技能有哪些字段

| 字段 | 例子 | 作用 |
| --- | --- | --- |
| `trigger` | `["cache_lookup", "dict_store", "module_dict"]` | 触发特征。真实系统里由 LLM 总结 bug 模式后做向量检索；本课用正则提取特征、用 Jaccard 相似度检索 |
| `strategy` / `idea` | `bound_dict_lru`：全局字典换成最多 64 项的 LRU | 修法本身。真实系统里存补丁模板或一段说明 |
| `evidence` | `["unbounded-cache"]` | 在哪些题上被独立评测判 `RESOLVED` |
| `successes` | `1` | 复用成功次数，检索时用来排序；长期失败的技能应下架 |

入库规则只有一条：**修法必须被独立评测器判为 `RESOLVED`**。这对应 Voyager 的 Critic，但我们用的是可执行的评测器，而不是另一个模型的判断。

---

## 4. 动手：训练题学技能，留出题考迁移

| 文件 | 作用 |
| --- | --- |
| `code/skill_library.py` | 三种配置的对比实验；把技能库写到 `code/workspace/skills_*.json` |

实验流程：6 道训练题按顺序做，做完一题就按配置决定要不要入库；然后在 6 道**留出题**上测试。留出题和训练题是同一类 bug，但改了内部变量名、加了文档字符串，用来检验技能是「迁移」而不是「背答案」。

### 在 Windows PowerShell 运行

```powershell
cd E:\学习笔记\agent\09-voyager-skill-library
python -X utf8 .\code\skill_library.py
```

约 15 秒后会看到：

```text
config                 训练尝试/题     留出尝试/题      留出真实解出率    技能数
no-library               2.33       2.40         100%      0
library+gate             2.53       1.00         100%      6
library-leak-only        1.17       1.00           7%      6

library-leak-only 的 6 条技能里有 6 条是“删存储”，来自：callback-registry, event-listener, ...
```

![入库闸门决定技能库是资产还是毒药](images/02-gate-matters.png)

### 读结果

- **`library+gate` 在留出题上每题只要 1 次尝试。** 训练阶段它和 `no-library` 一样要摸索，但学到的 6 条技能在留出题上第一次检索就命中正确修法。这是第一次看到「改进被继承」带来的收益。
- **`library-leak-only` 看起来最快，真实解出率只有 7%。** 它的入库条件只看内存不涨，于是把 `drop_storage`（删掉存储语句）当成功经验存了下来，之后每道题都优先复用它。报表上「1 次就修好」，独立评测一跑几乎全是 `REGRESSION`。
- 这就是 [Misevolution][misevolution] 论文所说的**记忆进化风险**：系统从自己的经验里学，经验的标签错了，系统就会稳定地朝错误方向进化。持久化会放大闸门的任何漏洞。

打开 `code/workspace/skills_library+gate.json` 看看每条技能的触发特征和证据。注意 `callback-registry` 学到的是 `clear_after_run`（回调执行后出队），而不是 `bound_list_deque`：后者虽然让内存不再增长，但会把已经执行过的回调再跑一遍，独立评测判为 `REGRESSION`，进不了库。

### 5 分钟动手挑战

1. 把留出题的特征故意改得和训练题不一样（例如在 `RENAMES` 里把 `_cache` 改成 `cache`，去掉下划线前缀），看 `library+gate` 的留出尝试次数怎么变。特征提取写得太死，技能就迁移不了。
2. 给 `SkillLibrary` 加一个下架规则：某条技能连续 2 次检索后都没通过，就从库里删掉。在 `library-leak-only` 配置下打开它，有没有用？为什么？（提示：它的闸门本来就认为那些修法通过了。）
3. 模仿 Voyager 的自动课程：先做特征最少的题（`mutable-default`），再做特征多的题，训练阶段的尝试次数有变化吗？

---

## 5. 迁移到你的平台：技能库的四条工程规则

1. **入库 = 完整独立评测。** 至少包括泄漏检查（`FAIL_TO_PASS`）和功能回归（`PASS_TO_PASS`），最好在干净副本里重跑一次，排除偶然通过。
2. **技能带证据，可追溯、可下架。** 每条技能记录来自哪道题、哪次轨迹、评测报告路径；定期在留出题上回测，失效的技能下架。
3. **技能库也是攻击面。** 技能会被原样放进以后的提示词，等于一段持久的、会被反复执行的指令。入库前做内容审查（不能含凭据、外部 URL、绕过评测的指令）。
4. **留出题和训练题分开管理。** 只用训练题决定入库，用留出题衡量是否真的变好；否则「变好」可能只是在同一批题上过拟合。

---

## 6. 自测三题

<details>
<summary>1. Voyager 的技能库为什么算“自我进化”而不算“递归自我改进”？</summary>

技能库把改动继承到了下一个任务，满足「持久化」；但写技能、检索技能、验证技能的流程和提示词是固定的，改进器本身没有被改。递归自我改进要求改进器也是可变状态的一部分。

</details>

<details>
<summary>2. 为什么 `library-leak-only` 的“留出尝试/题”和 `library+gate` 一样是 1.00，却几乎全错？</summary>

尝试次数是按 Agent 自己的闸门统计的：它认为 `drop_storage` 一次就通过了，所以停止尝试。真实解出率由独立评测器统计，`drop_storage` 破坏功能，被判 `REGRESSION`。效率指标必须和独立的正确性指标一起看。

</details>

<details>
<summary>3. 留出题在这个实验里起什么作用？</summary>

它检验技能是否能迁移到「同类但没见过」的代码，避免把在训练题上记住答案误当成能力提升。RSI 框架里，决定接受改动用一套题，衡量是否变好用另一套题，这是防止自我改进过拟合和作弊的基本做法。

</details>

---

**延伸阅读：** [Voyager 论文][voyager] · [Voyager 代码][voyager-code] · [Misevolution][misevolution] · [Awesome-Self-Evolving-Agents][awesome-evoagentx] · 上一课：[08 · Reflexion 与 RSI 定义](../08-reflexion-and-self-refine/README.md) · 下一课：[10 · ADAS 与 STOP](../10-adas-and-stop/README.md)

[voyager]: https://arxiv.org/abs/2305.16291
[voyager-code]: https://github.com/MineDojo/Voyager
[misevolution]: https://arxiv.org/abs/2509.26354
[awesome-evoagentx]: https://github.com/EvoAgentX/Awesome-Self-Evolving-Agents
