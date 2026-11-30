import os

# Set default test environment so unit and regression tests run deterministically
# with mock provider and local isolation, independent of personal .env.local credentials.
os.environ["MODEL_PROVIDER"] = "mock"
os.environ["MODEL_NAME"] = "mock-chat"
os.environ["LLM_PRIMARY_MODEL_ID"] = "mock-chat"
os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("EMBEDDING_MODEL_ID", "hash-embedding-v1")
os.environ.setdefault("CHAT_ENGINE", "legacy")
