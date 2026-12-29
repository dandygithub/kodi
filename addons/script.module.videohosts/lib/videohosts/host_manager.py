import urllib.request, urllib.parse, urllib.error, urllib.request, urllib.error, urllib.parse
import json
import re
import socket
import xbmc
import xbmcgui
import xbmcaddon
import XbmcHelpers
common = XbmcHelpers

from . import collaps
from . import iframe
from . import videocdn
from . import hdvb
from . import reyhoho_resolvers as rey

socket.setdefaulttimeout(120)

ID = 'script.module.videohosts'
ADDON = xbmcaddon.Addon(ID)

def select_vhost(hm):
    if len(hm) > 1:
        dialog = xbmcgui.Dialog()
        index_ = dialog.select("Select videohost", list(hm))
        if int(index_) < 0:
            index_ = -1    
    else:
        index_ = 0
    if index_ == -1:
        return None
    else:    
        return list(hm)[index_]

def get_playlist_by_vhost(vhost, iframe):
    try:
        if vhost == "HDVB":
            return hdvb.get_playlist(iframe)
        elif vhost == "COLLAPS":
            return collaps.get_playlist(iframe)
        elif vhost == "VIDEOCDN":
            return videocdn.get_playlist(iframe)
        elif vhost == "VIDEOFRAME":
            return iframe.get_playlist(iframe)
        else:
            return None, None, None, None
    except:
        return None, None, None, None

def get_iframes(data):
    iframes = common.parseDOM(data, "iframe", ret="src")
    if len(iframes) == 0:
        iframes = common.parseDOM(data, "li", ret="data-iframe")
    return iframes

def get_playlist(data):
    manifest_links = {}
    iframes_hm = {} 
    subtitles = None
    season = None
    episode = None
    mode = ADDON.getSetting("mode")
    preferred = ADDON.getSetting("preferred")

    iframes = get_iframes(data)
    
    for item in iframes:
        if re.search("vid\d+", item):
            iframes_hm["HDVB"] = item
        elif re.search("api\d+", item):
            iframes_hm["COLLAPS"] = item
        elif "kinokong" in item:
            iframes_hm["VIDEOCDN"] = item
        elif "videoframe" in item:
            iframes_hm["VIDEOFRAME"] = item

    xbmc.log("hm=" + repr(iframes_hm))

    if mode == "preferred":
        test = None
        try:
            test = iframes_hm[preferred]
        except:
            pass
        if test:
            return get_playlist_by_vhost(preferred, iframes_hm[preferred])        
        else:
            mode = "auto"

    if mode == "auto":
        for k, v in list(iframes_hm.items()):
            if manifest_links and (len(manifest_links) > 0):
               break 
            manifest_links, subtitles, season, episode = get_playlist_by_vhost(k, v)
    else:
        vhost = select_vhost(iframes_hm)
        if vhost:
            manifest_links, subtitles, season, episode = get_playlist_by_vhost(vhost, iframes_hm[vhost])

    return manifest_links, subtitles, season, episode


REYHOHO_ORDER = ('alloha', 'veoveo', 'collaps')


def _reyhoho_preferred():
    try:
        mode = ADDON.getSetting('mode')
        if mode == 'preferred':
            preferred = (ADDON.getSetting('preferred') or '').lower()
            if preferred in REYHOHO_ORDER:
                return preferred
    except Exception:
        pass
    return None


def set_reyhoho_referer(referer):
    if referer:
        if not referer.endswith('/'):
            referer += '/'
        rey.SITE_REFERER = referer


def _reyhoho_player_dict(player):
    if player is None:
        return None
    return {'type': player.type, 'iframeUrl': player.url}


def _reyhoho_parts(player):
    if isinstance(player, dict):
        return (
            (player.get('type') or '').strip(),
            (player.get('iframeUrl') or '').strip(),
        )
    ptype = getattr(player, 'type', '') or ''
    url = getattr(player, 'url', '') or ''
    return ptype.strip(), url.strip()


def get_reyhoho_seasons(player, referer=None):
    set_reyhoho_referer(referer)
    ptype, url = _reyhoho_parts(player)
    resolver = rey.get_resolver(ptype)
    if not resolver:
        return []
    try:
        return resolver.seasons(rey.Player(ptype, url))
    except Exception:
        return []


def get_reyhoho_streams(
    player, season=None, episode=None, quality=None, referer=None,
    with_subtitles=True
):
    set_reyhoho_referer(referer)
    ptype, url = _reyhoho_parts(player)
    resolver = rey.get_resolver(ptype)
    if not resolver:
        return []
    try:
        return resolver.resolve(
            rey.Player(ptype, url),
            season=season,
            episode=episode,
            quality=quality,
            with_subtitles=with_subtitles,
        )
    except Exception:
        return []


def resolve_reyhoho_players(
    players, preferred=None, season=None, episode=None,
    quality=None, referer=None, log=None, with_subtitles=True
):
    set_reyhoho_referer(referer)
    parsed = rey.parse_players(players or [])
    if preferred is None:
        preferred = _reyhoho_preferred()
    streams, player, errors = rey.resolve_with_fallback(
        parsed,
        preferred=preferred,
        season=season,
        episode=episode,
        quality=quality,
        log=log,
        with_subtitles=with_subtitles,
    )
    return streams or [], _reyhoho_player_dict(player), errors


def get_reyhoho_seasons_with_fallback(
    players, preferred=None, referer=None, log=None
):
    set_reyhoho_referer(referer)
    parsed = rey.parse_players(players or [])
    if preferred is None:
        preferred = _reyhoho_preferred()
    seasons, player, errors = rey.seasons_with_fallback(
        parsed, preferred=preferred, log=log
    )
    return seasons or [], _reyhoho_player_dict(player), errors


def order_reyhoho_players(players, preferred=None):
    parsed = rey.parse_players(players or [])
    if preferred is None:
        preferred = _reyhoho_preferred()
    ordered = rey.order_players(parsed, preferred=preferred)
    return [
        {'type': player.type, 'iframeUrl': player.url}
        for player in ordered
    ] 
    