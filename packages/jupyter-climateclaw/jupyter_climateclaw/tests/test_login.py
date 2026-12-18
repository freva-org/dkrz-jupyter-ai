"""/login must save the token where the ClimateClaw chat client looks for it.

Runs the real /login handler and the real climateclaw_client token handling;
only the auth server's endpoints are faked.
"""

import asyncio
import contextlib
import socket
import sys
import types

import pytest

HOST = "https://gems.dkrz.de"


@pytest.fixture
def login_server(monkeypatch, tmp_path):
    import py_oidc_auth_client.token_store as token_store
    from py_oidc_auth_client.backends import PyOIDCAuth

    # isolated token store on every platform, no DNS lookups
    def cache_path(app_name, *args, **kwargs):
        path = tmp_path / "cache" / app_name
        path.mkdir(parents=True, exist_ok=True)
        return path

    monkeypatch.setattr(token_store, "user_cache_path", cache_path)
    monkeypatch.delenv("FREVA_TOKEN_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostbyname", lambda host: "127.0.0.1")

    async def device_authorization(self, *args, **kwargs):
        return {
            "device_code": "dc",
            "user_code": "X",
            "verification_uri": f"{HOST}/device",
            "verification_uri_complete": f"{HOST}/device?code=X",
            "interval": 0,
            "expires_in": 600,
        }

    async def get_device_token(self, device_code):
        return {
            "access_token": "from-login",
            "refresh_token": "refresh",
            "token_type": "Bearer",
            "expires_in": 3600,
            "refresh_expires_in": 86400,
        }

    monkeypatch.setattr(PyOIDCAuth, "device_authorization", device_authorization)
    monkeypatch.setattr(PyOIDCAuth, "get_device_token", get_device_token)

    # jupyter_ai is only needed for the handler base class
    try:
        import jupyter_ai.chat_handlers.base  # noqa: F401
    except ImportError:
        base = types.ModuleType("jupyter_ai.chat_handlers.base")
        base.BaseChatHandler = type("BaseChatHandler", (), {})
        base.SlashCommandRoutingType = lambda **kw: kw
        models = types.ModuleType("jupyter_ai.models")
        models.HumanChatMessage = object
        for name, mod in {
            "jupyter_ai": types.ModuleType("jupyter_ai"),
            "jupyter_ai.chat_handlers": types.ModuleType("jupyter_ai.chat_handlers"),
            "jupyter_ai.chat_handlers.base": base,
            "jupyter_ai.models": models,
        }.items():
            monkeypatch.setitem(sys.modules, name, mod)
        monkeypatch.delitem(sys.modules, "jupyter_climateclaw.slash_command", raising=False)


def _run_login():
    from jupyter_climateclaw.slash_command import LoginSlashCommand

    replies = []
    handler = LoginSlashCommand.__new__(LoginSlashCommand)
    handler.config_manager = types.SimpleNamespace(lm_provider_params={})
    handler.reply = lambda response, human_msg=None: replies.append(response)
    handler.pending = lambda *args, **kwargs: contextlib.nullcontext()
    asyncio.run(handler.process_message(None))
    return replies[-1]


def test_chat_finds_token_saved_by_login(login_server):
    from climateclaw_client._auth import TokenAuth
    from climateclaw_client._base_client import BaseClient

    from jupyter_climateclaw._utils import _parse_host

    assert _run_login().startswith("Login successful")

    # the token handler AsyncClimateClaw(base_url=..., interactive_auth=False)
    # builds for the chat (see llm.py)
    chat_auth = TokenAuth(
        base_url=BaseClient._validate_base_url(_parse_host(HOST)),
        store_path="",
        interactive=False,
    )
    assert chat_auth.get_auth_headers() == {"Authorization": "Bearer from-login"}
