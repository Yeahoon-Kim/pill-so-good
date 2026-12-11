"""The Deep Agent: system prompt, tools, human approval on write tools, checkpointer for pause/resume."""
from __future__ import annotations

import os

from deepagents import GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent, register_harness_profile
from deepagents._models import get_model_identifier, get_model_provider
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver

from .prompts import SYSTEM_PROMPT
from .tools import INTERRUPT_TOOLS, Context, make_tools

DEFAULT_MODEL = "anthropic:claude-haiku-5-5"
# Built-in file tools and the general-purpose subagent are not needed here: all data comes from our read tools, and
# a second agent would only add tokens. `write_todos` (planning) stays.
EXCLUDED = frozenset({"ls", "read_file", "write_file", "edit_file", "glob", "grep", "execute"})


class MissingKeyError(RuntimeError):
    """The chosen model needs an API key that is not set (message says what to do)."""


def load_model(name: str | None = None) -> BaseChatModel:
    """AGENT_MODEL env (default Haiku). 'stub' = the offline rule-based model (no API key, used by tests).

    No temperature / top_p / thinking settings are sent: current Claude models use their defaults.
    """
    # The project's .env wins over variables inherited from whatever launched us
    # (e.g. an IDE/preview that carries its own ANTHROPIC_API_KEY).
    load_dotenv(override=True)
    if os.getenv("AGENT_NO_TRACE"):          # tests: never send traces to LangSmith, whatever .env says
        os.environ["LANGSMITH_TRACING"] = "false"
    name = name or os.getenv("AGENT_MODEL") or DEFAULT_MODEL
    if name == "stub":
        from .stub_model import RuleBasedChatModel
        return RuleBasedChatModel()
    if name.startswith(("anthropic:", "claude")) and not os.getenv("ANTHROPIC_API_KEY"):
        raise MissingKeyError(
            f"모델 '{name}'에는 ANTHROPIC_API_KEY가 필요한데 없습니다. 키 없이 돌리려면 --model stub 을 붙이세요"
            "(규칙 모델, 같은 시나리오·같은 판정 형식). 실제 모델을 쓰려면 .env.example 을 .env 로 복사하고 "
            "ANTHROPIC_API_KEY= 뒤에 키를 적으세요.")
    return init_chat_model(name, max_tokens=4096)


def model_label(model: BaseChatModel) -> str:
    return f"{get_model_provider(model)}:{get_model_identifier(model)}"


def build_agent(ctx: Context, model: BaseChatModel, checkpointer=None):
    register_harness_profile(model_label(model), HarnessProfile(
        excluded_tools=EXCLUDED, general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))
    return create_deep_agent(
        model=model,
        tools=make_tools(ctx),
        system_prompt=SYSTEM_PROMPT,
        interrupt_on={name: {"allowed_decisions": ["approve", "reject"]} for name in INTERRUPT_TOOLS},
        checkpointer=checkpointer or InMemorySaver(),
        name="supplement-assistant",
    )
