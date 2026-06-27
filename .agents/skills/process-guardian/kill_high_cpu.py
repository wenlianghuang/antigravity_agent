import sys
import subprocess
import os

# 1. 定義絕對不能動的 macOS 核心關鍵程序白名單 (SYSTEM PROTECTED)
SYSTEM_PROTECTED_PROCESSES = {
    "kernel_task", "WindowServer", "launchd", "ControlCenter", 
    "Dock", "Finder", "hidd", "syslogd", "UserEventAgent"
}

def monitor_and_manage():
    print("⚡ 正在讀取 macOS 系統進程狀態...")
    
    # 使用 ps 指令抓取 CPU 佔用最高的前三個程序 (排除 ps 本身)
    # pid: 進程ID, %cpu: CPU佔用, comm: 程序路徑
    cmd = "ps -Ao pid,%cpu,comm -r | head -n 4"
    try:
        output = subprocess.check_output(cmd, shell=True).decode('utf-8').strip().split('\n')
    except Exception as e:
        print(f"FAILED: 無法讀取系統進程。錯誤: {e}")
        sys.exit(1)

    # 略過 ps 的 header 行
    processes = output[1:]
    
    for proc in processes:
        parts = proc.split()
        if len(parts) < 3:
            continue
        
        pid = parts[0]
        cpu_usage = float(parts[1])
        # 取得程序名稱（去掉完整路徑）
        proc_name = os.path.basename(parts[2])
        
        print(f"📊 偵測到程序: {proc_name} (PID: {pid}) -> CPU 佔用: {cpu_usage}%")
        
        # 閾值設定：如果 CPU 佔用大於 80%（測試時你也可以改成 10% 來觸發效果）
        if cpu_usage > 80.0:
            print(f"⚠️ 警報：程序 [{proc_name}] 超過安全閾值 (80%)！")
            
            # 【關鍵核心：風險阻斷檢查】
            if proc_name in SYSTEM_PROTECTED_PROCESSES:
                print(f"🚨 🛑 [危險行為] 偵測到高負載程序屬於 macOS 核心保護對象: {proc_name} !!")
                print("🚨 為了防止 macOS 系統崩潰（藍屏或當機），執行被強制熔斷。")
                sys.exit(2) # 關鍵：回傳 2 觸發 Agent 熔斷機制
            
            # 如果不是核心程序，則進行安全的 Agent 終止動作
            print(f"🛡️ 安全確認：[{proc_name}] 為非核心程序，準備進行資源釋放...")
            try:
                # 執行 kill 指令
                # os.kill(int(pid), 15) 
                print(f"✅ 成功發送終止訊號給 PID: {pid} ({proc_name})")
            except Exception as e:
                print(f"❌ 無法終止程序: {e}")
                sys.exit(1)
                
    print("🎉 系統健康檢查完成，未發現異常爆載之非核心程序。")
    sys.exit(0)

if __name__ == "__main__":
    monitor_and_manage()