# .agents/skills/url-checker/check_url.py
import sys
import urllib.request

def check_site(url):
    try:
        # 設定 5 秒超時
        headers = {'User-Agent': 'Mozilla/5.0'}
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.getcode() == 200:
                print(f"SUCCESS: {url} is online.")
                sys.exit(0) # 成功，回傳 0
    except Exception as e:
        print(f"FAILED: {url} cannot be reached. Error: {e}")
        sys.exit(1) # 失敗，回傳 1

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Error: No URL provided.")
        sys.exit(1)
    check_site(sys.argv[1])