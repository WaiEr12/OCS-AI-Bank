# OCS AI Bank

本项目是一个本地运行的 OCS 网课助手 AI 题库服务。

## ⚠️ 安全提示

- **不要将 `.env` 文件推送到 Git**（已在 .gitignore 中配置）
- **不要将 `config/ai_providers.json` 推送到 Git**（已在 .gitignore 中配置）
- **不要泄露你的 API Key**
- 首次使用请复制 `.env.example` 为 `.env` 并修改配置
- 首次使用请复制 `config/ai_providers.json.example` 为 `config/ai_providers.json` 并配置

## 功能

- ✅ OCS 搜题接口：`POST/GET /api/ocs/search`
- ✅ SQLite 本地缓存题库（自动迁移初始化 + 语序与选项敏感的相似题匹配）
- ✅ OpenAI Responses / Chat Completions / Ollama Chat 兼容调用，支持多服务商自动故障切换（Failover）
- ✅ **智能科目分类**：AI 自动识别 + 别名/关键词兜底归类
- ✅ 管理后台：`http://127.0.0.1:8000/admin`（支持分页、按科目/状态筛选、批量操作、令牌鉴权与调用报错诊断）
- ✅ 科目管理：查看、编辑、统计、直达题目列表与批量智能归类
- ✅ OCS 题库配置：`docs/ocs-answerer-config.json`

### 🎯 科目分类功能（新增）

系统会自动识别题目所属科目并规范化分类，预设 20 个常见科目：

**理工科**：高等数学、线性代数、概率论、大学物理  
**计算机**：计算机基础、C语言、数据结构、操作系统、计算机网络、数据库  
**文科**：大学英语、思修、近代史、马原、毛概  
**其他**：微观经济学、宏观经济学、法律基础、大学化学、生物学

详见：[科目分类实施指南](docs/SUBJECT_CLASSIFICATION_GUIDE.md)

## 快速开始

1. 安装依赖：

```powershell
python -m pip install -r requirements.txt
```

2. 复制配置：

```powershell
Copy-Item .env.example .env
```

3. 编辑 `.env`，填入你的 API Key。

如果使用 Responses API，保持：

```text
AI_WIRE_API=responses
AI_BASE_URL=https://bmai.kun8.vip/v1
```

如果使用 Chat Completions 兼容 API，改成：

```text
AI_WIRE_API=chat_completions
AI_BASE_URL=https://你的接口地址/v1
```

4. 启动服务：

```powershell
.\run.ps1
```

5. **(可选) 启用科目分类功能**：

如果是首次使用或升级版本，运行数据库迁移：

```powershell
python -m app.db.migrate_subjects
```

这会创建科目表并导入 20 个预设科目。

6. 打开后台：

```text
http://127.0.0.1:8000/admin
```

## OCS 接入

将 `docs/ocs-answerer-config.json` 中的配置复制到 OCS 网课助手的题库配置里。

## 备份

题库数据默认保存在：

```text
data/ocs_ai_bank.sqlite3
```

手动备份：

```powershell
.\backup.ps1
```

后台支持 JSON/CSV 导出，也支持 JSON 导入。

## AI 服务商

后台点击 `AI配置` 可以管理多个 AI 服务商。保存并启用后，项目会同步更新 `.env`，并让后续请求立即使用新的配置。

Ollama 本地模型可以使用后台的 `Ollama预设`：

```text
API 类型：Ollama Chat
Base URL：http://localhost:11434/api/chat
API Key：ollama
模型：qwen3.5:9b
超时秒数：180
```

服务商列表保存在：

```text
config/ai_providers.json
```
