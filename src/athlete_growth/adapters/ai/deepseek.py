"""Text explanations through DeepSeek's official non-streaming chat endpoint."""

from __future__ import annotations

import json
from decimal import Decimal
from http.client import HTTPException, HTTPSConnection

from athlete_growth.adapters.ai.providers import JsonTransport
from athlete_growth.ports.model_provider import ModelCapabilities, ModelRequest, ModelResponse

DEFAULT_MODEL = "deepseek-flash"
_HOST = "api.deepseek.com"
_PATH = "/chat/completions"
_ENDPOINT = f"https://{_HOST}{_PATH}"
_MAX_BYTES = 1_048_576
_INVALID = "DeepSeek 返回的数据不完整，未生成解读。"
_UNAVAILABLE = "DeepSeek 暂时不可用，请稍后再试。"
_ERRORS = {
    400: "DeepSeek 拒绝了请求格式，请检查输入。",
    401: "DeepSeek 密钥验证失败，请检查本机配置。",
    402: "DeepSeek 账户余额不足。",
    403: "DeepSeek 拒绝访问，请检查密钥权限。",
    422: "DeepSeek 请求参数无效，请检查输入。",
    429: "DeepSeek 请求过于频繁，请稍后再试。",
}


class DeepSeekError(RuntimeError):
    """Displayable error without request metadata, raw response or credentials."""


def _post(url: str, headers: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
    # HTTPSConnection does not follow redirects or retry a billable POST.
    if url != _ENDPOINT:
        raise DeepSeekError("DeepSeek 请求地址无效。")
    connection = HTTPSConnection(_HOST, timeout=45)
    try:
        connection.request(
            "POST",
            _PATH,
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers},
        )
        response = connection.getresponse()
        if 300 <= response.status < 400:
            raise DeepSeekError("已拒绝 DeepSeek 接口重定向。")
        if response.status != 200:
            raise DeepSeekError(_ERRORS.get(response.status, _UNAVAILABLE))
        body = response.read(_MAX_BYTES + 1)
    finally:
        connection.close()
    if len(body) > _MAX_BYTES:
        raise DeepSeekError(_INVALID)
    document = json.loads(body.decode("utf-8"))
    if not isinstance(document, dict):
        raise DeepSeekError(_INVALID)
    return document


def _usage(value: object) -> dict[str, int]:
    if value is None or value == {}:
        return {}
    if not isinstance(value, dict):
        raise DeepSeekError(_INVALID)
    usage: dict[str, int] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        count = value.get(key)
        if type(count) is not int or count < 0:
            raise DeepSeekError(_INVALID)
        usage[key] = count
    if usage["total_tokens"] != usage["prompt_tokens"] + usage["completion_tokens"]:
        raise DeepSeekError(_INVALID)
    return usage


def _estimate_usd(prompt: int, completion: int) -> Decimal:
    # Peak, uncached USD rates (2026-12-19). No discount or cache savings assumed.
    # https://api-docs.deepseek.com/quick_start/pricing/
    return (prompt * Decimal("0.30") + completion * Decimal("1.20")) / 1_000_000


class DeepSeekProvider:
    """A fixed Flash model. The caller handles consent and evidence minimization."""

    model = DEFAULT_MODEL

    def __init__(self, *, api_key: str, transport: JsonTransport = _post) -> None:
        if not api_key or any(not "!" <= c <= "~" for c in api_key):
            raise DeepSeekError("请检查本机的 DeepSeek 密钥。")
        self._api_key = api_key
        self._transport = transport

    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities("deepseek", True, False, ("text",), 1_000_000)

    def healthcheck(self) -> bool:
        """Local configuration only. No background request or charge."""
        return bool(self._api_key)

    def estimate_cost(self, request: ModelRequest) -> Decimal:
        # Conservative byte estimate plus message overhead before measured usage exists.
        prompt = len((request.system + request.user).encode("utf-8")) + 64
        return _estimate_usd(prompt, request.max_output_tokens)

    def generate(self, request: ModelRequest) -> ModelResponse:
        return self.generate_with_usage(request)[0]

    def generate_with_usage(self, request: ModelRequest) -> tuple[ModelResponse, dict[str, int]]:
        if request.structured_schema is not None:
            raise DeepSeekError("本入口仅提供文字解读。")
        if (
            type(request.max_output_tokens) is not int
            or not 1 <= request.max_output_tokens <= 393216
        ):
            raise DeepSeekError("DeepSeek 输出长度设置无效。")
        payload: dict[str, object] = {
            "model": DEFAULT_MODEL,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "thinking": {"type": "disabled"},
            "max_tokens": request.max_output_tokens,
            "stream": False,
        }
        try:
            doc = self._transport(_ENDPOINT, {"Authorization": f"Bearer {self._api_key}"}, payload)
        except TimeoutError:
            raise DeepSeekError("DeepSeek 响应超时，未自动重试。") from None
        except (HTTPException, OSError):
            raise DeepSeekError(_UNAVAILABLE) from None
        except (ValueError, RecursionError):
            raise DeepSeekError(_INVALID) from None

        choices = doc.get("choices") if isinstance(doc, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise DeepSeekError(_INVALID)
        choice = choices[0]
        if choice.get("finish_reason") == "length":
            raise DeepSeekError("DeepSeek 解读超出长度限制，请缩短问题。")
        message = choice.get("message")
        if choice.get("finish_reason") != "stop" or not isinstance(message, dict):
            raise DeepSeekError(_INVALID)
        content = message.get("content")
        if (
            message.get("role") != "assistant"
            or not isinstance(content, str)
            or not content.strip()
            or self._api_key in content
        ):
            raise DeepSeekError(_INVALID)
        usage = _usage(doc.get("usage"))
        estimated = (
            _estimate_usd(usage["prompt_tokens"], usage["completion_tokens"])
            if usage
            else self.estimate_cost(request)
        )
        response = ModelResponse(
            provider="deepseek",
            model=DEFAULT_MODEL,
            text=content.strip(),
            data={"usage": {**usage}},
            evidence_ids=request.evidence_ids,
            uncertainty="模型解读，请结合本机训练记录核对。",
            estimated_cost=estimated,
        )
        return response, usage
