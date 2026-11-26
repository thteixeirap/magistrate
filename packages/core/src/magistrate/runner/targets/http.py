"""HTTP transport: `POST {url}/v1/cases:run` (CT-04, design D5).

httpx does no retries and applies no timeout of its own: both belong to the orchestration, the
same for every transport.
"""

import httpx

from magistrate.runner.targets.base import TargetResponse
from magistrate_contracts import CaseRequest, InfraFailure, classify_http
from magistrate_contracts import HttpTarget as HttpTargetConfig

__all__ = ["CASES_RUN_PATH", "HttpTarget"]

CASES_RUN_PATH = "/v1/cases:run"


class HttpTarget:
    """One shared client per run. `config` must already be interpolated."""

    def __init__(
        self,
        config: HttpTargetConfig,
        *,
        concurrency: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.url = config.url.rstrip("/") + CASES_RUN_PATH
        self._headers = dict(config.headers)
        self._concurrency = concurrency
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    async def prepare(self) -> None:
        self._client = httpx.AsyncClient(
            transport=self._transport or httpx.AsyncHTTPTransport(retries=0),
            limits=httpx.Limits(max_connections=self._concurrency),
            timeout=None,  # noqa: S113 - the orchestration applies run.timeout_s (D5)
            headers=self._headers,
        )

    async def attempt(self, request: CaseRequest) -> TargetResponse:
        if self._client is None:
            msg = "prepare() must run before attempt()"
            raise RuntimeError(msg)
        try:
            response = await self._client.post(
                self.url,
                content=request.model_dump_json().encode(),
                headers={"Content-Type": "application/json"},
            )
        except httpx.TransportError as exc:
            detail = f"could not reach the target: {type(exc).__name__}"
            return TargetResponse(InfraFailure(detail), diagnostics=str(exc))
        return TargetResponse(classify_http(request, response.status_code, response.content))

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
