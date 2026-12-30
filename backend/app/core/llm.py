import os


LLAMA_URL = os.getenv("QA_LLM_BASE_URL", "https://172.23.45.254:4244/v1").rstrip("/")
CHAT_MODEL = os.getenv("QA_QUALTRACK_MODEL_ALIAS", "RUDRA")
VISION_MODEL = os.getenv("QA_LLM_MODEL", "RUDRA")


def tls_verify():
    return os.getenv("QA_LLM_TLS_VERIFY", "1") != "0"
