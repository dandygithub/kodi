# -*- coding: utf-8 -*-
# Writer (c) 2017, dandy
# Licence: GPL v.3: http://www.gnu.org/copyleft/gpl.html

import xbmc
import xbmcaddon
import xbmcgui
import re
import sys, os
import urllib.request
import urllib.parse
import json
import base64
import uuid

ID = "context.dandy.mediainfo"
ADDON = xbmcaddon.Addon(ID)

IS_ORIGINALTITLE = ADDON.getSetting('is_originaltitle') if ADDON.getSetting('is_originaltitle') else "true"
IS_EDIT = ADDON.getSetting('is_edit') if ADDON.getSetting('is_edit') else "true"
PATTERNS_FOR_EDIT = ADDON.getSetting('patterns_edit') if ADDON.getSetting('patterns_edit') else ".*"
PATTERNS_FOR_DELETE = ADDON.getSetting('patterns_delete') if ADDON.getSetting('patterns_delete') else "[(].+?[)],[[].+?[]]"
ALWAYS_FROM_TMDB = ADDON.getSetting('always_from_tmdb') if ADDON.getSetting('always_from_tmdb') else "false"
YOUTUBE_MODE = ADDON.getSetting('youtube_mode') if ADDON.getSetting('youtube_mode') else "false"
METALLIQ_MODE = ADDON.getSetting('metalliq_mode') if ADDON.getSetting('metalliq_mode') else "false"

TYPE_MEDIA_INFO = {"tv": "extendedtvinfo", "person": "extendedactorinfo", "movie": "extendedinfo", "none": "extendedinfo"}

_title_ = ""
_year_ = ""
_movie_id_ = ""
_media_type_ = "none"
_iddb_ = ""

# TMDB API configuration
TMDB_URL_BASE = "https://api.themoviedb.org/3"


def _decode_token(enc, quick=''):
    """Decode TMDB token (same mechanism as script.extendedinfo)."""
    dec = []
    key = str(uuid.getnode()) if not quick else quick
    enc_bytes = base64.urlsafe_b64decode(enc.encode()).decode()
    for i, ele in enumerate(enc_bytes):
        key_c = key[i % len(key)]
        dec_c = ((256 + ord(ele) - ord(key_c)) % 256).to_bytes(1, 'little')
        dec.append(dec_c)
    return bytes.join(b'', dec).decode()


def _get_tmdb_auth():
    """Get TMDB authorization header using extendedinfo's bearer token."""
    try:
        ext_addon = xbmcaddon.Addon('script.extendedinfo')
        token_enc = ext_addon.getSetting('tmdb_tok')
        if token_enc:
            src_path = os.path.join(ext_addon.getAddonInfo('path'), 'resources', 'lib', 'themoviedb.py')
            with open(src_path, encoding='utf-8') as f:
                src = f.read()
            m = re.search(r"TMDB_TOKEN = \((.*?)\)", src, re.S)
            if m:
                encrypted = ''.join(re.findall(r"'([^']*)'", m.group(1)))
                decoded = _decode_token(encrypted, quick=token_enc)
                return {'Authorization': 'Bearer ' + decoded}
    except Exception:
        pass
    return None


