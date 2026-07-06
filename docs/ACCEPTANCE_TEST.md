# 科目智能分类功能 - 验收测试清单

## ✅ 功能验收

### 1. 文件完整性检查

- [ ] `app/services/subject_mapper.py` - 科目映射服务
- [ ] `app/api/subjects.py` - 科目管理 API
- [ ] `app/db/migrate_subjects.py` - 数据库迁移脚本
- [ ] `docs/subjects_keywords.json` - 科目关键词配置
- [ ] `docs/SUBJECT_CLASSIFICATION_GUIDE.md` - 实施指南
- [ ] `CHANGELOG.md` - 更新日志

### 2. 代码修改检查

- [ ] `app/services/ai_router.py` - AI prompt 已增加科目识别
- [ ] `app/services/models.py` - AiAnswer 增加科目字段
- [ ] `app/db/database.py` - save_question 增加科目参数
- [ ] `app/services/answer_service.py` - 传递科目参数
- [ ] `app/main.py` - 注册 subjects API 路由

### 3. 配置文件检查

- [ ] `docs/subjects_keywords.json` 包含 20 个科目
- [ ] 每个科目至少有 5 个别名
- [ ] 每个科目至少有 10 个关键词
- [ ] 所有 JSON 格式正确

---

## 🧪 功能测试

### 第一步：数据库迁移

```powershell
# 1. 备份数据库
Copy-Item data\ocs_ai_bank.sqlite3 backups\test_backup.sqlite3

# 2. 运行迁移
python -m app.db.migrate_subjects
```

**预期结果**：
- ✅ 输出 "开始迁移数据库..."
- ✅ 创建 subjects 表成功
- ✅ 插入 20 个科目成功
- ✅ 修改 questions 表成功
- ✅ 创建索引成功
- ✅ 输出 "✅ 数据库迁移完成！"

### 第二步：启动服务

```powershell
.\run.ps1
```

**预期结果**：
- ✅ 服务正常启动
- ✅ 没有导入错误
- ✅ API 文档可访问：http://127.0.0.1:8000/docs

### 第三步：测试科目 API

#### 测试 1：获取所有科目

```powershell
curl http://127.0.0.1:8000/api/admin/subjects
```

**预期结果**：
- ✅ 返回 20 个科目
- ✅ 每个科目包含：id, name, icon, color, aliases, keywords
- ✅ question_count 字段存在

#### 测试 2：获取单个科目

```powershell
curl http://127.0.0.1:8000/api/admin/subjects/1
```

**预期结果**：
- ✅ 返回科目详情
- ✅ aliases 是数组
- ✅ keywords 是数组

#### 测试 3：创建新科目

```powershell
curl -X POST http://127.0.0.1:8000/api/admin/subjects `
  -H "Content-Type: application/json" `
  -d '{
    "name": "测试科目",
    "aliases": ["测试"],
    "keywords": ["关键词1", "关键词2"],
    "color": "#FF0000",
    "icon": "📝"
  }'
```

**预期结果**：
- ✅ 返回新科目 ID
- ✅ msg: "科目创建成功"

#### 测试 4：更新科目

```powershell
curl -X PUT http://127.0.0.1:8000/api/admin/subjects/21 `
  -H "Content-Type: application/json" `
  -d '{"name": "测试科目修改版"}'
```

**预期结果**：
- ✅ msg: "科目更新成功"

#### 测试 5：科目统计

```powershell
curl http://127.0.0.1:8000/api/admin/stats/subjects
```

**预期结果**：
- ✅ 返回 distribution 数组
- ✅ 返回 recognition 数组

### 第四步：测试 AI 科目识别

#### 测试 1：搜索高数题目

通过 OCS 或直接调用 API：

```powershell
curl -X POST http://127.0.0.1:8000/api/ocs/search `
  -H "Content-Type: application/json" `
  -d '{
    "title": "求函数 f(x) = x^2 的导数",
    "type": "single_choice",
    "options": ["A. 2x", "B. x^2", "C. 2", "D. x"]
  }'
```

