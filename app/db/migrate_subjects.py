"""
科目分类功能数据库迁移脚本

运行方式：
python -m app.db.migrate_subjects
"""
import json
import sqlite3
from pathlib import Path


def migrate():
    db_path = Path("data/ocs_ai_bank.sqlite3")
    if not db_path.exists():
        print("数据库文件不存在，请先运行主程序初始化数据库")
        return

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    print("开始迁移数据库...")

    # 1. 创建科目表
    print("1. 创建 subjects 表...")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            aliases TEXT,
            keywords TEXT,
            color TEXT DEFAULT '#3B82F6',
            icon TEXT DEFAULT '📚',
            description TEXT,
            question_count INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 2. 加载科目关键词配置
    print("2. 加载科目配置...")
    config_path = Path("docs/subjects_keywords.json")
    if not config_path.exists():
        print("科目配置文件不存在，跳过预设科目导入")
        subjects = []
    else:
        with open(config_path, encoding="utf-8") as f:
            data = json.load(f)
            subjects = data.get("subjects", [])

    # 3. 插入预设科目
    print(f"3. 插入 {len(subjects)} 个预设科目...")
    for subject in subjects:
        try:
            conn.execute("""
                INSERT OR IGNORE INTO subjects (name, aliases, keywords, color, icon, description)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                subject["name"],
                json.dumps(subject["aliases"], ensure_ascii=False),
                json.dumps(subject["keywords"], ensure_ascii=False),
                subject.get("color", "#3B82F6"),
                subject.get("icon", "📚"),
                subject.get("description", ""),
            ))
            print(f"   - {subject['icon']} {subject['name']}")
        except sqlite3.IntegrityError:
            print(f"   - {subject['name']} 已存在，跳过")

    # 4. 修改 questions 表
    print("4. 修改 questions 表...")
    try:
        conn.execute("ALTER TABLE questions ADD COLUMN subject_id INTEGER REFERENCES subjects(id)")
        print("   - 添加 subject_id 字段")
    except sqlite3.OperationalError:
        print("   - subject_id 字段已存在")

    try:
        conn.execute("ALTER TABLE questions ADD COLUMN ai_detected_subject TEXT")
        print("   - 添加 ai_detected_subject 字段")
    except sqlite3.OperationalError:
        print("   - ai_detected_subject 字段已存在")

    try:
        conn.execute("ALTER TABLE questions ADD COLUMN subject_confidence REAL DEFAULT 0")
        print("   - 添加 subject_confidence 字段")
    except sqlite3.OperationalError:
        print("   - subject_confidence 字段已存在")

    # 5. 创建索引
    print("5. 创建索引...")
    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_subject_id ON questions(subject_id)")
        print("   - 创建 idx_questions_subject_id 索引")
    except sqlite3.OperationalError:
        pass

    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_ai_detected_subject ON questions(ai_detected_subject)")
        print("   - 创建 idx_questions_ai_detected_subject 索引")
    except sqlite3.OperationalError:
        pass

    conn.commit()
    conn.close()

    print("\n✅ 数据库迁移完成！")
    print("\n下一步：")
    print("1. 重启服务以加载新功能")
    print("2. 访问后台查看科目管理功能")
    print("3. 新搜索的题目将自动识别科目")


if __name__ == "__main__":
    migrate()
