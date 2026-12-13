"""Select an Images API endpoint for a single queued Stackroom job."""

from urllib.parse import urlsplit

DEFAULT_BASE_URL = "http://localhost:8317"
OPENAI_ENDPOINT = "https://api.openai.com/v1"


def api_endpoint(value):
    """Accept a server root or an explicit API prefix. Never accept URL credentials."""
    error = (
        "Enter an HTTP or HTTPS OpenAI base URL without credentials, query or fragment."
    )
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError(error)
    value = value.strip()
    if any(ord(c) <= 32 or c in "\\?#" for c in value):
        raise ValueError(error)
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError as exc:
        raise ValueError(error) from exc
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
        or port == 0
        or url.netloc.endswith(":")
    ):
        raise ValueError(error)
    return url._replace(path=url.path.rstrip("/") or "/v1").geturl()


def client_environment(environment, value):
    """A sidebar edit must never redirect the server's API key to another host."""
    selected = api_endpoint(value)
    trusted = api_endpoint(environment.get("OPENAI_BASE_URL") or OPENAI_ENDPOINT)
    env = {k: v for k, v in environment.items() if not k.startswith("OPENAI_")}
    env["OPENAI_BASE_URL"] = selected
    key = environment.get("OPENAI_API_KEY") if selected == trusted else None
    if selected == OPENAI_ENDPOINT and not key:
        raise ValueError("Set OPENAI_API_KEY on the Stackroom host for the OpenAI API.")
    env["OPENAI_API_KEY"] = key or "local"
    if urlsplit(selected).hostname in {"localhost", "127.0.0.1", "::1"}:
        env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"
    return env
