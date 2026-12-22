import ipaddress
import secrets
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Request, Security
from fastapi.security import APIKeyHeader

from app.config import config
from app.models.exception import HttpException

# 只用來讓 /docs 顯示 Authorize 按鈕；實際檢查在 verify_token。
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_task_id(request: Request):
    task_id = request.headers.get("x-task-id")
    if not task_id:
        task_id = uuid4()
    return str(task_id)


def get_api_key(request: Request):
    api_key = request.headers.get("x-api-key")
    return api_key


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return (mapped or address).is_loopback


def _hostname(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def is_local_request(request: Request) -> bool:
    """連線來源、Host 與 Origin（若有）都是本機時才算本機請求。"""
    if not request.client or not is_loopback_host(request.client.host):
        return False
    if not is_loopback_host(_hostname(f"//{request.headers.get('host', '')}")):
        return False
    origin = request.headers.get("origin")
    return origin is None or is_loopback_host(_hostname(origin))


def verify_token(request: Request, _: str | None = Security(_api_key_header)):
    """
    API 存取檢查，套用在所有 /api/v1 路由。

    - config.toml 的 [app] 有設定 api_key：一律要求相同的 X-API-Key 標頭。
    - 沒有設定 api_key：只接受本機請求，方便單機使用。
    """
    expected = str(config.app.get("api_key") or "")
    if expected:
        token = get_api_key(request) or ""
        if secrets.compare_digest(token.encode("utf-8"), expected.encode("utf-8")):
            return
        message = "invalid or missing X-API-Key"
    else:
        if is_local_request(request):
            return
        message = "api_key is not configured, only local requests are allowed"

    raise HttpException(
        task_id=get_task_id(request), status_code=401, message=message
    )
