#!/usr/bin/python
# -*- coding: utf-8 -*-
# iPlayer.fm -> zvuki.me

import html
import json
import os
import re
import sys
import urllib.parse

import requests
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

try:
    import Translit as translit_module
except Exception:
    translit_module = None

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/134.0.0.0 Safari/537.36'
)


class iPlayer():

    def __init__(self):
        self.id = 'plugin.audio.iplayer.fm'
        self.addon = xbmcaddon.Addon(self.id)
        self.icon = self.addon.getAddonInfo('icon')
        self.fanart = self.addon.getAddonInfo('fanart')
        self.path = self.addon.getAddonInfo('path')
        self.profile = self.addon.getAddonInfo('profile')
        self.handle = int(sys.argv[1])
        self.params = sys.argv[2] if len(sys.argv) > 2 else ''
        self.base_url = 'https://zvuki.me'
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': USER_AGENT,
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
        })
        self.translit = None
        if translit_module is not None:
            try:
                self.translit = translit_module.Translit()
            except Exception:
                self.translit = None

    def log(self, message, level=xbmc.LOGDEBUG):
        try:
            xbmc.log('[%s] %s' % (self.id, message), level)
        except Exception:
            pass

    def notify(self, message):
        try:
            xbmcgui.Dialog().notification(
                'iPlayer.fm', message, xbmcgui.NOTIFICATION_ERROR, 5000
            )
        except Exception:
            pass

    def parse_params(self):
        query = self.params.split('?', 1)[1] if '?' in self.params else ''
        parsed = urllib.parse.parse_qs(query)
        return {key: values[-1] for key, values in parsed.items() if values}

    def make_uri(self, mode, **params):
        params['mode'] = mode
        return sys.argv[0] + '?' + urllib.parse.urlencode(params)

    def get_text(self, path):
        url = path if path.startswith('http') else self.base_url + path
        try:
            response = self.session.get(url, timeout=30)
            if response.status_code != 200:
                self.log('HTTP %s %s' % (response.status_code, url))
                return None
            return response.text
        except Exception as exc:
            self.log('request error %s: %s' % (url, exc))
            return None

    def abs_url(self, url):
        url = html.unescape((url or '').strip())
        if url.startswith('//'):
            return 'https:' + url
        if url.startswith('/'):
            return self.base_url + url
        return url

    def add_folder(self, label, uri, image=None):
        item = xbmcgui.ListItem(label)
        image = image or self.icon
        item.setArt({'thumb': image, 'icon': image, 'fanart': self.fanart})
        xbmcplugin.addDirectoryItem(self.handle, uri, item, True)

    def add_track(self, track):
        audio_url = self.abs_url(track.get('audioUrl'))
        if not audio_url:
            return
        title = track.get('title') or ''
        artist = track.get('artist') or ''
        label = '%s - %s' % (artist, title) if artist else title
        uri = self.make_uri('play', url=audio_url)
        item = xbmcgui.ListItem(label)
        item.setArt({'thumb': self.icon, 'icon': self.icon, 'fanart': self.fanart})
        item.setProperty('IsPlayable', 'true')
        item.setProperty('mimetype', 'audio/mpeg')
        info = {
            'title': title,
            'artist': artist,
            'album': track.get('album') or '',
            'genre': 'zvuki.me',
        }
        duration = track.get('duration')
        if isinstance(duration, (int, float)):
            info['duration'] = int(duration)
        year = track.get('year')
        if isinstance(year, int):
            info['year'] = year
        item.setInfo('music', info)
        xbmcplugin.addDirectoryItem(self.handle, uri, item, False)

    def parse_tracks(self, text):
        tracks = []
        seen = set()
        for raw in re.findall(r'data-t="([^"]+)"', text or ''):
            try:
                data = json.loads(html.unescape(raw))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            track_id = data.get('id')
            if track_id in seen:
                continue
            seen.add(track_id)
            tracks.append(data)
        return tracks

    def end(self, content='songs'):
        xbmcplugin.setContent(self.handle, content)
        xbmcplugin.endOfDirectory(self.handle, True)

    def main(self):
        params = self.parse_params()
        mode = params.get('mode')
        try:
            if mode == 'search':
                self.search(params.get('keyword'))
            elif mode == 'new':
                self.list_page('/new')
            elif mode == 'top':
                self.list_page('/top/100')
            elif mode == 'genres':
                self.list_genres()
            elif mode == 'genre':
                self.list_page(params.get('url'))
            elif mode == 'play':
                self.play(params.get('url'))
            else:
                self.menu()
        except Exception as exc:
            import traceback
            self.log(traceback.format_exc(), xbmc.LOGERROR)
            self.notify('Ошибка: %s' % exc)

    def menu(self):
        self.add_folder('[COLOR=FF00FF00]Поиск[/COLOR]', self.make_uri('search'))
        self.add_folder('[COLOR=FF00FFF0]Новинки[/COLOR]', self.make_uri('new'))
        self.add_folder('[COLOR=FF00FFF0]Популярное[/COLOR]', self.make_uri('top'))
        self.add_folder('[COLOR=FF00FFF0]Жанры[/COLOR]', self.make_uri('genres'))
        self.end('files')

    def list_page(self, url):
        text = self.get_text(url)
        if not text:
            self.notify('Не удалось загрузить список')
            self.end()
            return
        tracks = self.parse_tracks(text)
        for track in tracks:
            self.add_track(track)
        if not tracks:
            self.notify('Треки не найдены')
        self.end()

    def list_genres(self):
        text = self.get_text('/genres/')
        if not text:
            self.notify('Не удалось загрузить жанры')
            self.end('files')
            return
        seen = set()
        for match in re.finditer(
            r'<a[^>]+href="(/genres/[^"]+)"[^>]*>(.*?)</a>', text, re.S
        ):
            href = html.unescape(match.group(1))
            label = re.sub(r'<[^>]+>', '', match.group(2)).strip()
            if not label or href in seen:
                continue
            seen.add(href)
            self.add_folder(label, self.make_uri('genre', url=href))
        self.end('files')

    def getUserInput(self):
        keyboard = xbmc.Keyboard('', 'Поиск музыки')
        keyboard.doModal()
        if keyboard.isConfirmed():
            keyword = keyboard.getText().strip()
            if keyword:
                if self.addon.getSetting('translit') == 'true' and self.translit:
                    keyword = self.translit.rus(keyword)
                return keyword
        return None

    def search(self, keyword):
        if not keyword:
            keyword = self.getUserInput()
        if not keyword:
            return
        url = '/search?' + urllib.parse.urlencode({'q': keyword})
        text = self.get_text(url)
        if not text:
            self.notify('Ошибка поиска')
            self.end()
            return
        tracks = self.parse_tracks(text)
        for track in tracks:
            self.add_track(track)
        if not tracks:
            self.notify('Ничего не найдено')
        self.end()

    def play(self, url):
        if not url:
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        url = self.abs_url(url)
        item = xbmcgui.ListItem(path=url)
        item.setMimeType('audio/mpeg')
        item.setContentLookup(False)
        xbmcplugin.setResolvedUrl(self.handle, True, item)


plugin = iPlayer()
plugin.main()
