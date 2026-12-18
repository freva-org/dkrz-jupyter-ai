import asyncio
from functools import cached_property
import logging
import os
import re
from typing import Any, AsyncIterator,  Optional

import nest_asyncio
from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel, agenerate_from_stream
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field, computed_field, field_validator

from climateclaw_client import AsyncClimateClaw
from ._types import BasePrompt, Message
from ._utils import _parse_host

nest_asyncio.apply()

default_user = os.environ["USER"] if "USER" in os.environ.keys() else "test-user"
default_host = "https://gems.dkrz.de"

logger = logging.getLogger(__name__)

class ClimateClaw(BaseChatModel):

    model_id: str
    base_url: str = Field()
    user_id: str = Field(default=default_user)
    stop: str = Field(default="Generation complete")
    
    @field_validator('base_url', mode="after")
    @classmethod
    def normalize_base_url(cls, v: str):
        return _parse_host(host=v)

    @computed_field
    @cached_property
    def _client(self) -> AsyncClimateClaw:
        return AsyncClimateClaw(
            base_url=self.base_url,
            interactive_auth=False,
        )
    
    @computed_field
    @property
    def thread_id(self) -> str:
        return self._client.thread_id

    @property
    def _llm_type(self) -> str:
        return "ClimateClaw"

    def _reset(self) -> None:
        self._client.thread_id = None

    @classmethod
    def _translate_to_chat_generation_chunk(cls, message: Message) -> ChatGenerationChunk:
        return ChatGenerationChunk(message=AIMessageChunk(content=message.content))

    @classmethod
    def _translate_to_chat_generation(cls, message: Message) -> ChatGeneration:
        return ChatGeneration(message=AIMessage(content=message.content))

    def _generate(
        self,
        prompt: str,
        stop: Optional[list[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        logger.debug("Called _generate")
        return asyncio.run(self._agenerate(prompt, stop, run_manager, **kwargs))

    async def _agenerate(
        self,
        prompt: str,
        stop: Optional[list[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        try:
            stream = self._astream(prompt, stop, run_manager, thread_id=None, **kwargs)
            result = await agenerate_from_stream(stream)
        except ConnectionError as e:
            raise e from None
        return result

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:

        prompt = BasePrompt(
            messages=[
                BaseMessage(content=message.content, type=message.type) for message in messages
            ]
        )._format_messages_for_chat()
        # remove any image strings from the prompt to reduce number of tokens drastically
        prompt = re.sub(r"\(data:image/png.*", "('an image was successfully generated')", prompt)
        if not self.thread_id: await self._client.newthread()
        logger.info(f"Calling _astream with prompt: {prompt}", extra={"model": self.model_id, "thread_id": self.thread_id})
        params = {
            "input": prompt,
            "model": self.model_id,
            "store_thread": False,
        }
        stream = await self._client.prompt(
            stream = True,
            **params
        )
        async for variant, content in stream.aiter_for_markdown():
            message = Message(variant=variant, content = content)
            yield self._translate_to_chat_generation_chunk(message)