def _tmdb_request(url, params=None):
    """Make a request to TMDB API."""
    headers = _get_tmdb_auth()
    if headers is None:
        xbmc.log("mediainfo: Cannot get TMDB auth (extendedinfo not installed?)", xbmc.LOGWARNING)
        return None
    headers['Accept'] = 'application/json'
    full_url = "%s/%s" % (TMDB_URL_BASE, url.lstrip('/'))
    if params:
        filtered = {k: str(v) for k, v in params.items() if v}
        full_url += "?" + urllib.parse.urlencode(filtered)

    req = urllib.request.Request(full_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except Exception as e:
        xbmc.log("mediainfo: TMDB request failed: %s" % str(e), xbmc.LOGERROR)
        return None


def get_title():
    title = xbmc.getInfoLabel("ListItem.OriginalTitle") if xbmc.getInfoLabel("ListItem.OriginalTitle") and IS_ORIGINALTITLE == "true" else None
    if title is None:
       title = xbmc.getInfoLabel("ListItem.Title") if xbmc.getInfoLabel("ListItem.Title") else xbmc.getInfoLabel("ListItem.Label")
    return title


def check_is_edit(title):
    isedit = False
    if IS_EDIT == "true":
        patterns = PATTERNS_FOR_EDIT.split(",") if PATTERNS_FOR_EDIT else []
        for pattern in patterns:
            try:
                match = re.compile(pattern).match(title)
                if match:
                    isedit = True
                    break
            except re.error:
                pass
    return isedit


def edit_title(title):
    if check_is_edit(title) == True:
        kbd = xbmc.Keyboard()
        kbd.setDefault(title)
        kbd.setHeading('Edit title')
        kbd.doModal()
        if kbd.isConfirmed():
            title = kbd.getText()
        else:
            title = ""
    return title


def get_media_title():
    title = get_title()
    patterns = PATTERNS_FOR_DELETE.split(",") if PATTERNS_FOR_DELETE else []
    for pattern in patterns:
        try:
            title = re.compile(pattern).sub("", title).strip()
        except re.error:
            pass
    title = edit_title(title)
    return title


def get_media_meta_year():
    title = get_title()
    pattern = r"[([]([12][90]\d\d)[]), ]"
    match = re.compile(pattern).search(title)
    return match.group(1) if match else ""


def get_attr(data, attr, default):
    return data[attr] if attr in data else default


def get_date_by_tag(item):
    attr = get_attr(item, "release_date", "")
    if attr == "":
        attr = get_attr(item, "first_air_date", "")
    if attr != "":
        attr = attr.split("-")[0]
    return attr


def get_item_title(item):
    title = get_attr(item, "title", "<None>")
    if title == "<None>":
        title = get_attr(item, "name", "<None>")
    return title


def select_dialog_type():
    types = ["Info about Media", "YouTube Videos"]
    if YOUTUBE_MODE == "true":
        ret = xbmcgui.Dialog().select("Select dialog type", types)
        if ret == 1:
            return "youtube"
        else:
            if ret < 0:
                return "none"
            else:
                return "info"
    else:
        return "info"


def select_process_type():
    types = ["This Add-on", "[COLOR ff0084ff]M[/COLOR]etalli[COLOR ff0084ff]Q[/COLOR]"]
    if (METALLIQ_MODE == "true") and (xbmc.getCondVisibility("System.HasAddon(plugin.video.metalliq)") == True):
        ret = xbmcgui.Dialog().select("Select process type", types)
        if ret == 1:
            return "metalliq"
        else:
            if ret < 0:
                return "none"
            else:
                return "this"
    else:
        return "this"


def select_media(data):
    global _title_, _year_, _media_type_
    media = []
    for item in data:
        title = get_item_title(item)
        title_orig = get_attr(item, "original_title", title)
        media_type = get_attr(item, "media_type", "movie")
        date = get_date_by_tag(item)
        original_language = get_attr(item, "original_language", "none")
        if media_type == "person":
            media.append("%s [%s]" % (title, media_type))
        else:
            media.append("%s/%s [%s, %s, %s]" % (title, title_orig, date, media_type, original_language))
    ret = 0
    if len(media) > 0:
        if len(media) > 1:
            ret = xbmcgui.Dialog().select("Select media", media)
        if ret >= 0:
            _year_ = get_date_by_tag(data[ret])
            _media_type_ = get_attr(data[ret], "media_type", "movie")
            _title_ = get_item_title(data[ret])
            return str(data[ret]["id"])
        else:
            return None
    else:
        return None


def get_media_category():
    return "multi"


def get_media_meta_movie_id():
    global _title_, _year_, _media_type_
    if _title_ == "":
        return ""
    params = {"query": _title_,
              "language": "ru",
              "include_adult": "true"}
    if _year_ != "":
        params["year"] = _year_

    response = _tmdb_request("search/multi", params)

    if response and ('results' in response) and len(response['results']) > 0:
        return select_media(response["results"])
    return None


def get_iddb():
    return xbmc.getInfoLabel("ListItem.DBID") if xbmc.getInfoLabel("ListItem.DBID") and (xbmc.getInfoLabel("ListItem.DBID") != "-1") else ""


def get_params():
    params = "info=%s" % (TYPE_MEDIA_INFO[_media_type_])
    if _title_ != "":
        params = params + ",name=%s" % _title_
    if _year_ != "":
        params = params + ",year=%s" % _year_
    if _iddb_  != "":
        params = params + ",dbid=%s" % _iddb_
    if xbmc.getInfoLabel("ListItem.Property(id)") and (_iddb_  == ""):
        params = params + ",id=%s" % xbmc.getInfoLabel("ListItem.Property(id)")
    elif _movie_id_ != "":
        params = params + ",id=%s" % _movie_id_
    return params


def check_params():
    check = True
    add = ""
    if (_iddb_ == ""):
        if _title_ == "":
            check = False
            add = "no title"
        if _movie_id_ == None:
            check = False
            add = "no media"
        if check == False:
            show_message("Error prepare data - " + add)
    return check


def show_message(msg):
    xbmc.executebuiltin("Notification(%s, %s, %s)" % ("ERROR", msg, str(5 * 1000)))


def show_fallback_info():
    labels = [
        'Title', 'OriginalTitle', 'Year', 'Genre', 'Rating', 'Plot',
        'Director', 'Cast', 'Studio', 'Country', 'Duration', 'Tagline'
    ]
    lines = []
    for label in labels:
        value = xbmc.getInfoLabel('ListItem.%s' % label)
        if value:
            lines.append('%s: %s' % (label, value))
    title = xbmc.getInfoLabel('ListItem.Title') or 'Media Info'
    xbmcgui.Dialog().textviewer(title, '\n'.join(lines) or 'No data')


def main():
    global _title_, _year_, _movie_id_, _iddb_

    _iddb_ = get_iddb()

    if (_iddb_ == "") or (ALWAYS_FROM_TMDB == "true"):
        _title_ = get_media_title()
        _iddb_ = ""
        _year_ = get_media_meta_year()
    else:
        _title_ = get_title()

    if _title_ == "":
        return
    mode = select_process_type()
    if mode == "none":
        return
    elif mode == "metalliq":
        url = "plugin://plugin.video.metalliq/movies/tmdb/search_term/%s/1" % _title_
        xbmc.executebuiltin("ActivateWindow(videos,%s,return)" % url)
        return

    mode = select_dialog_type()
    if mode == "none":
        return
    elif mode == "youtube":
        search_str = (_title_ + " " + _year_ + " " + (_media_type_ if _media_type_ != "none" else "")).strip()
        xbmc.executebuiltin("RunScript(script.extendedinfo,info=youtubebrowser,name=%s)" % search_str)
        return

    _movie_id_ = get_media_meta_movie_id()
    if _movie_id_ is None:
        if not xbmc.getCondVisibility("System.HasAddon(script.extendedinfo)"):
            show_fallback_info()
        else:
            show_message("No TMDB results found")
        return
    if check_params():
        xbmc.executebuiltin("RunScript(script.extendedinfo,%s)" % get_params())

if __name__ == '__main__':
    main()
