"""
Creates Jellyfin playlists with random episodes from multiple TV shows.
Recreated from Plex script.

Features:
 - Default "All" playlist: all unwatched episodes
 - Regular playlists: manual lists by show name
 - Tag-based playlists:
    - include: genre tags that must match
    - exclude: genre tags that must NOT match
    - exclude_shows: skip specific shows by name
    - include_shows: always include specific shows by name
    - match: "any" or "all" (for include tags)
 - Option to exclude specials (season 0)
 - Limit episodes per show, interleave order preserved

Requires: requests
"""

import random
import requests
import sys

# ================== SETTINGS ==================

JELLYFIN_URL = "http://localhost:8096"
JELLYFIN_API_KEY = "4bda49bf0f9a4583ad42ea263dc7bd48"
# If left blank, the script will attempt to use the first user found
JELLYFIN_USER_ID = ""

LIBRARY = "Shows"

# Limit episodes per show
EPISODES_PER_SHOW = 3

# Exclude specials (season 0) from playlists
EXCLUDE_SPECIALS = True

# Debug flag
DEBUG = False

# Regular playlists (manual show lists)
REGULAR_PLAYLISTS = {}

# Tag-based playlists (uses Jellyfin Genres)
TAG_PLAYLISTS = {
    "Cartoon": {
        "include": ["Animation", "Comedy"],
        "exclude": ["Anime"],
        "exclude_shows": ["Love, Death & Robots"],
        "match": "all",
    },
    "Comedy": {
        "include": ["Comedy"],
        "exclude": ["Anime", "Drama", "Animation"],
        "exclude_shows": [],
        "match": "any",
    },
    "Documentary": {
        "include": ["Documentary"],
        "exclude": [],
        "exclude_shows": [],
        "match": "any",
    },
    "Animation": {
        "include": ["Animation"],
        "exclude": ["Anime", "Comedy", "Documentary"],
        "exclude_shows": ["Higurashi: When They Cry"],
        "include_shows": ["Love, Death & Robots"],
        "match": "all",
    },
}

# ================== HELPERS ==================

SESSION = requests.Session()

def api_get(endpoint, params=None):
    url = f"{JELLYFIN_URL.rstrip('/')}/{endpoint.lstrip('/')}"
    headers = {
        "X-Emby-Token": JELLYFIN_API_KEY,
        "Accept": "application/json"
    }
    resp = SESSION.get(url, headers=headers, params=params)
    resp.raise_for_status()
    return resp.json()

def api_post(endpoint, params=None, json_data=None):
    url = f"{JELLYFIN_URL.rstrip('/')}/{endpoint.lstrip('/')}"
    headers = {
        "X-Emby-Token": JELLYFIN_API_KEY,
        "Accept": "application/json"
    }
    resp = SESSION.post(url, headers=headers, params=params, json=json_data)
    resp.raise_for_status()
    return resp.json() if resp.content else None

def api_delete(endpoint):
    url = f"{JELLYFIN_URL.rstrip('/')}/{endpoint.lstrip('/')}"
    headers = {
        "X-Emby-Token": JELLYFIN_API_KEY
    }
    resp = SESSION.delete(url, headers=headers)
    resp.raise_for_status()

def interleave(*args):
    """Randomly interleave multiple lists while preserving order within each list."""
    iters = sum(([iter(arg)] * len(arg) for arg in args), [])
    random.shuffle(iters)
    return list(map(next, iters))

def _normalize(s):
    """Normalize strings for comparison (lowercase, strip)."""
    return str(s).strip().lower()

def get_unwatched_episodes(series_id, user_id, limit):
    """Get up to `limit` unwatched episodes of a show, excluding specials if enabled."""
    params = {
        "ParentId": series_id,
        "IsPlayed": False,
        "IncludeItemTypes": "Episode",
        "Recursive": True,
        "SortBy": "SortName",
        "SortOrder": "Ascending",
        "Fields": "Path,IndexNumber,ParentIndexNumber"
    }
    
    data = api_get(f"/Users/{user_id}/Items", params=params)
    eps = data.get("Items", [])

    if EXCLUDE_SPECIALS:
        # Season 0 is specials in Jellyfin too (ParentIndexNumber is season number)
        eps = [ep for ep in eps if ep.get("ParentIndexNumber") != 0]

    return eps[:limit] if eps else []