**预期结果**：
- ✅ 返回答案
- ✅ 后台数据库中该题目 subject_id 应该指向"高等数学"（ID=1）
- ✅ ai_detected_subject 应该包含"数学"相关字样
- ✅ subject_confidence > 0.6

#### 测试 2：搜索英语题目

```powershell
curl -X POST http://127.0.0.1:8000/api/ocs/search `
  -H "Content-Type: application/json" `
  -d '{
    "title": "Choose the correct grammar form: She ___ to school every day.",
    "type": "single_choice",
    "options": ["A. go", "B. goes", "C. going", "D. gone"]
  }'
```

**预期结果**：
- ✅ 返回答案
- ✅ subject_id 应该指向"大学英语"（ID=4）

#### 测试 3：搜索计算机题目

```powershell
curl -X POST http://127.0.0.1:8000/api/ocs/search `
  -H "Content-Type: application/json" `
  -d '{
    "title": "以下哪个不是操作系统的功能？",
    "type": "single_choice",
    "options": ["A. 进程管理", "B. 内存管理", "C. 文件管理", "D. 硬件设计"]
  }'
```

**预期结果**：
- ✅ 返回答案
- ✅ subject_id 应该指向"操作系统"或相关计算机科目

### 第五步：测试科目映射

#### 测试 1：查看未映射科目

```powershell
curl http://127.0.0.1:8000/api/admin/subjects/unmapped
```

**预期结果**：
- ✅ 返回未映射的 AI 识别科目列表
- ✅ 包含 count 和 avg_confidence

#### 测试 2：批量重映射

```powershell
curl -X POST http://127.0.0.1:8000/api/admin/subjects/remap
```

**预期结果**：
- ✅ msg: "重新映射了 X 道题目"
- ✅ count 字段显示重映射数量

### 第六步：数据库完整性检查

```sql
-- 在 SQLite 中执行
SELECT * FROM subjects LIMIT 5;
SELECT * FROM questions WHERE subject_id IS NOT NULL LIMIT 5;
SELECT COUNT(*) FROM subjects;
```

**预期结果**：
- ✅ subjects 表有 20+ 行
- ✅ questions 表的 subject_id, ai_detected_subject, subject_confidence 字段存在
- ✅ 有题目的 subject_id 不为 NULL

---

## 🔍 边界情况测试

### 测试 1：AI 识别失败
- 搜索一道无法识别科目的题目
- **预期**：subject_id 为 NULL，归入"未分类"

### 测试 2：别名匹配
- 手动在数据库插入 ai_detected_subject = "高数" 的题目
- 运行重映射
- **预期**：该题目 subject_id 映射到"高等数学"

### 测试 3：删除科目
- 删除一个科目
- **预期**：该科目的题目 subject_id 变为 NULL

### 测试 4：关键词匹配
- 题目标题包含"矩阵"、"行列式"
- **预期**：应该匹配到"线性代数"

---

## 📊 验收标准

### 必须通过（P0）
- [x] 所有新增文件都已创建
- [x] 数据库迁移成功运行
- [x] 服务正常启动，无报错
- [x] 科目 API 全部可用
- [x] AI 能识别并返回科目信息
- [x] 科目映射逻辑正常工作

### 应该通过（P1）
- [ ] 至少 3 个不同科目的题目测试通过
- [ ] 别名映射测试通过
- [ ] 批量重映射功能正常
- [ ] 科目统计数据正确

### 可选通过（P2）
- [ ] 所有 20 个预设科目都能正确识别
- [ ] 关键词匹配准确率 > 80%
- [ ] 未映射科目列表功能正常

---

## 🐛 已知问题

请在测试过程中记录发现的问题：

1. 
2. 
3. 

---

## ✅ 验收结论

- [ ] **通过** - 所有 P0 和 P1 测试通过，可以推送到 GitHub
- [ ] **有条件通过** - P0 测试通过，P1 部分通过，记录问题后可推送
- [ ] **不通过** - P0 测试未通过，需要修复后重新验收

---

**验收人**：___________  
**验收日期**：___________  
**备注**：___________
