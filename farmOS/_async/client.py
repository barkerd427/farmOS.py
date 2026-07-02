from functools import partial

from httpx import AsyncClient, Headers

from farmOS._async import resource, subrequests
from farmOS.filter import filter

UNSAFE_METHODS = ("POST", "PATCH", "PUT", "DELETE")


class AsyncFarmClient(AsyncClient):
    def __init__(self, hostname, **kwargs):
        super().__init__(base_url=hostname, **kwargs)
        self._csrf_token = None
        self.info = partial(resource.info, self)
        self.filter = filter
        self.subrequests = subrequests.SubrequestsBase(self)
        self.resource = resource.ResourceBase(self)
        self.log = resource.LogAPI(self)
        self.asset = resource.AssetAPI(self)
        self.term = resource.TermAPI(self)

    async def _fetch_csrf_token(self):
        response = await super().request(
            method="GET", url="session/token", headers={"Accept": "text/plain"}
        )
        response.raise_for_status()
        return response.text.strip()

    @staticmethod
    def _is_csrf_rejection(response):
        return response.status_code == 403 and "X-CSRF-Token" in response.text

    async def request(self, method, url, **kwargs):
        # Drupal enforces its CSRF access check on unsafe JSON:API routes
        # whenever the request is bound to a session (farmOS initiates one
        # even for OAuth2-bearer requests on some deployments). Fetch the
        # token lazily on the first write, pair it with the session cookie
        # /session/token sets on this client, and retry exactly once on a
        # CSRF-specific 403 (rotated/expired token). Genuine 403s pass
        # through untouched. Reads never trigger any of this.
        if method.upper() not in UNSAFE_METHODS:
            return await super().request(method, url, **kwargs)
        if self._csrf_token is None:
            self._csrf_token = await self._fetch_csrf_token()
        headers = Headers(kwargs.pop("headers", None))
        headers["X-CSRF-Token"] = self._csrf_token
        response = await super().request(method, url, headers=headers, **kwargs)
        if self._is_csrf_rejection(response):
            self._csrf_token = await self._fetch_csrf_token()
            headers["X-CSRF-Token"] = self._csrf_token
            response = await super().request(method, url, headers=headers, **kwargs)
        return response
