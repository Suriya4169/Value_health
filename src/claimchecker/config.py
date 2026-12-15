import os
from dotenv import load_dotenv
load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
GIT_SHA = os.getenv("GIT_SHA", "dev")
MODEL_VERSION = os.getenv("MODEL_VERSION", "rules-v0")
