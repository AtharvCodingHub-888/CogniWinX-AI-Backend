import os
import sys
import uvicorn

sys.path.insert(0, r"d:\MY _PROJECTS\CogniWinX AI\backend")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("src.app:app", host="0.0.0.0", port=port, log_level="info")
