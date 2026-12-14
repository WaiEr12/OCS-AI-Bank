import json

from app import config as config_module
from app.services import ai_router as ai_router_module
from app.services.provider_config import upsert_ai_provider


def test_health_and_ocs_empty_request(client):
    assert client.get("/health").json() == {"status": "ok"}

    # 空请求应友好返回 code=0，而不是 500
    res = client.post("/api/ocs/search", json={})
    assert res.status_code == 200
    assert res.json() == {"code": 0, "msg": "题目为空"}

    res_get = client.get("/api/ocs/search")
    assert res_get.status_code == 200
    assert res_get.json() == {"code": 0, "msg": "题目为空"}


def test_ocs_search_ai_cache_and_failover(client, monkeypatch):
    # 配置备用服务商并开启 failover
    upsert_ai_provider(
        {
            "name": "主服务商",
            "wire_api": "responses",
            "base_url": "https://primary.example.com/v1",
            "api_key": "sk-primary",
            "model": "test-primary-model",
        },
        activate=True,
    )
    upsert_ai_provider(
        {
            "name": "备用服务商",
            "wire_api": "chat_completions",
            "base_url": "https://backup.example.com/v1",
            "api_key": "sk-backup",
            "model": "test-backup-model",
        },
        activate=False,
    )
    config_module.update_settings({"AI_ENABLE_FAILOVER": "true"})

    calls = []

    class FakeProvider:
        def __init__(self, settings):
            self.settings = settings
            self.name = f"Fake-{settings.ai_wire_api}"

        def ask(self, prompt: str) -> str:
            calls.append(self.settings.ai_model)
            if self.settings.ai_model == "test-primary-model":
                raise RuntimeError("主接口超时")
            return json.dumps(
                {
                    "answer": "B",
                    "analysis": "1+1=2",
                    "confidence": 0.98,
                    "subject": "高数",
                    "subject_confidence": 0.9,
                },
                ensure_ascii=False,
            )

    monkeypatch.setattr(ai_router_module, "_build_provider", lambda s: FakeProvider(s))

    res = client.post(
        "/api/ocs/search",
        json={"title": "1+1等于几？", "type": "single", "options": ["A. 1", "B. 2"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["code"] == 1
    assert body["answer"] == "B"
    assert body["source"] == "ai"
    assert calls == ["test-primary-model", "test-backup-model"]

    # 第二次查询应命中缓存（支持 GET 方式）
    res2 = client.get(
        "/api/ocs/search",
        params={"title": "1+1等于几？", "type": "single", "options": "A. 1\nB. 2"},
    )
    assert res2.status_code == 200
    assert res2.json()["source"] == "cache"
    assert len(calls) == 2

    # 校验 provider_logs 记录了失败与成功两次尝试
    logs = client.get("/api/admin/logs").json()
    assert logs["total"] == 2
    assert any(item["success"] == 0 and "主接口超时" in item["error"] for item in logs["items"])
    assert any(item["success"] == 1 and item["model"] == "test-backup-model" for item in logs["items"])


def test_subjects_unmapped_route_and_auth_enforcement(client):
    # 验证 /subjects/unmapped 不再被 /subjects/{subject_id} 遮蔽导致 422
    res = client.get("/api/admin/subjects/unmapped")
    assert res.status_code == 200
    assert "unmapped" in res.json()

    # 启用 ADMIN_TOKEN 后，所有 admin 与 subjects 接口都必须校验 Bearer Token
    config_module.update_settings({"ADMIN_TOKEN": "super-secret-token"})

    assert client.get("/api/admin/auth/status").json() == {"auth_required": True}
    assert client.get("/api/admin/questions").status_code == 401
    assert client.get("/api/admin/subjects").status_code == 401
    assert client.get("/api/admin/subjects/unmapped").status_code == 401
    assert client.post("/api/admin/subjects/remap").status_code == 401
    assert client.get("/api/admin/stats/subjects").status_code == 401

    auth_headers = {"Authorization": "Bearer super-secret-token"}
    assert client.get("/api/admin/questions", headers=auth_headers).status_code == 200
    assert client.get("/api/admin/subjects", headers=auth_headers).status_code == 200
    assert client.get("/api/admin/subjects/unmapped", headers=auth_headers).status_code == 200


def test_admin_crud_batch_and_export_import(client):
    # 创建一个自定义科目
    sub_res = client.post(
        "/api/admin/subjects",
        json={"name": "软件工程测试科目", "aliases": ["软工"], "keywords": ["敏捷", "需求分析"]},
    )
    assert sub_res.status_code == 200
    subject_id = sub_res.json()["id"]

    # 重复创建科目返回 409
    dup_sub = client.post("/api/admin/subjects", json={"name": "软件工程测试科目"})
    assert dup_sub.status_code == 409

    # 新增两道题
    q1 = client.post(
        "/api/admin/questions",
        json={
            "title": "敏捷开发的核心价值观是什么？",
            "question_type": "short",
            "answer": "个体和互动高于流程和工具",
            "subject_id": subject_id,
        },
    ).json()
    assert q1["subject_id"] == subject_id
    assert q1["subject_name"] == "软件工程测试科目"

    q2 = client.post(
        "/api/admin/questions",
        json={
            "title": "TCP 三次握手过程简述",
            "question_type": "short",
            "answer": "SYN -> SYN-ACK -> ACK",
        },
    ).json()

    # 批量移动科目与导出
    batch_res = client.post(
        "/api/admin/questions/batch",
        json={"question_ids": [q2["id"]], "action": "move_subject", "subject_id": subject_id},
    )
    assert batch_res.status_code == 200
    assert batch_res.json()["affected"] == 1

    # 按科目筛选
    filtered = client.get("/api/admin/questions", params={"subject_id": subject_id}).json()
    assert filtered["total"] == 2

    # 导出 JSON & CSV 均包含科目信息
    exported_json = client.get("/api/admin/export").json()
    assert len(exported_json["items"]) == 2
    assert exported_json["items"][0]["subject_name"] == "软件工程测试科目"

    csv_res = client.get("/api/admin/export.csv")
    assert csv_res.status_code == 200
    assert "软件工程测试科目" in csv_res.text

    # 空列表移动科目返回 400
    empty_move = client.post(f"/api/admin/subjects/{subject_id}/move", json=[])
    assert empty_move.status_code == 400

    # 删除科目后题目自动归为未分类
    del_sub = client.delete(f"/api/admin/subjects/{subject_id}")
    assert del_sub.status_code == 200
    uncat = client.get("/api/admin/questions", params={"subject_id": 0}).json()
    assert uncat["total"] == 2