def create_playlist(user_id, title, items):
    """Create (or replace) a Jellyfin playlist with interleaved unwatched episodes."""
    episode_ids = []
    for show in items:
        eps = get_unwatched_episodes(show["Id"], user_id, EPISODES_PER_SHOW)
        if eps:
            episode_ids.append([ep["Id"] for ep in eps])

    if not episode_ids:
        print(f"No unwatched episodes for playlist: {title}")
        return

    shuffled_ids = interleave(*episode_ids)

    # Find existing playlist by name
    existing = api_get(f"/Users/{user_id}/Items", params={
        "IncludeItemTypes": "Playlist",
        "Recursive": True,
        "SearchTerm": title
    })
    
    for item in existing.get("Items", []):
        if item["Name"] == title:
            if DEBUG:
                print(f"[DEBUG] Deleting existing playlist: {title} ({item['Id']})")
            api_delete(f"/Items/{item['Id']}")

    # Create new playlist
    # POST /Playlists?name=...&ids=...&userId=...
    params = {
        "Name": title,
        "Ids": ",".join(shuffled_ids),
        "UserId": user_id
    }
    api_post("/Playlists", params=params)
    print(f"Created playlist: {title} ({len(shuffled_ids)} episodes)")

def matches_tags(show, include=None, exclude=None, exclude_shows=None, include_shows=None, mode="any"):
    """Check if a show matches include/exclude genre rules, exclude_shows, or include_shows."""
    include = {_normalize(x) for x in (include or [])}
    exclude = {_normalize(x) for x in (exclude or [])}
    exclude_shows = {_normalize(x) for x in (exclude_shows or [])}
    include_shows = {_normalize(x) for x in (include_shows or [])}

    show_title = _normalize(show["Name"])
    show_tags = {_normalize(g) for g in show.get("Genres", [])}

    if DEBUG:
        print(f"[DEBUG] Checking show: {show['Name']}")
        print(f"        Genres: {sorted(show_tags)}")
        print(f"        Include: {sorted(include)} | Exclude: {sorted(exclude)}")
        print(f"        Exclude shows: {sorted(exclude_shows)} | Include shows: {sorted(include_shows)}")

    # Always include by name
    if show_title in include_shows:
        if DEBUG:
            print("        -> Included (force include by name)")
        return True

    # Exclude by name
    if show_title in exclude_shows:
        if DEBUG:
            print("        -> Excluded (by name)")
        return False

    # Exclude by genre
    if show_tags & exclude:
        if DEBUG:
            print(f"        -> Excluded (by genre match: {show_tags & exclude})")
        return False

    # If no include filter, accept everything
    if not include:
        if DEBUG:
            print("        -> Included (no include filter)")
        return True

    # Match logic
    if mode == "all":
        result = include.issubset(show_tags)
    else:  # "any"
        result = bool(show_tags & include)

    if DEBUG:
        print(f"        -> {'Included' if result else 'Excluded'} (mode={mode})")

    return result

def main():
    global JELLYFIN_USER_ID
    
    if not JELLYFIN_API_KEY or JELLYFIN_API_KEY == "YOUR_API_KEY_HERE":
        print("Error: JELLYFIN_API_KEY not set.")
        sys.exit(1)

    try:
        # Get User ID if not provided
        if not JELLYFIN_USER_ID:
            users = api_get("/Users")
            if not users:
                print("Error: No users found on Jellyfin server.")
                sys.exit(1)
            JELLYFIN_USER_ID = users[0]["Id"]
            if DEBUG:
                print(f"[DEBUG] Using User ID: {JELLYFIN_USER_ID} ({users[0]['Name']})")

        # Get Library (Collection) ID
        views = api_get(f"/Users/{JELLYFIN_USER_ID}/Views")
        library_id = None
        for view in views.get("Items", []):
            if view["Name"] == LIBRARY:
                library_id = view["Id"]
                break
        
        if not library_id:
            print(f"Error: Library '{LIBRARY}' not found.")
            sys.exit(1)

        # Get all Series in library
        series_data = api_get(f"/Users/{JELLYFIN_USER_ID}/Items", params={
            "ParentId": library_id,
            "IncludeItemTypes": "Series",
            "Recursive": True,
            "Fields": "Genres"
        })
        all_series = series_data.get("Items", [])

        # 1. Default "All" playlist
        create_playlist(JELLYFIN_USER_ID, "All", all_series)

        # 2. Regular playlists (manual lists)
        for title, show_list in REGULAR_PLAYLISTS.items():
            normalized_list = [_normalize(s) for s in show_list]
            shows = [s for s in all_series if _normalize(s["Name"]) in normalized_list]
            if shows:
                create_playlist(JELLYFIN_USER_ID, title, shows)
            else:
                print(f"No shows found for regular list: {title}")

        # 3. Tag-based playlists
        for title, cfg in TAG_PLAYLISTS.items():
            include = cfg.get("include", [])
            exclude = cfg.get("exclude", [])
            exclude_shows = cfg.get("exclude_shows", [])
            include_shows = cfg.get("include_shows", [])
            mode = cfg.get("match", "any").lower()

            if DEBUG:
                print(f"\n[DEBUG] Building playlist: {title}")

            filtered = [
                s for s in all_series
                if matches_tags(s, include, exclude, exclude_shows, include_shows, mode)
            ]

            if filtered:
                create_playlist(JELLYFIN_USER_ID, title, filtered)
            else:
                print(f"No shows found for playlist: {title}")

    except requests.exceptions.RequestException as e:
        print(f"API Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
