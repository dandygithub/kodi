import os
import sys
import base64
import json
import urllib.request, urllib.parse, urllib.error, urllib.request, urllib.error, urllib.parse
import re
import socket
import xbmc
import xbmcplugin
import xbmcgui
import xbmcaddon
from operator import itemgetter
import XbmcHelpers
common = XbmcHelpers

import resources.lib.search as search
import resources.lib.sc_yohoho as sc_yohoho

import resources.lib.hdgo as hdgo
import resources.lib.videoframe as videoframe
import resources.lib.hdbaza as hdbaza

from videohosts import iframe
from videohosts import videocdn
from videohosts import hdvb
from videohosts import collaps
from videohosts import host_manager

socket.setdefaulttimeout(120)

HANDLE = int(sys.argv[1])
ID = 'context.dandy.kinopoisk.sc'
ADDON = xbmcaddon.Addon(ID)
PATH = ADDON.getAddonInfo('path')

EXT_SEARCH = ADDON.getSetting('ext_search') if ADDON.getSetting('ext_search') else "false"

PARAMS = None
MODE = None

def get_media_title(kp_id, media_title):
    if not kp_id:
        return media_title

    media_title_ = media_title if media_title else ("<" + kp_id + ">")

    movie = sc_yohoho.get_movie(kp_id)
    title = movie.get("title") or {}
    name = title.get("russian") or title.get("original")
    if name:
        media_title_ = name
    return replace_(media_title_)


def get_media_image(kp_id):
    movie = sc_yohoho.get_movie(kp_id)
    poster = ((movie.get("gallery") or {}).get("posterUrl") or "").strip()
    if poster:
        return poster
    return "https://st.kp.yandex.net/images/film_big/" + kp_id + ".jpg"

def _year_from_title(orig_title):
    if not orig_title:
        return None
    match = re.search(r"[([]([12][90]\d\d)[])]", orig_title)
    return match.group(1) if match else None


def search_kp_id(media_title, mode, year=None):
    media = []
    media_titles = []

    items = sc_yohoho.search(media_title)
    if year:
        year_matched = [
            item for item in items
            if str(item.get("year") or "") == str(year)
        ]
        if year_matched:
            items = year_matched

    for item in items:
        kp_id = item.get("kinopoiskId") or item.get("id")
        if not kp_id:
            continue
        title_info = item.get("title") or {}
        title = title_info.get("russian") or title_info.get("original") or ""
        item_year = item.get("year") or ""
        media_type = item.get("type") or ""
        media.append(str(kp_id))
        media_titles.append(replace_("%s (%s) [%s]" % (title, item_year, media_type)))

    ret = 0
    if len(media) > 0:
        if len(media) > 1:
            ret = xbmcgui.Dialog().select("Select media", media_titles)
        if ret >= 0:
            return media[ret]
        else:
            return None
    else:
        show_message("Not found media")
        return None

def get_user_input_id():
    dialog = xbmcgui.Dialog()
    kp_id = None
    result = dialog.input('Input Kinopoisk ID', '', type = xbmcgui.INPUT_NUMERIC)
    if result:
        kp_id = result
    return kp_id

def get_user_input_title():
    dialog = xbmcgui.Dialog()
    title = None
    result = dialog.input('Input Title', '')
    if result:
        title = result
    return title

def get_user_input():
    variants = ["Search by ID", "Search by Title"]
    dialog = xbmcgui.Dialog()
    index_ = dialog.select("Select search type", variants)
    if (index_ == 0):
        return get_user_input_id()
    elif (index_ == 1):
        title = get_user_input_title()
        if title:
            return search_kp_id(title, None)
        else: 
            return None    

def get_kp_id(media_title, mode, year=None):
    if media_title:
        return search_kp_id(media_title, mode, year)
    else:
        return get_user_input()

