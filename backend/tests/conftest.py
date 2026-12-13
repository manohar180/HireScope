import os

# Keep optional tracing integrations offline even on a developer's configured machine.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
