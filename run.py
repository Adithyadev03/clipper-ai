"""Launch the ClipperAI application."""

import sys
import asyncio
import uvicorn
from backend.config import HOST, PORT

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    uvicorn.run("backend.main:app", host=HOST, port=PORT, reload=False, loop="asyncio")
