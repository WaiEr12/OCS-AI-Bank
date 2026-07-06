# 更新日志

## [v0.2.0] - 2026-07-07

### ✨ 新增功能

#### 智能科目分类系统
- **AI 自动识别科目**：题目搜索时自动识别所属学科（如"高等数学"、"大学英语"等）
- **科目规范化映射**：自动将别名映射到标准科目名（"高数" → "高等数学"）
- **20 个预设科目**：覆盖理工科、计算机、文科等常见学科
- **科目管理 API**：提供完整的 CRUD 接口
- **科目统计分析**：题量分布、识别准确率、命中率等统计

#### 预设科目列表
- 理工科：📐 高等数学、🔢 线性代数、📊 概率论与数理统计、⚛️ 大学物理
- 计算机：💻 计算机基础、🖥️ C语言程序设计、🗂️ 数据结构、🖲️ 操作系统、🌐 计算机网络、🗄️ 数据库原理
- 文科：🔤 大学英语、📖 思想道德与法治、📜 中国近现代史纲要、🎓 马克思主义基本原理、🚩 毛泽东思想
- 其他：💰 微观经济学、📈 宏观经济学、⚖️ 法律基础、🧪 大学化学、🧬 生物学基础

### 🔧 技术改进

#### 数据库
- 新增 `subjects` 表存储科目信息
- `questions` 表增加科目关联字段：
  - `subject_id`：标准科目ID
  - `ai_detected_subject`：AI原始识别的科目名
  - `subject_confidence`：科目识别置信度
- 增加科目相关索引优化查询性能

#### AI 集成
- AI prompt 增加科目识别要求
- 返回格式新增 `subject` 和 `subject_confidence` 字段
- 科目映射逻辑：精确匹配 → 别名匹配 → 关键词匹配

#### API 接口
- `GET /api/admin/subjects` - 获取所有科目（含统计）
- `POST /api/admin/subjects` - 创建新科目
- `PUT /api/admin/subjects/{id}` - 更新科目
- `DELETE /api/admin/subjects/{id}` - 删除科目
- `POST /api/admin/subjects/remap` - 批量重映射未分类题目
- `GET /api/admin/subjects/unmapped` - 获取未映射科目列表
- `GET /api/admin/stats/subjects` - 科目统计数据

### 📄 文档

- 新增 `docs/subjects_keywords.json` - 科目关键词配置（每个科目 10+ 关键词）
- 新增 `docs/SUBJECT_CLASSIFICATION_GUIDE.md` - 科目分类功能实施指南
- 新增 `app/db/migrate_subjects.py` - 数据库迁移脚本

### 🔄 升级指南

对于已有项目，请执行以下步骤：

1. **备份数据库**：
   ```powershell
   Copy-Item data\ocs_ai_bank.sqlite3 backups\ocs_ai_bank_backup_$(Get-Date -Format 'yyyyMMdd-HHmmss').sqlite3
   ```

2. **运行迁移脚本**：
   ```powershell
   python -m app.db.migrate_subjects
   ```

3. **重启服务**：
   ```powershell
   .\run.ps1
   ```

4. **（可选）重映射已有题目**：
   ```powershell
   curl -X POST http://127.0.0.1:8000/api/admin/subjects/remap
   ```

### ⚠️ 注意事项

- AI 识别科目会略微增加响应内容，但对成本影响很小
- 未映射的科目会显示在"未分类"中，可通过后台管理
- 置信度低于 0.6 的科目识别会自动归入"未分类"
- 置信度高于 0.85 的未知科目会自动创建新科目

---

## [v0.1.0] - 2026-06-28

### 🎉 初始版本

- OCS 搜题接口实现
- SQLite 本地题库缓存
- 支持 OpenAI Responses API
- 支持 Chat Completions API
- 支持 Ollama 本地模型
- 题目规范化和相似匹配
- Web 管理后台
- 题库导入导出功能
- AI 服务商配置管理
- 调用日志和统计
