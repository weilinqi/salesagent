"""Keep certificate loading out of the per-request path."""
from functools import lru_cache
from ssl import SSLContext

import httpx


@lru_cache(maxsize=2)
def tls_context(trust_env: bool) -> SSLContext:
    # Same CA roots and hostname checks as HTTPX defaults. Clients and
    # credentials remain independent across requests and event loops.
    return httpx.create_ssl_context(verify=True, trust_env=trust_env)
