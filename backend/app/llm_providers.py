"""多供应商模型接入：服务商预设与档位端点解析。

设计原则：
1. 只要服务端兼容 OpenAI 的 /chat/completions，就能通过配置接入，业务代码无需改动；
2. 只填服务商与 Key 时，端点地址与默认模型由预设补全，减少配错；
3. 三个档位（fast / general / reasoning）可以各自指向不同服务商，互不影响；
4. 未配置档位时沿用主通道，原有的 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 与 MAAS_* 行为不变。

预设里的地址与默认模型只是「少填几个字段」的便利值，都可以用环境变量覆盖；
各家接口若有调整，以官方文档为准。
"""

from dataclasses import dataclass
from typing import Dict, List

OPENAI_STYLE = "openai"
AZURE_STYLE = "azure"

# 档位 → 环境变量前缀，例如 fast → LLM_FAST_BASE_URL
TIER_PREFIX: Dict[str, str] = {
    "fast": "LLM_FAST",
    "general": "LLM_GENERAL",
    "reasoning": "LLM_REASONING",
}

TIER_LABELS: Dict[str, str] = {
    "fast": "快速档",
    "general": "通用档",
    "reasoning": "推理档",
}

PROVIDERS: Dict[str, Dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "note": "推理型任务可把模型换成 deepseek-reasoner",
    },
    "maas": {
        "label": "华为云盘古 / ModelArts",
        "base_url": "",
        "model": "",
        "note": "端点与模型由 MAAS_BASE_URL / MAAS_MODEL 提供",
    },
    "ark": {
        "label": "火山方舟 · 豆包",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "",
        "note": "模型名填推理接入点 ID（ep-xxxx）",
    },
    "dashscope": {
        "label": "阿里云百炼 · Qwen",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "note": "视觉理解可用 qwen-vl-max 系列",
    },
    "zhipu": {
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
        "note": "",
    },
    "moonshot": {
        "label": "月之暗面 Kimi",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "note": "",
    },
    "qianfan": {
        "label": "百度千帆",
        "base_url": "https://qianfan.baidubce.com/v2",
        "model": "ernie-4.0-turbo-8k",
        "note": "千帆 V2 为 OpenAI 兼容接口",
    },
    "hunyuan": {
        "label": "腾讯混元",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "model": "hunyuan-turbo",
        "note": "",
    },
    "minimax": {
        "label": "MiniMax",
        "base_url": "https://api.minimax.chat/v1",
        "model": "abab6.5s-chat",
        "note": "",
    },
    "siliconflow": {
        "label": "硅基流动",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "Qwen/Qwen2.5-72B-Instruct",
        "note": "聚合多家开源模型，模型名用「厂商/模型」写法",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "deepseek/deepseek-chat",
        "note": "一个 Key 聚合多家海外模型",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "note": "",
    },
    "azure": {
        "label": "Azure OpenAI",
        "base_url": "",
        "model": "gpt-4o-mini",
        "note": "地址填 https://<资源名>.openai.azure.com；模型名填部署名，走 api-key 头",
    },
    "ollama": {
        "label": "本地 Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "note": "内网演示 / 离线答辩可用，不需要外网",
    },
    "vllm": {
        "label": "本地 vLLM",
        "base_url": "http://127.0.0.1:8000/v1",
        "model": "",
        "note": "模型名填实际部署的模型路径或别名",
    },
}

ALIASES: Dict[str, str] = {
    "doubao": "ark",
    "volcengine": "ark",
    "ark-cn": "ark",
    "qwen": "dashscope",
    "bailian": "dashscope",
    "aliyun": "dashscope",
    "glm": "zhipu",
    "bigmodel": "zhipu",
    "kimi": "moonshot",
    "pangu": "maas",
    "modelarts": "maas",
    "huawei": "maas",
    "sf": "siliconflow",
    "local": "ollama",
}


def normalize_provider(provider: str) -> str:
    """服务商名归一：别名映射、小写、去空白。"""
    key = (provider or "").strip().lower()
    if not key:
        return ""
    return ALIASES.get(key, key)


def label_for(provider: str) -> str:
    key = normalize_provider(provider)
    preset = PROVIDERS.get(key)
    if preset:
        return preset["label"]
    return provider or "大模型"


def preset_for(provider: str) -> Dict[str, str]:
    return PROVIDERS.get(normalize_provider(provider), {})


def describe_providers() -> List[Dict[str, str]]:
    """给接入页展示可接入的服务商清单（不含任何密钥）。"""
    return [
        {
            "key": key,
            "label": value["label"],
            "base_url": value["base_url"],
            "model": value["model"],
            "style": value.get("style", OPENAI_STYLE),
            "note": value.get("note", ""),
        }
        for key, value in PROVIDERS.items()
    ]


@dataclass
class ModelRoute:
    """一条可调用的模型端点：服务商 + 地址 + 密钥 + 模型。"""

    provider: str = "deepseek"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    style: str = OPENAI_STYLE
    api_version: str = ""

    @property
    def label(self) -> str:
        return label_for(self.provider)

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    @property
    def host(self) -> str:
        url = self.base_url or ""
        if "://" in url:
            return url.split("://", 1)[1].split("/", 1)[0]
        return url.split("/", 1)[0]

    @property
    def cache_key(self) -> str:
        return f"{self.provider}|{self.base_url}|{self.style}|{self.model}"

    def chat_url(self) -> str:
        base = (self.base_url or "").rstrip("/")
        if self.style == AZURE_STYLE:
            version = self.api_version or "2024-10-21"
            return f"{base}/openai/deployments/{self.model}/chat/completions?api-version={version}"
        return f"{base}/chat/completions"

    def headers(self) -> Dict[str, str]:
        if self.style == AZURE_STYLE:
            return {"api-key": self.api_key, "Content-Type": "application/json"}
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}


def build_route(
    provider: str = "",
    base_url: str = "",
    api_key: str = "",
    model: str = "",
    *,
    use_preset: bool = False,
    api_version: str = "",
) -> ModelRoute:
    """组装端点。use_preset=True 时用预设补全缺失的地址与模型。"""
    key = normalize_provider(provider) or "deepseek"
    preset = PROVIDERS.get(key, {})
    base = (base_url or "").strip()
    name = (model or "").strip()
    if use_preset:
        base = base or preset.get("base_url", "")
        name = name or preset.get("model", "")
    style = AZURE_STYLE if key == "azure" or (base and "openai.azure.com" in base) else OPENAI_STYLE
    return ModelRoute(
        provider=key,
        base_url=base.rstrip("/"),
        api_key=api_key or "",
        model=name,
        style=style,
        api_version=api_version or "",
    )
