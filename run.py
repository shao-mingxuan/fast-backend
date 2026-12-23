"""Nexus Admin Backend - FastAPI 入口"""

import os

import uvicorn

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "3001")),
        reload=os.getenv("RELOAD", "0") == "1",
    )
