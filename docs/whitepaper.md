# NewsPulse Agent 白皮书 v0.2（AI Agent 版）

**项目代号**：NewsPulse Agent（可改名）

**定位**：可多人使用的"新闻情报 Agent"，自动采集全球新闻，事件级聚合去重，按用户策略进行重要性判断与多语言结构化总结，通过邮件与推送发送，并在网页归档展示；对争议事件可扩展"观点光谱/立场坐标轴"。

**核心交互**：用户用自然语言配置关注主题与通知偏好，Agent 自动执行。

---

## 1. 摘要（Executive Summary）

NewsPulse Agent 是一个面向个人与小团队的新闻情报系统。系统以"事件（Event）"为第一对象，持续采集多来源新闻，将重复报道聚合为事件簇，按重要性与用户偏好排序，生成结构化摘要（标题/概要/时间/链接），并通过邮件日报与手机推送提供低噪声、可控频率的信息提醒。系统支持多语言输出（中文/英文/自动），并提供可插拔模块扩展到争议事件观点光谱。

关键词（中英）：

- AI Agent（智能体）
- 事件聚合 Event Clustering
- 策略引擎 Policy Engine

---

## 2. 背景与动机

### 2.1 痛点

- 重复报道多（同一事件多家媒体重复）
- 用户关注点差异大（宏观、科技、行业、公司）
- 推送扰民（没有 cap/静默时段/幂等）
- 争议事件难以快速把握不同立场分布

### 2.2 目标

- "少而准"：事件级聚合，减少冗余
- "可控"：策略驱动推送，避免打扰
- "可解释"：给出为什么推送/为什么上榜
- "可扩展"：从日报/突发到观点光谱逐步演进

---

## 3. 范围（Scope）

### 3.1 MVP（Phase 1）

- 用户自然语言配置 → 结构化偏好配置（Preferences）
- RSS + 聚合源采集（GDELT/其他）【待定：源清单】
- 去重 + 事件聚类
- 重要性评分与排序
- 结构化摘要（固定 schema）
- Daily Digest 邮件（定时）
- Breaking Alerts 推送（受 cap 与静默时段控制）
- 网页归档（JSON 驱动的 Dashboard）

### 3.2 Phase 2

- 多源确认推送（>=N sources）可配
- 摘要缓存与增量更新
- 更强的过滤与搜索（tag/section/time）

### 3.3 Phase 3（差异化）

- 争议事件观点光谱/立场坐标轴【待定：轴定义与呈现】
- 团队 workspace 与共享订阅【待定】
- 付费/配额/计费【待定】

---

## 4. Agent 定义：角色、能力与边界

### 4.1 Agent 角色

- **News Curator Agent（新闻策展）**：聚合与编排
- **Summarizer Agent（摘要生成）**：多语言结构化摘要
- **Alert Agent（告警执行）**：策略判断、推送与邮件
- **(Optional) Controversy Agent（争议分析）**：观点光谱模块

### 4.2 Agent 能力清单

- 自然语言偏好解析（NL → Preferences）
- 新闻采集与清洗
- 事件聚类
- 重要性评分
- 结构化输出与多端渲染
- 频控、静默时段、幂等
- 可观测性（metrics/logs/traces）

### 4.3 边界（Guardrails）

- 默认不存全文，仅存摘要与链接，降低版权风险【待定：是否允许存少量片段】
- 输出必须可追溯到来源链接
- 对不确定事实不"编造"，优先表述为"报道显示/来源称"【待定：输出规范强度】

关键词（中英）：

- 护栏 Guardrails
- 可追溯 Traceability
- 幂等 Idempotency

---

## 5. 用户偏好系统（Preferences System）

### 5.1 偏好项（可配置）

- sections：macro / tech（默认都开）
- language_mode：zh / en / auto（用户可选）
- keywords：按分栏或全局关键词
- alert_daily_cap：默认 3
- trigger_mode：keyword 命中 或 multi-source 确认（默认 keyword）
- min_sources：默认 3（仅 multi-source 模式生效）
- quiet_hours：静默时段（按用户时区）
- delivery：email + push 均可开关
- digest_time：日报发送时间（本地时区）
- sources_allowlist/blocklist【待定】

### 5.2 自然语言配置解析（NL → Preferences）

- 用户输入自然语言主题
- Agent 将其映射为关键词、分类、负关键词、权重与阈值【待定：规则模板】

---

## 6. 数据标准（Schemas）

### 6.1 RawArticle（采集后的标准条目）

```json
{
  "article_id": "art_xxx",
  "title": "...",
  "url": "...",
  "published_time_utc": "...",
  "source": "Reuters",
  "language": "en",
  "snippet": "optional",
  "section_hint": "macro|tech|unknown"
}
```

### 6.2 Event（事件簇）

```json
{
  "event_id": "evt_xxx",
  "representative_title": "...",
  "cluster_members": ["art_1","art_2"],
  "source_set": ["Reuters","AP"],
  "first_seen_utc": "...",
  "last_seen_utc": "...",
  "importance_score": 0.0,
  "tags": ["semiconductor","sanctions"],
  "canonical_url": "..."
}
```

### 6.3 UserFacingItem（用户看到的固定格式）

```json
{
  "event_id": "evt_xxx",
  "section": "macro|tech",
  "title": "...",
  "summary": "...",
  "time_local": "YYYY-MM-DD HH:mm TZ",
  "url": "...",
  "source": "Representative source",
  "language": "zh|en"
}
```

关键词（中英）：

- 数据契约 Schema Contract
- 事件簇 Event Cluster

---

## 7. Agent 工作流（Agent Workflow）

