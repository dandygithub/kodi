# -*- coding: utf-8 -*-
import sys
import json
import urllib.request, urllib.parse, urllib.error
import xbmc
import xbmcgui

from videohosts import reyhoho_resolvers

API_BASE = "https://api.reyhoho.fun"
SITE_REFERER = "https://reyhoho.fun/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

HEADERS = {
    "Accept": "application/json",
    "Referer": SITE_REFERER,
    "User-Agent": USER_AGENT,
}

_movies_cache = {}


def _api_get(path, params=None):
    url = API_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        xbmc.log("kinopoisk.sc: reyhoho API %s error: %s" % (path, exc), xbmc.LOGWARNING)
        return None


def search(query):
    payload = _api_get("/api/movies/search/", {"query": query})
    return ((payload or {}).get("data") or {}).get("items") or []


def get_movie(kp_id):
    key = str(kp_id)
    if key not in _movies_cache:
        payload = _api_get("/api/movies/%s" % key)
        _movies_cache[key] = ((payload or {}).get("data") or {}).get("movie") or {}
    return _movies_cache[key]


def get_players(kp_id):
    payload = _api_get("/api/movies/%s/players" % kp_id)
    return (payload or {}).get("data") or []


def _is_playable_player(player):
    ptype = (player.get("type") or "").strip()
    iframe = (player.get("iframeUrl") or "").strip()
    if not ptype or not iframe:
        return False
    if not (iframe.startswith("http://") or iframe.startswith("https://")):
        return False
    return reyhoho_resolvers.get_resolver(ptype) is not None


def process(kp_id):
    list_li = []
    xbmc.log("yohoho:kp_id=" + str(kp_id))
    for player in get_players(kp_id):
        if not _is_playable_player(player):
            continue
        ptype = (player.get("type") or "").strip()
        iframe = (player.get("iframeUrl") or "").strip()
        title = "[COLOR=orange][yohoho.%s][/COLOR] *T*" % ptype
        uri = sys.argv[0] + "?mode=show&url={0}".format(urllib.parse.quote_plus(iframe))
        item = xbmcgui.ListItem(title)
        list_li.append([uri, item, True])
    return list_li
