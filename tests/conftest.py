"""Tests run offline: no LangSmith uploads even when .env turns tracing on."""
import os

os.environ["AGENT_NO_TRACE"] = "1"
os.environ["LANGSMITH_TRACING"] = "false"
