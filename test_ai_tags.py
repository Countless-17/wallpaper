from __future__ import annotations

import json
import unittest
from urllib.error import HTTPError, URLError

import ai_tags as ai
from wallpaper import ToolError


class FakeResponse:
    def __init__(self, raw: bytes):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return self.raw


def json_response(payload: object) -> FakeResponse:
    return FakeResponse(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


class AiTagTests(unittest.TestCase):
    def config(self) -> ai.AIConfig:
        return ai.AIConfig(
            api_key="sk-test-secret",
            base_url="https://example.test/v1/",
            model="test-model",
            timeout=4.5,
        )

    def test_success_sends_only_minimal_context_and_cleans_suggestions(self) -> None:
        calls = []

        def opener(request, timeout):
            calls.append((request, timeout))
            return json_response(
                {"choices": [{"message": {"content": '```json\n["雪山", "雪景", "冬季", "雪山"]\n```'}}]}
            )

        result = ai.suggest_tags(
            "C:/private/wallpapers/雪山.png",
            ["冬季"],
            config=self.config(),
            opener=opener,
        )

        self.assertEqual(result, ["雪山", "雪景"])
        self.assertEqual(len(calls), 1)
        request, timeout = calls[0]
        self.assertEqual(timeout, 4.5)
        self.assertEqual(request.full_url, "https://example.test/v1/chat/completions")
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer sk-test-secret")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["temperature"], 0.2)
        self.assertEqual(len(payload["messages"]), 2)
        user_message = payload["messages"][1]["content"]
        self.assertIn("文件名：雪山.png", user_message)
        self.assertIn("已有标签：冬季", user_message)
        self.assertNotIn("C:/private", user_message)
        self.assertNotIn("sk-test-secret", request.data.decode("utf-8"))

    def test_config_environment_validation_and_defaults(self) -> None:
        with self.assertRaisesRegex(ToolError, "WALLPAPER_AI_KEY"):
            ai.load_ai_config({})
        with self.assertRaisesRegex(ToolError, "格式"):
            ai.load_ai_config({"WALLPAPER_AI_KEY": "sk-bad\nkey"})
        with self.assertRaisesRegex(ToolError, "HTTPS"):
            ai.load_ai_config(
                {
                    "WALLPAPER_AI_KEY": "sk-ok",
                    "WALLPAPER_AI_BASE_URL": "http://api.example.test/v1",
                }
            )
        with self.assertRaisesRegex(ToolError, "有效的"):
            ai.load_ai_config({"WALLPAPER_AI_KEY": "sk-ok", "WALLPAPER_AI_BASE_URL": "not a url"})

        defaults = ai.load_ai_config({"WALLPAPER_AI_KEY": "sk-ok"})
        self.assertEqual(defaults.base_url, ai.DEFAULT_AI_BASE_URL)
        self.assertEqual(defaults.model, ai.DEFAULT_AI_MODEL)
        self.assertEqual(defaults.endpoint, "https://api.openai.com/v1/chat/completions")
        self.assertNotIn("sk-ok", repr(defaults))

        custom = ai.load_ai_config(
            {
                "WALLPAPER_AI_KEY": "sk-local",
                "WALLPAPER_AI_BASE_URL": "http://localhost:8000/v1/chat/completions/",
                "WALLPAPER_AI_MODEL": "local-model",
            }
        )
        self.assertEqual(custom.model, "local-model")
        self.assertEqual(custom.endpoint, "http://localhost:8000/v1/chat/completions")

    def test_suggestion_parsing_limits_duplicates_and_invalid_values(self) -> None:
        self.assertEqual(
            ai.parse_suggestions('[" 蓝 ", "海", "夏天", "多余", "紫"]', ["蓝"]),
            ["海", "夏天", "多余"],
        )
        for content in (
            "不是 JSON",
            '{"tag": "蓝"}',
            "[1]",
            '["" ]',
            '["蓝"]',
            '["' + "长" * (ai.MAX_AI_TAG_LENGTH + 1) + '"]',
        ):
            with self.subTest(content=content), self.assertRaises(ToolError):
                ai.parse_suggestions(content, ["蓝"])

    def test_http_errors_do_not_expose_secret(self) -> None:
        for code, expected in ((401, "密钥无效"), (403, "密钥无效"), (429, "频繁"), (500, "HTTP 500")):
            def opener(_request, timeout, status=code):
                raise HTTPError("https://example.test", status, "error", None, None)

            with self.subTest(code=code), self.assertRaises(ToolError) as caught:
                ai.suggest_tags("a.jpg", config=self.config(), opener=opener)
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("sk-test-secret", str(caught.exception))

    def test_network_failures_are_translated(self) -> None:
        for error, expected in (
            (TimeoutError("slow"), "超时"),
            (URLError("offline"), "无法连接"),
            (OSError("socket closed"), "请求失败"),
        ):
            def opener(_request, timeout, failure=error):
                raise failure

            with self.subTest(error=type(error).__name__), self.assertRaisesRegex(ToolError, expected):
                ai.suggest_tags("a.jpg", config=self.config(), opener=opener)

    def test_invalid_response_shapes_are_rejected(self) -> None:
        cases = (
            FakeResponse(b"not json"),
            json_response(["not", "an", "object"]),
            json_response({"choices": []}),
            json_response({"choices": [{"message": {"content": 123}}]}),
        )
        for response in cases:
            with self.subTest(response=response.raw[:30]), self.assertRaises(ToolError):
                ai.suggest_tags(
                    "a.jpg",
                    config=self.config(),
                    opener=lambda _request, timeout, reply=response: reply,
                )


if __name__ == "__main__":
    unittest.main()
