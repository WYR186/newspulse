# 推送和邮件功能实现指南

## 📋 快速开始

本指南包含两个 P0 优先级功能的完整实现：
1. **真实推送渠道** (Telegram/Discord/Pushover)
2. **邮件投递** (SMTP/AWS SES)

---

## 🚀 选项 A：Telegram 推送（推荐，免费）

### 第 1 步：获取 Bot Token

```bash
# 1. 打开 Telegram
# 2. 找 @BotFather 机器人
# 3. 发送 /start
# 4. 发送 /newbot
# 5. 按提示创建，获得 Token
# 示例: 1234567890:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij
```

### 第 2 步：获取 Chat ID

```bash
# 方式 1: 发送消息给你的 Bot，然后访问
curl https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates

# 找到返回的 "chat" -> "id" 就是你的 Chat ID
# 示例: 123456789
```

### 第 3 步：配置环境变量

创建或编辑 `.env`：

```bash
TELEGRAM_BOT_TOKEN=1234567890:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij
TELEGRAM_CHAT_ID=123456789
```

### 第 4 步：重建并测试

```bash
cd /Users/ipanda/Library/CloudStorage/OneDrive-Personal/VSCode/newspulse-local

# 重建容器
docker compose build --no-cache worker api
docker compose up -d

# 等待 30 秒并触发采集
sleep 30
curl -X POST http://localhost:8080/api/trigger/ingest

# 查看日志
docker compose logs worker | grep -i telegram
```

**预期结果**：在 Telegram 中收到推送消息 🔔

---

## 🎮 选项 B：Discord Webhook（免费，适合团队）

### 第 1 步：创建 Discord Channel

```bash
# 1. 创建 Discord Server（或用现有的）
# 2. 创建一个 Channel，如 #alerts
```

### 第 2 步：获取 Webhook URL

```bash
# 1. 右键点击 Channel → Edit Channel
# 2. Integrations → Webhooks → New Webhook
# 3. 复制 Webhook URL
# 示例: https://discord.com/api/webhooks/123456789/ABCDEFGHijklmnop
```

### 第 3 步：配置

```bash
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/123456789/ABCDEFGHijklmnop
```

### 第 4 步：测试

```bash
docker compose down
docker compose up -d
curl -X POST http://localhost:8080/api/trigger/ingest
```

**预期结果**：Discord 频道收到彩色 embed 消息

---

## 📧 选项 C：邮件投递

### 方式 1：Gmail SMTP（简单）

#### 设置步骤

```bash
# 1. 访问 https://myaccount.google.com/apppasswords
# 2. 生成"应用专用密码"（为 Google 帐户的应用专用密码）
# 3. 保存 16 位密码

# .env 配置
EMAIL_BACKEND=smtp
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-16-digit-password
FROM_EMAIL=your-email@gmail.com
USER_EMAIL=recipient@example.com
```

#### 测试

```bash
docker compose up -d
curl -X POST http://localhost:8080/api/trigger/ingest

# 查看日志
docker compose logs worker | grep -i email
```

### 方式 2：AWS SES（专业）

#### 设置步骤

```bash
# 1. 创建 AWS 账户（aws.amazon.com）
# 2. 进入 SES 服务
# 3. 验证发件人邮箱
# 4. 创建 SMTP 凭证或使用 IAM 密钥

# .env 配置
EMAIL_BACKEND=ses
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=wJal...
AWS_SES_FROM_EMAIL=noreply@yourdomain.com
USER_EMAIL=recipient@example.com
```

---

## ✅ 验证所有功能

### 查看推送日志

```bash
docker compose logs worker -f | grep -E "(Push|Email|Telegram|Discord)"
```

### 查看发送历史

```bash
docker compose exec -T db psql -U admin -d newspulse -c \
  "SELECT * FROM send_history ORDER BY created_at DESC LIMIT 10;"
```

### 查看通知记录

```bash
docker compose exec -T db psql -U admin -d newspulse -c \
  "SELECT notification_id, title, reason FROM notifications ORDER BY created_at DESC LIMIT 5;"
```

---

## 🔧 故障排除

### Telegram 推送不工作

```bash
# 检查 Token 和 Chat ID
echo $TELEGRAM_BOT_TOKEN
echo $TELEGRAM_CHAT_ID

# 测试连接
curl https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/getMe

# 查看日志
docker compose logs worker | grep -i "telegram"
```

### 邮件无法发送

```bash
# 检查环境变量
docker compose exec worker env | grep -i smtp

# 查看详细错误
docker compose logs worker -f | grep -i "error"

# 验证 SMTP 凭证
telnet smtp.gmail.com 587
```

### 消息未出现在数据库

```bash
# 检查 send_history 表
docker compose exec -T db psql -U admin -d newspulse -c \
  "SELECT channel, COUNT(*) FROM send_history GROUP BY channel;"

# 查看采集任务状态
docker compose exec -T db psql -U admin -d newspulse -c \
  "SELECT run_id, status FROM runs ORDER BY run_id DESC LIMIT 3;"
```

---

## 📊 性能和成本考虑

| 方案 | 成本 | 延迟 | 可靠性 | 推荐用途 |
|-----|------|------|--------|---------|
| **Telegram** | 免费 | <500ms | 高 | 个人/小团队 |
| **Discord** | 免费 | <1s | 高 | 团队协作 |
| **Pushover** | $5/月 | <100ms | 很高 | 关键告警 |
| **Gmail** | 免费 | 1-5s | 中 | 日报投递 |
| **AWS SES** | $0.1/1000 | <1s | 很高 | 大规模投递 |

---

## 🎯 完整场景测试

```bash
# 1. 确保所有配置已设置
cat .env | grep -E "(TELEGRAM|DISCORD|PUSHOVER|EMAIL)"

# 2. 重建容器
docker compose build --no-cache
docker compose down
docker compose up -d

# 3. 等待初始化
sleep 10

# 4. 触发采集
curl -X POST http://localhost:8080/api/trigger/ingest

# 5. 实时监控日志
docker compose logs -f worker | grep -E "(Push|Email|Send|Telegram|Discord)"

# 6. 检查数据库
docker compose exec -T db psql -U admin -d newspulse -c \
  "SELECT user_id, channel, COUNT(*) FROM send_history GROUP BY user_id, channel;"
```

---

## 💡 生产部署建议

1. **使用密钥管理服务** - AWS Secrets Manager / HashiCorp Vault
2. **监控告警** - 设置发送失败告警
3. **重试机制** - 已在代码中实现（使用 RQ retry）
4. **日志聚合** - 使用 ELK/Splunk 追踪投递
5. **速率限制** - Telegram/Discord 有内置限制，已处理
6. **备用渠道** - 配置多个推送渠道降低风险

---

## 📞 常见问题

**Q: 能同时使用多个推送渠道吗？**  
A: 可以！修改 `prefs` 中的 `push_channel` 支持多个

**Q: 日报什么时候发送？**  
A: 每天当地时间 20:00（可在代码中配置）

**Q: 邮件被过滤了怎么办？**  
A: 添加白名单或使用企业邮箱（SES）

**Q: 支持群组邮件吗？**  
A: 支持，配置多个收件人即可

---

现在就试试吧！🚀
