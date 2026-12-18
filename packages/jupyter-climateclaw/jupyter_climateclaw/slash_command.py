import logging

from jupyter_ai.chat_handlers.base import BaseChatHandler, SlashCommandRoutingType
from jupyter_ai.models import HumanChatMessage
from langchain_core.utils import get_from_env
from py_oidc_auth_client import AuthIdentity, Config, Grant, DeviceFlow, TokenStore, Token

from ._utils import _parse_host

logger = logging.getLogger(__name__)

class LoginSlashCommand(BaseChatHandler):
    """
    A slash command implementation that lets the user login via OAuth2 Device flow.
    """

    id = "login"
    name = "Login"
    help = "A command that lets the user login via OAuth2"
    routing_type = SlashCommandRoutingType(slash_id="login")
    uses_llm = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    async def process_message(self, message: HumanChatMessage):
        lm_provider_params = self.config_manager.lm_provider_params or {}
        base_url = _parse_host(lm_provider_params.get("climateclaw_base_url", "https://gems.dkrz.de"))
        auth_url = f"{base_url}/api/freva-nextgen"
        auth_config = Config(
            host=auth_url,
            app_name = "climateclaw-client",
            scopes=("openid",),
        )
        device_flow = DeviceFlow(config=auth_config, interactive=False, timeout=120)
        auth_identity = AuthIdentity(
                    host=f"{base_url}/api/freva-nextgen", backend="oidc", grant=Grant.DEVICE_CODE, scopes=("openid",)
                )
        token_store_path = get_from_env(
            key="freva_token_file",
            env_key="FREVA_TOKEN_FILE",
            default="",
        )
        freva_token_store = TokenStore(
                                    path=token_store_path,
                                    app_name="climateclaw-client"
        )
        code = await device_flow.get_device_code()
        uri = code["uri"]
        self.reply(response=f"Click [here]({uri}) to log in.", human_msg=message)
        with self.pending("Waiting for login to complete", message) as pending_message:
            try:
                token: Token = await device_flow.poll(
                    device_code=code["device_code"], interval=code["interval"]
                )
                freva_token_store.put(identity=auth_identity, token = token)
                response = "Login successful! You can now use the ClimateClaw provider."

            except Exception as e:
                response = "Error encountered during login. Please try again later."
                logger.error(f"Error encountered during login: {e}")
            self.reply(response=response, human_msg=message)

    async def handle_exc(self, e: Exception, message: HumanChatMessage):
        """
        Handles an exception raised by `self.process_message()`. A default
        implementation is provided, however chat handlers (subclasses) should
        implement this method to provide a more helpful error response.
        """
        await self._default_handle_exc(e, message)