### 7.1 Pipeline A：Breaking Lane（突发推送）

频率：每 5–10 分钟【待定】

步骤：

1. 拉取增量新闻（按 source/关键词/热点）
2. 标准化 RawArticle
3. Dedup：URL 规范化 + hash
4. Cluster：embedding 相似度聚类
5. Score：重要性评分（signals）
6. Policy：cap / quiet hours / idempotency / trigger_mode
7. Push：渲染短消息并推送
8. Record：写入 send_history

### 7.2 Pipeline B：Daily Digest Lane（日报）

频率：每天固定时间

步骤：

1. 拉取过去 24h 事件
2. 排序：按 section + score
3. Summarize：生成每事件结构化摘要（对应用户语言）
4. Compose：邮件模板（macro/tech 分栏）
5. Send：邮件投递
6. Archive：写入 daily.json 给网页

---

## 8. 关键算法模块

### 8.1 Dedup（去重）

- canonical_url 规则：去 UTM、重定向解码、统一 query 参数【待定：实现细节】
- dedup_key：sha256(canonical_url)

### 8.2 Clustering（聚类）

- embedding：对 title + snippet 向量化【待定：embedding 模型选型】
- 相似度阈值：cosine > T 归为同事件【待定：T】
- 事件簇更新：新增 member，更新 source_set、last_seen

### 8.3 Importance Scoring（重要性评分）

signals：

- source_count
- velocity（近 1h/3h 增速）
- source_weight（权威权重表）【待定】
- keyword_match（用户偏好）
- freshness decay

输出：

- score ∈ [0,1] 或任意范围【待定】

---

## 9. LLM 使用策略（Summarization & Classification）

### 9.1 摘要提示模板（结构化）

输出固定字段：title/summary/time/url（必要） + section/source（建议）

- 要求摘要引用事件事实，不扩展臆测
- 若信息不足，summary 允许"信息仍在发展/报道有限"【待定：规范】

### 9.2 多语言

- 仅生成用户选择语言（节约成本）
- auto：中文为主+保留关键词英文术语

### 9.3 缓存与复用

- key = (event_id, language)
- cluster 变化显著时更新摘要【待定：更新阈值】

关键词（中英）：

- 摘要 Summarization
- 提示模板 Prompt Template
- 缓存 Caching

---

## 10. 告警策略引擎（Policy Engine）

输入：candidate_event, user_preferences, send_history

输出：SEND / SKIP + reason_code

规则（MVP）：

- daily_cap：超过则 SKIP
- quiet_hours：静默时段 SKIP
- idempotency：已推送过同 event_id 则 SKIP（或 cooldown）【待定】
- trigger_mode：
    - keyword：命中关键词即可候选
    - multisource：source_count >= min_sources 才候选

---

## 11. 系统架构（容器化多服务）

### 11.1 服务拆分（建议 4 服务）

1. API Service（FastAPI 或 Node TS）【待定：主栈，建议 Node TS】
2. Ingestion Service（Python）
3. Processing Service（Python）
4. Delivery Service（Node/Python 均可）【待定】

### 11.2 基础设施

- Postgres：用户、偏好、事件、发送历史
- Redis：队列、缓存、限流
- Object Storage：daily.json 与归档
- Observability：OTel + metrics + logs

### 11.3 部署

- docker-compose：本地与开发
- ECS/Fargate 或 K8s：生产【待定】

关键词（中英）：

- 容器化 Containerization
- 编排 Orchestration
- 基础设施即代码 IaC

---

## 12. 数据库设计（占位，后续细化）

表（建议）：

- users
- preferences
- sources
- raw_articles
- events
- event_members
- summaries（event_id + language）
- send_history（user_id + event_id + channel + timestamp）
- cost_usage（tokens/cost）【待定】

---

## 13. 可观测性与可靠性

### 13.1 Metrics

- ingest_success/fail
- new_events_per_hour
- dedup_rate
- alert_sent/blocked（按 reason_code）
- LLM tokens/cost
- delivery success rate

### 13.2 Reliability

- 重试 + backoff
- DLQ【待定】
- 幂等写入与去重推送

---

## 14. 安全与隐私

- JWT/OAuth2【待定】
- 用户邮箱与 push 标识加密存储【待定】
- 数据保留策略【待定】

---

## 15. 成本模型（粗估，待细化）

- LLM tokens
- 计算（容器实例）
- 存储（DB + 归档）
- 邮件服务（SES/SendGrid）
- 推送（Telegram 免费 / Pushover 一次性）

【待定】配额与付费模式

---

## 16. 争议事件观点光谱（扩展模块，占位）

- controversial 判定规则【待定】
- stance detection + opinion clustering【待定】
- 输出：轴语义（1D/2D）【待定】
- 展示：网页上的坐标轴/分布图【待定】

---

## 17. 里程碑（Roadmap）

- P0：单用户日报邮件 + 网页归档
- P1：突发推送 + policy engine（cap/quiet）
- P2：多用户 + 配置 UI
- P3：多源确认 + 可解释评分
- P4：观点光谱模块

---

## 18. TBD 清单（明确待定项）

- 新闻源清单与权威权重表
- embedding 模型选型与聚类阈值
- 重要性评分公式与阈值
- 是否抓全文与版权策略
- OAuth2/RBAC 是否必须
- 推送渠道最终选型（Telegram/Pushover/FCM）
- 观点光谱坐标轴语义与实现

---

## 后续工程文档（规划）

本白皮书可进一步细化为：

1. **docs/architecture.md**：服务边界 + 时序图文字版
2. **docs/api_contract.md**：每个服务的 REST/Queue message schema
3. **docs/db_schema.sql**：Postgres 表结构草案
