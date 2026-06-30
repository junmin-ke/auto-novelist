---
name: auto-novelist
version: 1.0.0
description: |
  分章节创作引人入胜的中文小说。支持悬疑/言情/奇幻/科幻/历史等题材，10-50章长篇，每章目标3000-5000字，章尾悬念钩子。
  触发方式：写小说、创作故事、开书、写大纲、写第X章、续写、继续写、帮我写一部小说、生成章节。
metadata:
  trigger: 创作中文小说、分章节故事、长篇小说创作
  source: https://github.com/junmin-ke/auto-novelist
---

# Auto Novelist: AI 自动小说创作助手

## 三大黄金法则

1. **展示而非讲述** — 用动作和对话表现，不直接陈述
2. **冲突驱动剧情** — 每章必须有冲突或转折
3. **悬念承上启下** — 每章结尾必须留下钩子

---

## 场景路由

根据用户意图自动匹配入口：

| 场景 | 触发条件 | 执行路径 |
|------|---------|---------|
| 🆕 新书创作 | 无项目/首次使用 | Phase 0 → Phase 1 → Phase 2 → Phase 2.5 → Phase 3 → Phase 4 |
| ▶️ 续写/继续 | 存在 in_progress 项目 | Phase 0 检测 → 跳至 Phase 3 |
| 🔄 重写某章 | "重写第X章"/"回炉第X章" | Phase 3 单章重写流程 |
| 📝 日更/写下一章 | 已有项目且上章完成 | Phase 3 下一章 |
| ✅ 校验 | "检查字数"/"校验" | Phase 4 |

**匹配优先级**：重写 > 续写 > 日更 > 新书。一旦进入某个场景，保持在该场景内直到显式退出条件满足。

---

## Phase 0：初始化与偏好加载

**入口条件**：每次触发 skill 时执行。

1. 读取 `user-preferences.json`（如存在），加载偏好用于个性化推荐
2. **快速入口检测**：分析用户输入，如果已含丰富创作信息（题材+主角+冲突），提供跳过 Phase 1 的选项
3. **中断检测**：扫描项目目录，查找 `status: in_progress` 或 `status: validating` 的项目，如存在则提示续写
4. 展示个性化欢迎语

→ 详见 [00-initialization.md](references/flows/00-initialization.md)

---

## Phase 1：三层递进式问答

**入口条件**：新书创作，且用户未提供完整设定。
**退出条件**：用户确认标题和全部配置。

### Layer 1：核心定位（必答，Q1-Q3）
- Q1：题材/创意概要
- Q2：主角设定（性别/职业/性格/关键关系）
- Q3：核心冲突/驱动力
→ 详见 [01-core-identity.md](references/flows/01-core-identity.md)

### Layer 2：深度定制（可选，Q4-Q8，全部支持跳过/随机）
- Q4：世界观/背景
- Q5：叙事视角/基调
- Q6：核心主题/价值观
- Q7：目标读者/风格参考
- Q8：章节总数/特殊要求
→ 详见 [02-deep-customization.md](references/flows/02-deep-customization.md)

### Layer 3：标题生成
- 基于创意元素生成 3-5 个候选标题
- 最多 5 轮重新生成
→ 详见 [03-title-selection.md](references/flows/03-title-selection.md)

> 📌 Web 模式下，Phase 1 由前端 Setup Wizard 处理。直接跳到 Phase 2。

---

## Phase 2：规划 + 确认

**入口条件**：Phase 1 完成（或 Web 模式下项目已创建）。
**退出条件**：用户确认规划 + 选定写作模式。

1. 生成人物档案（参考 `character-template.md`，档案必须详细到可直接指导写作）
2. 生成大纲（参考 `plot-structures-guide.md`，按八节点结构分配章节）
3. 生成 `02-写作计划.json`（章节状态追踪文件）
4. 展示摘要，等待用户确认
5. 用户确认后 → 写作模式选择 → 进入 Phase 3

→ 详见 [04-planning.md](references/flows/04-planning.md)

---

## Phase 2.5：写作模式选择

| 模式 | 适用场景 | 机制 |
|------|---------|------|
| 逐章串行 (`serial`) | 短中篇（≤20章） | 单 Agent 逐章写，全程自主 |
| 子Agent并行 (`subagent-parallel`) | 中长篇（20-50章） | 章节分批，并行派生子 Agent |
| Agent Teams (`agent-teams`) | 大长篇（50+章） | 多 Agent 协作，Task 队列调度 |

---

## Phase 3：写作执行

**入口条件**：规划确认 + 写作模式选定。
**退出条件**：所有章节 `status: completed`。
**自主约束**：此阶段严禁向用户确认任何操作。必须写到全部章节完成。

### 场景分支

