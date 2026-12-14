"""
科目分类功能数据库迁移脚本

运行方式：
python -m app.db.migrate_subjects
"""
from __future__ import annotations

from app.config import get_settings
from app.db.database import _connect, _seed_default_subjects, _sync_subject_counts, init_db


def migrate() -> None:
    db_path = get_settings().database_path
    print(f"开始迁移数据库：{db_path}")

    init_db(seed_subjects=False)
    with _connect() as conn:
        inserted = _seed_default_subjects(conn)
        _sync_subject_counts(conn)
        total_subjects = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]

    print(f"✅ 数据库迁移完成！本次导入 {inserted} 个新预设科目，当前共有 {total_subjects} 个科目。")


if __name__ == "__main__":
    migrate()
