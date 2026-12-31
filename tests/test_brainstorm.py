import json
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
import server
from http_response import MAX_RESPONSE_BYTES


class FakeResponse:
    def __init__(self, status=200, content=None):
        self.status_code = status
        self.content = content or json.dumps({"choices": [{"message": {"content": '[{"content":"新视角","children":[{"content":"细节"}]}]'}}]}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size):
        yield self.content


class BrainstormTests(unittest.TestCase):
    def setUp(self):
        server.app.testing = True
        self.client = server.app.test_client()
        self.body = {
            "config": {"baseUrl": "http://127.0.0.1:11434/v1", "model": "gemma4:e2b", "apiKey": "temporary-key"},
            "topic": "用户需求", "mode": "questions", "context": "- 产品\n  - 用户需求", "instruction": "聚焦新用户",
        }

    @patch("server.requests.post", return_value=FakeResponse())
    def test_sends_context_and_returns_validated_suggestions(self, post):
        response = self.client.post("/api/brainstorm", json=self.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["suggestions"][0]["children"][0]["content"], "细节")
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        self.assertEqual(post.call_args.args[0], "http://127.0.0.1:11434/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer temporary-key")
        self.assertIn("用户需求", post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertNotIn("temporary-key", response.get_data(as_text=True))
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("server.requests.post")
    def test_rejects_remote_http_and_invalid_mode(self, post):
        self.body["config"]["baseUrl"] = "http://example.com/v1"
        self.assertEqual(self.client.post("/api/brainstorm", json=self.body).status_code, 400)
        self.body["config"]["baseUrl"] = "https://example.com/v1"
        self.body["mode"] = []
        self.assertEqual(self.client.post("/api/brainstorm", json=self.body).status_code, 400)
        post.assert_not_called()

    def test_rejects_remote_origins_and_rebound_hosts(self):
        for origin in ("https://example.com", "http://[invalid"):
            response = self.client.post("/api/brainstorm", json=self.body, headers={"Origin": origin})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        self.assertEqual(self.client.get("/api/health", headers={"Host": "example.com"}).status_code, 403)

    def test_model_response_limit_applies_across_chunks(self):
        provider = FakeResponse()
        provider.iter_content = lambda chunk_size: iter([b"x" * MAX_RESPONSE_BYTES, b"x"])
        with patch("server.requests.post", return_value=provider):
            response = self.client.post("/api/brainstorm", json=self.body)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json["error"], "模型响应过大。")

    @patch("server.requests.post", return_value=FakeResponse(status=401, content=b"secret from provider"))
    def test_provider_errors_do_not_expose_provider_body(self, post):
        response = self.client.post("/api/brainstorm", json=self.body)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("secret from provider", response.get_data(as_text=True))
        self.assertIn("401", response.json["error"])

    def test_parses_fenced_json_and_filters_invalid_nodes(self):
        parsed = server.parse_suggestions('<think>hidden</think>\n```json\n{"ideas":["思考",{"content":"有效","children":[null]}]}\n```')
        self.assertEqual([node["content"] for node in parsed], ["思考", "有效"])
        self.assertEqual(parsed[1]["children"], [])
        self.assertEqual(server.parse_suggestions('可以从这些方向入手：\n[{"content":"新问题"}]\n希望有帮助。')[0]['content'], '新问题')
        with self.assertRaises(ValueError):
            server.parse_suggestions("not json")

    def test_local_rows_become_distinct_branches_with_only_valid_citations(self):
        answer = ("<think>不展示｜草稿</think>\n「交换书籍｜每人带一本书」\n"
                  "额外解释\n2. **轮流主持** | 每次邀请一位新成员 [1]\n"
                  "交换书籍｜重复的标题\n- 投票选书｜提前收集书单 [9]\n未完成｜")
        items = server.parse_suggestions(answer, {1}, local=True)
        self.assertEqual([item['content'] for item in items], ['交换书籍', '轮流主持', '投票选书'])
        self.assertEqual(items[0]['children'], [{'content': '每人带一本书', 'children': []}])
        self.assertEqual(items[1]['sourceIds'], [1])
        self.assertNotIn('sourceIds', items[2])
        self.assertEqual(items[2]['children'][0]['content'], '提前收集书单')
        with self.assertRaises(ValueError):
            server.parse_suggestions("标题一｜说明")
        with self.assertRaises(ValueError):
            server.parse_suggestions("<think>不展示｜草稿", local=True)
        self.assertEqual(server.parse_suggestions('["保留 JSON"]', local=True)[0]['content'], '保留 JSON')

    def test_local_generation_preserves_instructions_and_keeps_the_current_topic_near_the_end(self):
        config = {'provider': 'local', 'localModel': 'minicpm5-1b'}
        with patch.object(server.app.config['LOCAL_MODEL_MANAGER'], 'infer',
                          return_value={'content': '试读小组｜邀请三名新用户', 'device': 'CPU'}) as infer:
            response = self.client.post('/api/brainstorm', json={
                **self.body, 'config': config, 'path': ['阅读计划', '用户需求'],
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['suggestions'][0]['content'], '试读小组')
        system, user = infer.call_args.args[1]
        self.assertIn('短标题', system['content'])
        self.assertIn('聚焦新用户', user['content'])
        self.assertIn('阅读计划 → 用户需求', user['content'])
        self.assertIn('主题：用户需求', user['content'])
        self.assertIn('开放问题', user['content'])

    def test_small_models_can_use_colons_extra_separators_or_numbered_lists(self):
        response = '读者：借阅方便\n**居民**｜空间共享 | 维护成本｜额外描述\n✍️｜提前准备书单'
        items = server.parse_suggestions(response, local=True)
        self.assertEqual([row['content'] for row in items], ['读者', '居民', '提前准备书单'])
        self.assertEqual([child['content'] for child in items[1]['children']], ['空间共享', '维护成本'])
        self.assertEqual(items[2]['children'], [])
        bullets = server.parse_suggestions('1. 招募志愿者\n2、联系场地\n3. 招募志愿者', local=True)
        self.assertEqual([row['content'] for row in bullets], ['招募志愿者', '联系场地'])
        rows = server.parse_suggestions('1. 读书会：选书\n2. 读书会：分组\n3. 读书会：交流', local=True)
        self.assertEqual([row['content'] for row in rows], ['选书', '分组', '交流'])
        with self.assertRaises(ValueError):
            server.parse_suggestions('这是一段没有分支的文字', local=True)


if __name__ == "__main__":
    unittest.main()
