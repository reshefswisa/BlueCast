import os, tweepy

API_KEY = os.getenv("X_API_KEY")
API_SECRET = os.getenv("X_API_SECRET")
BEARER = os.getenv("X_BEARER_TOKEN")  # optional for reading (v2)

def get_api_oauth1(user_access_token=None, user_access_secret=None):
    if not (API_KEY and API_SECRET and user_access_token and user_access_secret):
        return None
    auth = tweepy.OAuth1UserHandler(API_KEY, API_SECRET, user_access_token, user_access_secret)
    return tweepy.API(auth, wait_on_rate_limit=True)

def get_client_v2():
    if not BEARER:
        return None
    return tweepy.Client(bearer_token=BEARER, wait_on_rate_limit=True)

def fetch_recent_by_handles(handles, max_per_handle=3):
    cli = get_client_v2()
    out = []
    if not cli:
        return out
    for h in handles:
        try:
            users = cli.get_users(usernames=[h], user_fields=["username"])
            if not users.data:
                continue
            uid = users.data[0].id
            tw = cli.get_users_tweets(id=uid, max_results=max_per_handle, tweet_fields=["lang","text","created_at"])
            if tw and tw.data:
                for t in tw.data:
                    out.append({
                        "provider": "x",
                        "handle": h,
                        "id": str(t.id),
                        "text": t.text,
                        "lang": getattr(t, "lang", None),
                        "url": f"https://x.com/{h}/status/{t.id}"
                    })
        except Exception as e:
            print(f"[x_client] fetch error @{h}: {e}")
    return out
