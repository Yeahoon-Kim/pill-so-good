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
from .tools import WRITE_TOOLS, Context, make_tools

DEFAULT_MODEL = "anthropic:claude-haiku-5-5"
# Built-in file tools and the general-purpose subagent are not needed here: all data comes from our read tools, and
# a second agent would only add tokens. `write_todos` (planning) stays.
EXCLUDED = frozenset({"ls", "read_file", "write_file", "edit_file", "glob", "grep", "execute"})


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
        interrupt_on={name: {"allowed_decisions": ["approve", "reject"]} for name in WRITE_TOOLS},
        checkpointer=checkpointer or InMemorySaver(),
        name="supplement-assistant",
    )