def get_engine(data):
    data = (data or "").lower()
    if 'hdgo' in data:
        return 'hdgo'
    elif 'videoframe' in data:
        return 'videoframe'
    elif 'hdnow' in data:
        return 'hdnow'
    elif 'iframe' in data:
        return 'iframe'
    elif 'hdbaza' in data:
        return 'hdbaza'
    elif 'videocdn' in data:
        return 'videocdn'
    elif 'hdvb' in data:
        return 'hdvb'
    elif 'collaps' in data:
        return 'collaps'
    elif 'alloha' in data:
        return 'alloha'
    elif 'veoveo' in data:
        return 'veoveo'
    elif 'vibix' in data:
        return 'vibix'
    elif 'turbo' in data:
        return 'turbo'
    else:
        return 'none'

def prepare(mode, kp_id, orig_title, media_title, image):
    search_kp_id = False
    if (not kp_id):
        kp_id = get_kp_id(media_title, mode, _year_from_title(orig_title))
        search_kp_id = True
    if (not kp_id):
        return None, "", "", ""

    media_title = get_media_title(kp_id, media_title)
    if orig_title == None:
        orig_title = media_title
    image = get_media_image(kp_id)

    return kp_id, orig_title, media_title, image

def main_(mode, kp_id, orig_title, media_title, image):
    kp_id, orig_title, media_title, image = prepare(mode, kp_id, orig_title, media_title, image)
    if (not kp_id):
        return
    #if mode == "search":
    #    process(kp_id, media_title, image)
    #else:    
    film_title = " %s" % (orig_title)
    uri = sys.argv[0] + '?mode=process&kp_id=%s&media_title=%s&image=%s' % (kp_id, urllib.parse.quote_plus(media_title), urllib.parse.quote_plus(image))
    item = xbmcgui.ListItem(film_title)
    item.setArt({ 'thumb': image, 'icon' : image })
    item.setInfo(type='Video', infoLabels={'title': film_title, 'plot': film_title})
    xbmcplugin.addDirectoryItem(HANDLE, uri, item, True)
    xbmcplugin.setContent(HANDLE, 'movies')
    xbmcplugin.endOfDirectory(HANDLE, True)

def process(kp_id, media_title, image):
    if (not kp_id):
        kp_id, media_title, media_title, image = prepare("process", kp_id, media_title, media_title, image)
    if (not kp_id):
        return
    list_li = []
    list_li = search.process(kp_id)
    kind = sc_yohoho.get_movie(kp_id).get("type") or ""

    for li in list_li:
        engine = get_engine(li[1].getLabel())

        li[0] = li[0] + ("&media_title=%s&image=%s&engine=%s&kind=%s" % ((urllib.parse.quote_plus(encode_("utf-8", media_title))) if (media_title != "") else "", urllib.parse.quote_plus(image or ""), engine, urllib.parse.quote_plus(kind)))
        li[1].setArt({ 'thumb': image, 'icon' : image })
        if ("*T*" in li[1].getLabel()):
            title = li[1].getLabel().replace("*T*", media_title)
            li[1].setLabel(title)
            li[0] = li[0] + ("&title=%s" % (urllib.parse.quote_plus(title)))
                
        li[1].setInfo(type='Video', infoLabels={'title': li[1].getLabel(), 'plot': media_title})
        xbmcplugin.addDirectoryItem(HANDLE, li[0], li[1], li[2])
    xbmcplugin.setContent(HANDLE, 'movies')
    xbmcplugin.endOfDirectory(HANDLE, True)

def show_hdgo(url, title):
    return hdgo.get_playlist(url)

def show_videoframe(url, title):
    return videoframe.get_playlist(url)

def show_iframe(url, title):
    return iframe.get_playlist(url)

def show_hdbaza(url, title):
    return hdbaza.get_playlist(url)

def show_videocdn(url, title):
    return videocdn.get_playlist(url)

def show_hdvb(url, title):
    return hdvb.get_playlist(url)

def show_collaps(url, title):
    return collaps.get_playlist(url)

REYHOHO_ENGINES = ("alloha", "veoveo", "collaps", "vibix", "turbo")
REYHOHO_REFERER = "https://reyhoho.fun/"


