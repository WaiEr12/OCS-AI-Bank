# Git 推送命令 - 请在 PowerShell 中执行

# 1. 添加剩余的修改和新文件
git add .gitignore README.md PUSH_TO_GITHUB.md SECURITY_CHECK.md config/ai_providers.json.example

# 2. 提交所有更改
git commit -m "Initial commit: OCS AI Bank 本地题库系统

- 完整的 FastAPI 后端实现
- SQLite 本地缓存题库
- 支持多种 AI Provider (Responses/Chat Completions/Ollama)
- 原生 HTML/JS 管理后台
- 完整的题型支持（单选/多选/判断/填空/简答）
- 题目规范化和相似匹配
- AI 调用日志和统计
- 数据导入导出功能
- 完善的安全配置和 .gitignore"

# 3. 设置远程仓库
git remote add origin https://github.com/WaiEr12/OCS-AI-Bank.git

# 4. 查看远程仓库配置（确认）
git remote -v

# 5. 推送到 GitHub（默认分支 master）
git push -u origin master

# 如果远程仓库要求使用 main 分支，执行：
# git branch -M main
# git push -u origin main
