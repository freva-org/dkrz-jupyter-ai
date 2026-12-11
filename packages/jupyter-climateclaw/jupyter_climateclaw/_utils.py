import urllib, ipaddress, socket

from httpx import URL
from typing import Union

def _parse_host(host: Union[str, URL]) -> str:
    """Parses and normalizes a host string or URL.
    Handles various URL formats and ensures proper scheme, host, port,
    and path are set. Also validates that the host is reachable.
    """
    host = str(host)
    host, port = host, 443 # default to https 443 port
    scheme, _, hostport = host.partition("://")
    if not hostport:
        scheme, hostport = "https", host # default to https protocol
    elif scheme == "http":
        port = 80
    elif scheme == "https":
        port = 443

    split = urllib.parse.urlsplit("://".join([scheme, hostport]))
    host = split.hostname or "127.0.0.1"
    port = split.port or port

    try:
        if isinstance(ipaddress.ip_address(host), ipaddress.IPv6Address):
            # Fix missing square brackets for IPv6 from urlsplit
            host = f"[{host}]"
    except ValueError:
        try:
            socket.gethostbyname(host)
        except socket.gaierror:
            raise ConnectionError(
                (
                    f"Temporary failure in name resolution of host {host}. "
                    "Make sure host is reachable."
                )
            )

    if path := split.path.strip("/"):
        return f"{scheme}://{host}:{port}/{path}"

    return f"{scheme}://{host}:{port}"