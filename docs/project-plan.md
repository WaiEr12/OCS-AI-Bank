# OCS AI Bank 项目规划

## 目标

构建一个本地运行的 OCS 网课助手 AI 题库系统。OCS 将题目发送到本地接口，本地服务优先查询 SQLite 缓存；缓存未命中时调用第三方 OpenAI Responses 兼容 API，并将答案写入本地题库。

## 技术栈

- 后端：Python + FastAPI
- 数据库：SQLite
- AI：OpenAI Responses 兼容接口
- 兼容扩展：OpenAI Chat Completions 兼容接口
- 管理后台：原生 HTML/CSS/JavaScript
- 本地地址：`http://127.0.0.1:8000`

## 第一阶段范围

- OCS 搜题接口：`POST /api/ocs/search`
- SQLite 缓存
- Responses API provider
- Chat Completions provider
- 全题型基础答案格式化
- 本地管理后台
- OCS 题库配置文件

## 后续增强

- 多 provider 失败切换
- 相似题匹配
- 批量导入题库
- API 调用日志和耗时统计
- 答案复核模型
- 更完整的后台权限和配置管理
