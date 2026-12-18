import os
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_NAME = os.getenv("BOT_NAME", "ARES").strip() or "ARES"
MAX_DOWNLOAD_MB = max(5, int(os.getenv("MAX_DOWNLOAD_MB", "45")))
