from dotenv import load_dotenv
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

print("API URL:", os.getenv("LLM_API_URL"))
print("MODEL:", os.getenv("LLM_MODEL"))
print("API KEY FOUND:", bool(os.getenv("LLM_API_KEY")))