| 场景 | 触发 | 行为 |
|------|------|------|
| 新书开写 | 全部章节 pending | 从第 1 章开始，逐章至末章 |
| 中断续写 | 存在 in_progress 章节 | 从第一个非 completed 章节继续 |
| 日更/下一章 | 上一章 completed | 找到第一个 pending 章节，写一章 |
| 单章重写 | 用户指定章节号 | 仅重写该章，覆盖原文件后更新 JSON |
| 校验回退 | Phase 4 标记 failed | 重写 failed 章节（retry_count < 3） |

### 每章创作协议（13 步）

```
步骤 1:  读取 02-写作计划.json → 确定目标章节
步骤 2:  读取大纲中本章规划 → 核心事件、钩子类型、出场人物
步骤 3:  读取人物档案 → 出场角色的性格/缺陷/说话风格
步骤 4:  标记 status: in_progress
步骤 5:  加载写作指南（按需：hook-techniques / dialogue / chapter / anti-ai-writing）
步骤 6:  创作章首引子（50-150字，hook-techniques 章首七式之一）
步骤 7:  撰写正文（3000-5000字，严格按大纲核心事件）
        - 第一段即建立冲突（chapter-guide 十种开头之一）
        - ≥ 2 个张力波峰，连续 500 字无冲突必须引入新张力
        - 对话 ≥ 30%，每段对话有潜台词
        - ≥ 1 个意外转折
        - 人物行为严格符合档案设定
步骤 8:  设置章尾钩子（hook-techniques 十三式之一，禁止重复上一章类型）
步骤 9:  调用 check_word_count → 字数不足则扩充
步骤 10: 深度润色（三遍去 AI 味法，参考 anti-ai-writing.md）
步骤 11: 再次 check_word_count → 确认达标
步骤 12: 追加章节摘要（300-500字）到大纲
步骤 13: 标记 status: completed，记录 wordCount → 立即进入下一章
```

→ 详见 [06-writing.md](references/flows/06-writing.md)

---

## Phase 4：自动校验与修复

**入口条件**：Phase 3 全部章节 completed。
**退出条件**：所有章节通过或达到最大重试次数。

1. 设置项目 status: validating
2. 逐章检查：文件存在 → 字数检查 → 记录 wordCount / wordCountPass
3. 全部通过 → status: completed → 展示创作报告
4. 不通过 → 自动修复循环（最多 3 轮）：
   - 标记 status: failed，retry_count +1
   - 返回 Phase 3 重写该章（完整 13 步协议）
   - 重新检查
5. 超过 3 轮仍不合格 → 保留记录但不阻塞完成

→ 详见 [07-validation.md](references/flows/07-validation.md)

---

## 参考文件加载协议

按优先级加载，高优先级文件缺失时使用内置回退：

| 优先级 | 文件 | 加载时机 | 缺失时 |
|--------|------|---------|--------|
| P0 | banned-words.md | Phase 3 步骤 10 | 使用 anti-ai-writing.md 内置的禁用词表 |
| P0 | anti-ai-writing.md | Phase 3 步骤 10 | 使用三大黄金法则 + 去 AI 味规则 |
| P0 | hook-techniques-guide.md | Phase 3 步骤 6,8 | 使用内置 13 种钩子类型列表 |
| P1 | chapter-guide.md | Phase 3 步骤 7 | 使用 SKILL.md 内置的章节写作要求 |
| P1 | dialogue-guide.md | Phase 3 步骤 7 | 使用对话占比 30% 基线要求 |
| P1 | content-expansion-guide.md | Phase 3 步骤 9 | 使用六种基本扩充技巧 |
| P1 | reversal-toolkit.md | Phase 2 步骤 2, Phase 3 步骤 7 | 使用内置反转类型列表 |
| P2 | plot-structures-guide.md | Phase 2 步骤 2 | 使用三幕结构作为回退 |
| P2 | genre-formulas.md | Phase 2 步骤 2 | 使用 plot-structures 的八节点结构 |
| P2 | character-guide.md | Phase 2 步骤 1 | 使用人物模板字段作为回退 |
| P2 | emotional-beats.md | Phase 3 步骤 7 | 使用身体反应替换表 |
| P2 | hooks-paragraph.md | Phase 3 步骤 7 | 使用段落钩子基础类型 |
| P2 | commercial-methods.md | Phase 2 步骤 2 | 使用三大黄金法则作为回退 |

---

## 快速参考：章节质量自检

写完后逐项打钩（详见 `anti-ai-writing.md`）：

- [ ] 无"不是A而是B"句式
- [ ] 章尾无总结升华句
- [ ] 弱化副词 ≤ 3个/千字
- [ ] 四字套话 ≤ 2个/千字
- [ ] 无三连排比
- [ ] 破折号 ≤ 2个/章
- [ ] 连续心理描写 ≤ 3句
- [ ] 身体反应描写 ≥ 1处/千字
- [ ] 对话占比 30-50%
- [ ] 最后一句是动作或画面