def _encode_stream(stream):
    payload = {
        "url": stream.get("url") or "",
        "manifest_type": stream.get("manifest_type") or "",
        "headers": stream.get("headers") or {},
        "manifest_headers": stream.get("manifest_headers") or {},
        "isa_resolution": stream.get("isa_resolution") or "",
        "label": stream.get("label") or "",
        "audio": stream.get("audio") or "",
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_stream(token):
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    return json.loads(raw.decode("utf-8"))


def _is_stream_url(url):
    url = (url or "").strip()
    return url.startswith("http://") or url.startswith("https://")


def _add_play_item(stream, title, media_title, image):
    label = stream.get("label") or str(stream.get("quality") or "")
    base_title = title or media_title or ""
    film_title = "[COLOR=lightgreen]%s[/COLOR] %s" % (label, base_title)
    uri = sys.argv[0] + '?mode=play&stream=%s&title=%s&media_title=%s' % (
        urllib.parse.quote_plus(_encode_stream(stream)),
        urllib.parse.quote_plus(base_title),
        urllib.parse.quote_plus(media_title or ""),
    )
    item = xbmcgui.ListItem(film_title)
    item.setArt({'thumb': image, 'icon': image})
    item.setInfo(type='Video', infoLabels={'title': film_title, 'plot': film_title})
    item.setProperty('IsPlayable', 'true')
    xbmcplugin.addDirectoryItem(HANDLE, uri, item, False)


def show_reyhoho(url, title, media_title, image, engine, season=None, episode=None, kind=None):
    player = {"type": engine, "iframeUrl": url}

    is_film = (kind or "").lower() == "film"

    if (not season) and (not episode) and (not is_film):
        seasons = host_manager.get_reyhoho_seasons(player, referer=REYHOHO_REFERER)
        if seasons:
            is_single_movie = (
                len(seasons) == 1
                and str(seasons[0].get("number")) == "0"
                and len(seasons[0].get("episodes") or []) == 1
            )
            if is_single_movie:
                season = seasons[0].get("number")
                episode = (seasons[0].get("episodes") or [])[0].get("number")
            else:
                for season_item in seasons:
                    number = season_item.get("number")
                    season_title = season_item.get("title") or ("Season %s" % number)
                    uri = sys.argv[0] + '?mode=episodes&url=%s&engine=%s&season=%s&title=%s&media_title=%s&image=%s' % (
                        urllib.parse.quote_plus(url), engine, number,
                        urllib.parse.quote_plus(title or ""),
                        urllib.parse.quote_plus(media_title or ""),
                        urllib.parse.quote_plus(image or ""),
                    )
                    item = xbmcgui.ListItem(season_title)
                    item.setArt({'thumb': image, 'icon': image})
                    xbmcplugin.addDirectoryItem(HANDLE, uri, item, True)
                xbmcplugin.setContent(HANDLE, 'seasons')
                xbmcplugin.endOfDirectory(HANDLE, True)
                return

    streams = host_manager.get_reyhoho_streams(
        player, season=season, episode=episode, referer=REYHOHO_REFERER
    )
    streams = [
        stream for stream in (streams or [])
        if _is_stream_url(stream.get("url"))
    ]
    if not streams:
        show_message("No video found")
        xbmcplugin.endOfDirectory(HANDLE, True)
        return

    for stream in streams:
        _add_play_item(stream, title, media_title, image)
    xbmcplugin.setContent(HANDLE, 'movies')
    xbmcplugin.endOfDirectory(HANDLE, True)


def episodes(url, title, media_title, image, engine, season):
    player = {"type": engine, "iframeUrl": url}
    seasons = host_manager.get_reyhoho_seasons(player, referer=REYHOHO_REFERER)
    season_data = None
    for season_item in seasons or []:
        if str(season_item.get("number")) == str(season):
            season_data = season_item
            break
    if not season_data:
        show_message("Season not found")
        xbmcplugin.endOfDirectory(HANDLE, True)
        return

    for episode_item in season_data.get("episodes") or []:
        number = episode_item.get("number")
        episode_title = episode_item.get("title") or ("Episode %s" % number)
        uri = sys.argv[0] + '?mode=show&url=%s&engine=%s&season=%s&episode=%s&title=%s&media_title=%s&image=%s' % (
            urllib.parse.quote_plus(url), engine, season, number,
            urllib.parse.quote_plus(title or ""),
            urllib.parse.quote_plus(media_title or ""),
            urllib.parse.quote_plus(image or ""),
        )
        item = xbmcgui.ListItem(episode_title)
        item.setArt({'thumb': image, 'icon': image})
        xbmcplugin.addDirectoryItem(HANDLE, uri, item, False)
    xbmcplugin.setContent(HANDLE, 'episodes')
    xbmcplugin.endOfDirectory(HANDLE, True)


def show(url, title, media_title, image, engine, season=None, episode=None, kind=None):
    if engine in REYHOHO_ENGINES:
        show_reyhoho(url, title, media_title, image, engine, season, episode, kind)
        return
    manifest_links = {}
    subtitles = None
    if (not media_title):
        media_title = title
    direct = 0
    if 'hdgo' in engine:
        manifest_links, subtitles, season, episode = show_hdgo(url, title)
    elif ('videoframe' in engine):
        manifest_links, subtitles, season, episode = show_videoframe(url, title)
    elif ('iframe' in engine):
        manifest_links, subtitles, season, episode = show_iframe(url, title)
    elif ('hdbaza' in engine):
        manifest_links, subtitles, season, episode = show_hdbaza(url, title)
    elif ('videocdn' in engine):
        manifest_links, subtitles, season, episode = show_videocdn(url, title)
    elif ('hdvb' in engine):
        manifest_links, subtitles, season, episode = show_hdvb(url, title)
    elif ('collaps' in engine):
        manifest_links, subtitles, season, episode = show_collaps(url, title)
        direct = 1

    if manifest_links:
        list = sorted(iter(manifest_links.items()), key=itemgetter(0))
        if season:
            title += " - s%se%s" % (season.zfill(2), episode.zfill(2))
        for quality, link in list:
            film_title = "[COLOR=lightgreen][%s][/COLOR] %s" % (str(quality), title)
            try:
                uri = sys.argv[0] + '?mode=play&url=%s&title=%s&media_title=%s&direct=%d' % (urllib.parse.quote_plus(link), urllib.parse.quote_plus(title), urllib.parse.quote_plus(media_title), direct)
            except:    
                uri = sys.argv[0] + '?mode=play&url=%s&title=%s&media_title=%s&direct=%d' % (link, title, media_title, direct)            
            item = xbmcgui.ListItem(film_title)
            item.setArt({ 'thumb': image, 'icon' : image })
            item.setInfo(type='Video', infoLabels={'title': film_title, 'plot': film_title, 'overlay': xbmcgui.ICON_OVERLAY_WATCHED, 'playCount': 0})
            item.setProperty('IsPlayable', 'true')
            if subtitles: 
                #urls = re.compile('http:\/\/.*?\.srt').findall(subtitles)
                item.setSubtitles([subtitles])
            xbmcplugin.addDirectoryItem(HANDLE, uri, item, False)
        xbmcplugin.setContent(HANDLE, 'movies')
        xbmcplugin.endOfDirectory(HANDLE, True)


def _kodi_major():
    try:
        version = xbmc.getInfoLabel("System.BuildVersion") or ""
        return int(version.split(".")[0])
    except Exception:
        return 19


def play_stream(stream_token, title):
    try:
        stream = _decode_stream(stream_token)
    except Exception as exc:
        xbmc.log("kinopoisk.sc: bad stream token: %s" % exc, xbmc.LOGERROR)
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        return

    url = stream.get("url") or ""
    manifest_type = stream.get("manifest_type") or "hls"
    headers = stream.get("headers") or {}
    manifest_headers = stream.get("manifest_headers") or headers
    item = xbmcgui.ListItem(path=url)
    item.setContentLookup(False)
    if manifest_type == "hls":
        item.setMimeType("application/vnd.apple.mpegurl")
    elif manifest_type == "mpd":
        item.setMimeType("application/dash+xml")
    else:
        item.setMimeType("video/mp4")
    if title:
        item.setLabel(title)
        item.setInfo(type="Video", infoLabels={"title": title})

    use_isa = (
        manifest_type in ("hls", "mpd")
        and xbmc.getCondVisibility("System.HasAddon(inputstream.adaptive)")
    )
    if use_isa:
        kodi_version = _kodi_major()
        item.setProperty("inputstream", "inputstream.adaptive")
        if kodi_version < 21:
            item.setProperty("inputstream.adaptive.manifest_type", manifest_type)
            item.setProperty("inputstream.adaptive.manifest_update_parameter", "full")
        if headers:
            item.setProperty("inputstream.adaptive.stream_headers", urllib.parse.urlencode(headers))
        if manifest_headers and kodi_version >= 20:
            item.setProperty("inputstream.adaptive.manifest_headers", urllib.parse.urlencode(manifest_headers))
        isa_resolution = stream.get("isa_resolution")
        if isa_resolution:
            item.setProperty("inputstream.adaptive.stream_selection_type", "fixed-res")
            item.setProperty("inputstream.adaptive.chooser_resolution_max", isa_resolution)
            item.setProperty("inputstream.adaptive.chooser_resolution_secure_max", isa_resolution)

    xbmcplugin.setResolvedUrl(HANDLE, True, item)


def play(url, direct, stream=None, title=None):
    if stream:
        play_stream(stream, title)
        return
    if (direct != 1) and ("m3u8" in url):
        url = ("http:" if (not (("http://" in url) or ("https://" in url))) else "") + url
        response = common.fetchPage({"link": url})
        if (not (("http://" in response["content"].decode("utf-8")) or ("https://" in response["content"].decode("utf-8")))):
            content = response["content"].decode("utf-8").split("\n")
            name = os.path.join(PATH, 'resources/playlists/') + "temp.m3u8"
            block = url.split("mp4")[0]
            f = open(name, "w+")
            for line in content:
               if "mp4" in line:
                   line = block + "mp4" + line.split("mp4")[-1]
               f.write(line + "\n")
            f.close()
            item = xbmcgui.ListItem(path=name)
        else:
            item = xbmcgui.ListItem(path=url) 
    else:
        item = xbmcgui.ListItem(path=url) 
    xbmcplugin.setResolvedUrl(HANDLE, True, item)

def decode_(code, param):
    try:
        return param.decode(code)
    except:
        return param

def encode_(code, param):
    try:
        return param.encode(code)
    except:
        return param

def strip_(string):
    return common.stripTags(string)

def replace_(string):
    return string.replace("&ndash;", "/").replace("&nbsp;", " ")

def show_message(msg):
    xbmc.executebuiltin("XBMC.Notification(%s, %s, %s)" % ("ERROR", msg, str(5 * 1000)))

def main():
    PARAMS = common.getParameters(sys.argv[2])
    kp_id = PARAMS['kp_id'] if ('kp_id' in PARAMS) else None
    mode = PARAMS['mode'] if 'mode' in PARAMS else None
    url = urllib.parse.unquote_plus(PARAMS['url']) if 'url' in PARAMS else None
    title = urllib.parse.unquote_plus(PARAMS['title']) if 'title' in PARAMS else None
    orig_title = urllib.parse.unquote_plus(PARAMS['orig_title']) if 'orig_title' in PARAMS else None    
    media_title = urllib.parse.unquote_plus(PARAMS['media_title']) if 'media_title' in PARAMS else None
    if orig_title == None:
        orig_title = media_title
    image = urllib.parse.unquote_plus(PARAMS['image']) if 'image' in PARAMS else None
    direct = int(PARAMS['direct']) if 'direct' in PARAMS else None
    engine = PARAMS['engine'] if 'engine' in PARAMS else None
    season = PARAMS['season'] if 'season' in PARAMS else None
    episode = PARAMS['episode'] if 'episode' in PARAMS else None
    stream = urllib.parse.unquote_plus(PARAMS['stream']) if 'stream' in PARAMS else None
    kind = urllib.parse.unquote_plus(PARAMS['kind']) if 'kind' in PARAMS else None

    if (not mode) or (mode == "context") or (mode == "search"):
        main_(mode, kp_id, orig_title, media_title, image)
    elif mode == "process":
        process(kp_id, media_title, image)
    elif mode == "show":
        show(url, title, media_title, image, engine, season, episode, kind)
    elif mode == "episodes":
        episodes(url, title, media_title, image, engine, season)
    elif mode == "play":
        play(url, direct, stream, title)

if __name__ == '__main__':
    main()