"""多供应商模型接入的单元测试。

覆盖：服务商预设、别名、Azure 端点拼接、只填服务商即可接入、
档位独立路由、接入页档位条目与网关统计。全程不发起真实请求。
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app import llm as llm_module
from app import llm_providers
from app.config import settings
from app.llm import LLMClient
from app.llm_providers import build_route, describe_providers, label_for, normalize_provider
from app.services import integrations as integrations_module
from app.services.integrations import describe_integrations


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _FakeAsyncClient:
    payload = {"choices": [{"message": {"content": "OK"}}]}
    last_url = None
    last_json = None
    last_headers = None

    def __init__(self, timeout=None, **kwargs):
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, headers=None, json=None):
        type(self).last_url = url
        type(self).last_json = json
        type(self).last_headers = headers
        return _FakeResponse(type(self).payload)


def test_preset_fills_base_url_and_model():
    route = build_route("qwen", use_preset=True)
    assert route.provider == "dashscope"
    assert route.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert route.model == "qwen-plus"
    assert route.style == "openai"


def test_alias_normalization_and_labels():
    assert normalize_provider("Doubao") == "ark"
    assert normalize_provider("GLM") == "zhipu"
    assert label_for("kimi").startswith("月之暗面")
    assert normalize_provider("") == ""


def test_unknown_provider_keeps_name_and_requires_explicit_base_url():
    route = build_route("my-gateway", use_preset=True)
    assert route.provider == "my-gateway"
    assert route.base_url == ""
    assert route.chat_url() == "/chat/completions"


def test_azure_uses_deployments_path_and_api_key_header():
    route = build_route(
        "azure",
        "https://demo.openai.azure.com",
        "zk",
        "gpt-4o-mini",
        api_version="2024-10-21",
    )
    assert route.style == "azure"
    assert (
        route.chat_url()
        == "https://demo.openai.azure.com/openai/deployments/gpt-4o-mini/chat/completions?api-version=2024-10-21"
    )
    assert route.headers()["api-key"] == "zk"
    assert "Authorization" not in route.headers()


def test_openai_style_uses_bearer_header():
    route = build_route("deepseek", "https://api.deepseek.com/v1", "sk", "deepseek-chat")
    assert route.chat_url() == "https://api.deepseek.com/v1/chat/completions"
    assert route.headers()["Authorization"] == "Bearer sk"


def test_provider_only_config_is_enough(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PRIMARY", "deepseek")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-test")
    monkeypatch.setattr(settings, "LLM_MODEL", "deepseek-chat")
    monkeypatch.setattr(settings, "MAAS_BASE_URL", "")
    monkeypatch.setattr(settings, "MAAS_API_KEY", "")

    client = LLMClient()
    assert client.channel == "deepseek"
    assert client.base_url == "https://api.deepseek.com/v1"
    assert client.model == "deepseek-chat"
    assert client.available is True


def test_tier_provider_routes_to_its_own_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "LLM_TIER_FAST", "glm-4-flash")
    monkeypatch.setattr(settings, "LLM_TIER_GENERAL", "")

    client = LLMClient()
    client.model = "deepseek-chat"
    assert client._model_for("general") == "deepseek-chat"
    assert client._model_for("fast") == "glm-4-flash"
    assert client._model_for("") == "deepseek-chat"


def test_chat_sends_request_to_tier_endpoint(monkeypatch):
    monkeypatch.setattr(llm_module.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(settings, "LLM_TIER_GENERAL", "moonshot-v1-8k")
    _FakeAsyncClient.last_url = None

    client = LLMClient()
    client.base_url = "https://api.deepseek.com/v1"
    client.api_key = "sk"
    client.model = "deepseek-chat"

    text = asyncio.run(client.chat("system", "user-for-tier-test", tier="general"))
    assert text == "OK"
    assert _FakeAsyncClient.last_url == "https://api.deepseek.com/v1/chat/completions"
    assert _FakeAsyncClient.last_headers["Authorization"] == "Bearer sk"
    assert _FakeAsyncClient.last_json["model"] == "moonshot-v1-8k"


def test_stats_lists_all_routes(monkeypatch):
    monkeypatch.setattr(settings, "LLM_COOLDOWN_SECONDS", 60)
    monkeypatch.setattr(settings, "LLM_FAILURE_THRESHOLD", 3)
    monkeypatch.setattr(settings, "LLM_PRIMARY", "deepseek")
    monkeypatch.setattr(settings, "LLM_TIER_FAST", "fast-model")
    monkeypatch.setattr(settings, "LLM_TIER_GENERAL", "")
    monkeypatch.setattr(settings, "LLM_TIER_REASONING", "")

    client = LLMClient()
    client.base_url = "https://api.deepseek.com/v1"
    client.api_key = "sk"
    client.model = "deepseek-chat"

    stats = client.stats()
    assert "routes" not in stats
    assert stats["models"]["fast"] == "fast-model"
    assert stats["models"]["general"] == "deepseek-chat"
    assert stats["models"]["reasoning"] == "deepseek-chat"
    assert stats["primary"] == "deepseek"
    assert stats["failure_threshold"] == 3
    assert stats["cooldown_seconds"] == 60


def _describe_with(**overrides):
    values = {
        "LLM_PROVIDER": "deepseek",
        "LLM_PRIMARY": "deepseek",
        "LLM_BASE_URL": "https://api.deepseek.com/v1",
        "LLM_API_KEY": "sk",
        "LLM_MODEL": "deepseek-chat",
        "RDS_HOST": "",
        "RDS_PORT": "3306",
        "RDS_DATABASE": "xueji",
        "CLOUD_REGION": "cn-north-4",
        "REDIS_HOST": "",
        "REDIS_PORT": "6379",
        "UPLOAD_DIR": "/data/uploads",
        "QBANK_BASE_URL": "",
        "QUESTION_BANK_API_URL": "",
        "QBANK_TOKEN": "",
        "QBANK_MODE": "cx",
        "SIS_ENDPOINT": "",
        "OCR_ENDPOINT": "",
        "UPLOAD_DIR": "/data/uploads",
    }
    values.update(overrides)
    settings_mock = SimpleNamespace(**values)
    llm_mock = MagicMock()
    llm_mock.available = True
    cache_mock = MagicMock()
    cache_mock.backend = "memory"
    kb_mock = MagicMock()
    kb_mock.describe.return_value = {"configured": False, "status": "unknown", "detail": "", "sources": []}
    with patch.object(integrations_module, "settings", settings_mock), patch.object(
        integrations_module, "llm", llm_mock
    ), patch.object(integrations_module, "cache", cache_mock), patch.object(
        integrations_module, "knowledge_base", kb_mock
    ), patch.object(
        integrations_module, "ACTIVE_DATABASE_BACKEND", "sqlite"
    ), patch.object(
        integrations_module, "DATABASE_ERROR", ""
    ):
        return describe_integrations()


def test_describe_integrations_shows_primary_provider():
    result = _describe_with()
    primary = result["items"][0]
    assert primary["key"] == "deepseek"
    assert primary["name"] == "DeepSeek 模型接口"
    assert primary["detail"] == "deepseek-chat · api.deepseek.com"
    assert primary["configured"] is True


def test_describe_integrations_adds_configured_tier_only():
    # 接入页目前不按档位拆 LLM 条目；外部题库是否配置会反映在 question_bank 上。
    without_bank = _describe_with(QBANK_BASE_URL="", QUESTION_BANK_API_URL="")
    keys = [item["key"] for item in without_bank["items"]]
    assert keys[0] == "deepseek"
    assert "llm_fast" not in keys
    bank = next(item for item in without_bank["items"] if item["key"] == "question_bank")
    assert bank["configured"] is False
    assert bank["status"] == "not_configured"

    with_bank = _describe_with(QBANK_BASE_URL="https://docs.lemtk.xyz", QBANK_TOKEN="tk")
    bank = next(item for item in with_bank["items"] if item["key"] == "question_bank")
    assert bank["configured"] is True
    assert "Token 已配置" in bank["detail"]


def test_provider_catalog_is_exposed_for_docs():
    providers = {item["key"] for item in describe_providers()}
    assert {"deepseek", "ark", "dashscope", "zhipu", "moonshot", "azure", "ollama"} <= providers
    assert llm_providers.TIER_PREFIX["reasoning"] == "LLM_REASONING"
