# 推送科目分类功能到 GitHub

# 1. 添加所有新文件和修改
git add .

# 2. 查看将要提交的内容
git status

# 3. 提交
git commit -m "feat: 科目智能分类功能 v0.2.0

新增功能：
- AI 自动识别题目科目
- 科目规范化映射（别名、关键词匹配）
- 20 个预设科目（理工科、计算机、文科等）
- 完整的科目管理 API
- 数据库迁移脚本

新增文件：
- app/services/subject_mapper.py
- app/api/subjects.py
- app/db/migrate_subjects.py
- docs/subjects_keywords.json
- docs/SUBJECT_CLASSIFICATION_GUIDE.md
- docs/ACCEPTANCE_TEST.md
- docs/DELIVERY_SUMMARY.md
- CHANGELOG.md
- QUICK_ACCEPTANCE.md

技术改进：
- questions 表增加科目关联字段
- AI prompt 增加科目识别
- 三级匹配策略：精确匹配 → 别名 → 关键词"

# 4. 推送到 GitHub
git push origin master
