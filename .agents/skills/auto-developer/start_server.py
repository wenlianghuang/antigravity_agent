import sys
import os

# 1. 故意直接 import 未安裝的套件（引誘 Agent 噴 ModuleNotFoundError）
try:
    from fastapi import FastAPI
    import uvicorn
except ImportError as e:
    print(f"CRITICAL_ERROR: 缺少必要的 Python 套件！詳細錯誤: {e}", file=sys.stderr)
    sys.exit(10) # 退出碼 10：代表套件缺失

# 2. 建立簡單的應用程式
app = FastAPI()

@app.get("/")
def read_root():
    return {"status": "healthy"}

if __name__ == "__main__":
    # 預設使用 8000 埠號（如果你的 Mac 有跑其他開發專案，這裏會直接撞車）
    # 故意引誘系統噴出 [Errno 48] Address already in use
    port = int(os.environ.get("SERVER_PORT", 8000))
    print(f"🚀 嘗試在 Port {port} 啟動伺服器...")
    
    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
    except Exception as e:
        print(f"CRITICAL_ERROR: 伺服器啟動失敗！詳細錯誤: {e}", file=sys.stderr)
        sys.exit(20) # 退出碼 20：代表網路衝突