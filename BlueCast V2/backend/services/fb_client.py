import os, requests
GRAPH = "https://graph.facebook.com/v19.0"

def post_to_page(page_id, message, page_access_token):
    url = f"{GRAPH}/{page_id}/feed"
    resp = requests.post(url, data={"message": message, "access_token": page_access_token}, timeout=30)
    try:
        data = resp.json()
    except Exception:
        data = {"error": "invalid json", "status": resp.status_code, "text": resp.text}
    ok = resp.status_code == 200 and "id" in data
    return ok, data
