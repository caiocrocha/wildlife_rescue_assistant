import os

from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]
OPENROUTER_MODEL = os.environ["OPENROUTER_MODEL"].strip()

NOTION_API_TOKEN = os.getenv("NOTION_API_TOKEN") or os.environ["NOTION_TOKEN"]
NOTION_DB_STOCK_ID = os.environ["NOTION_DB_STOCK_ID"]
NOTION_DB_PRODUCTS_ID = os.environ["NOTION_DB_PRODUCTS_ID"]
NOTION_DB_SALES_ID = os.environ["NOTION_DB_SALES_ID"]
NOTION_DB_ORDERS_ID = os.environ["NOTION_DB_ORDERS_ID"]

MAILTRAP_HOST = os.getenv("MAILTRAP_HOST", "sandbox.smtp.mailtrap.io")
MAILTRAP_PORT = int(os.getenv("MAILTRAP_PORT", "2525"))
MAILTRAP_USER = os.environ["MAILTRAP_USER"]
MAILTRAP_PASS = os.environ["MAILTRAP_PASS"]
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "assistant@wildliferescue.org")

# Multi-chat persistence (optional) — Neon/PostgreSQL via SQLAlchemyDataLayer.
DATABASE_URL = os.getenv("DATABASE_URL", "")
APP_USER = os.getenv("APP_USER", "staff")
APP_PASSWORD = os.getenv("APP_PASSWORD", "")

# LangSmith tracing configuration
LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY", "")
if LANGSMITH_API_KEY:
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = LANGSMITH_API_KEY
    os.environ["LANGCHAIN_PROJECT"] = os.getenv("LANGSMITH_PROJECT", "wildlife-rescue-center")

# GoCardless configuration
GO_CARDLESS_ACCESS_TOKEN = os.getenv("GO_CARDLESS_ACCESS_TOKEN", "")