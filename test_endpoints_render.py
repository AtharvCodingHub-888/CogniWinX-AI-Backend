import urllib.request
import json
import time

def test_endpoint(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            status = response.getcode()
            body = response.read().decode('utf-8')
            try:
                body = json.loads(body)
            except:
                pass
            print(f"[{status}] {method} {url} -> SUCCESS")
            return status
    except urllib.error.HTTPError as e:
        print(f"[{e.code}] {method} {url} -> HTTPError")
        return e.code
    except Exception as e:
        print(f"[ERR] {method} {url} -> {e}")
        return None

if __name__ == "__main__":
    base = "http://127.0.0.1:8000"
    
    test_endpoint(f"{base}/health")
    test_endpoint(f"{base}/ready")
    test_endpoint(f"{base}/api/v1/analytics/stats")
    test_endpoint(f"{base}/api/v1/graph/schema")
    test_endpoint(f"{base}/api/v1/upload", method="OPTIONS")
    test_endpoint(f"{base}/api/v1/query", method="OPTIONS")
