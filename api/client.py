"""统一 HTTP 客户端，基于 httpx.Client。"""

from __future__ import annotations

import logging

import httpx

from api.settings import ApiSettings

logger = logging.getLogger("api.client")


class ApiClient:
    """复用连接池、统一鉴权与超时的 HTTP 客户端。"""

    def __init__(self, settings: ApiSettings, token: str | None = None):
        if not settings.base_url:
            raise ValueError("API_BASE_URL 未配置")

        self.settings = settings
        self.token = token or settings.token or None

        headers = {
            "Accept": "application/json",
            "User-Agent": "api-automation/1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        self._client = httpx.Client(
            base_url=settings.base_url.rstrip("/") + "/",
            headers=headers,
            timeout=httpx.Timeout(
                settings.timeout,
                connect=min(5.0, settings.timeout),
            ),
            verify=settings.verify_tls,
            follow_redirects=True,
            event_hooks={
                "request": [self._log_request],
                "response": [self._log_response],
            },
        )

    @staticmethod
    def _log_request(request: httpx.Request) -> None:
        logger.debug("%s %s", request.method, request.url)

    @staticmethod
    def _log_response(response: httpx.Response) -> None:
        logger.info(
            "%s %s -> %s",
            response.request.method,
            response.request.url,
            response.status_code,
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        raise_for_status: bool = True,
        **kwargs,
    ) -> httpx.Response:
        """发送请求。

        path 不要以 / 开头；base_url 已经包含 API 前缀和末尾斜杠。
        """
        response = self._client.request(method.upper(), path.lstrip("/"), **kwargs)
        if raise_for_status:
            response.raise_for_status()
        return response

    def get(self, path: str, **kwargs) -> httpx.Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> httpx.Response:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs) -> httpx.Response:
        return self.request("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs) -> httpx.Response:
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs) -> httpx.Response:
        return self.request("DELETE", path, **kwargs)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "ApiClient":
        return self

    def __exit__(self, *args) -> None:
        self.close()
