#!/usr/bin/python
# -*- coding: utf-8 -*-
# Tivix.net -> tivix.vip

import concurrent.futures
import html
import json
import os
import re
import sys
import time
import urllib.parse

import requests
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/134.0.0.0 Safari/537.36'
)


class Tivix():

    def __init__(self):
        self.id = 'plugin.video.tivix.net'
        self.addon = xbmcaddon.Addon(self.id)
        self.icon = self.addon.getAddonInfo('icon')
        self.fanart = self.addon.getAddonInfo('fanart')
        self.path = self.addon.getAddonInfo('path')
        self.profile = self.addon.getAddonInfo('profile')
        self.handle = int(sys.argv[1])
        self.params = sys.argv[2] if len(sys.argv) > 2 else ''

        domain = (self.addon.getSetting('domain') or '').strip()
        if not domain or 'tivix.co' in domain or 'tivix.tv' in domain or 'ip.tivix' in domain:
            domain = 'https://tivix.vip'
        if not domain.startswith(('http://', 'https://')):
            domain = 'https://' + domain
        self.base_url = domain.rstrip('/')

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': USER_AGENT,
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
        })

    def log(self, message, level=xbmc.LOGDEBUG):
        try:
            xbmc.log('[%s] %s' % (self.id, message), level)
        except Exception:
            pass

    def notify(self, message):
        try:
            xbmcgui.Dialog().notification(
                'Tivix', message, xbmcgui.NOTIFICATION_ERROR, 5000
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

    def clean(self, value):
        value = re.sub(r'<[^>]+>', '', value or '')
        return html.unescape(value).replace('\xa0', ' ').strip()

    def abs_url(self, value):
        value = html.unescape((value or '').strip())
        if value.startswith('//'):
            return 'https:' + value
        if value.startswith('/'):
            return self.base_url + value
        return value

    def add_item(self, label, uri, is_folder=True, image=None, info=None,
                 context=None):
        item = xbmcgui.ListItem(label)
        image = image or self.icon
        item.setArt({'thumb': image, 'icon': image, 'fanart': self.fanart})
        if info:
            item.setInfo('video', info)
        if not is_folder:
            item.setProperty('IsPlayable', 'true')
        if context:
            item.addContextMenuItems(context)
        xbmcplugin.addDirectoryItem(self.handle, uri, item, is_folder)

    def end(self, content='videos'):
        xbmcplugin.setContent(self.handle, content)
        xbmcplugin.endOfDirectory(self.handle, True)

    def profile_dir(self):
        base = self.profile or ''
        if base.startswith('special://'):
            try:
                import xbmcvfs
                base = xbmcvfs.translatePath(base)
            except Exception:
                try:
                    base = xbmc.translatePath(base)
                except Exception:
                    pass
        return base

    def main(self):
        params = self.parse_params()
        mode = params.get('mode')
        try:
            if mode == 'categories':
                self.categories()
            elif mode == 'category':
                self.category(params.get('cat'), params.get('page', '1'))
            elif mode == 'play':
                self.play(params.get('id'), params.get('name'))
            elif mode == 'program':
                self.program(params.get('id'), params.get('name'))
            elif mode == 'search':
                self.search(params.get('keyword'))
            else:
                self.menu()
        except Exception as exc:
            import traceback
            self.log(traceback.format_exc(), xbmc.LOGERROR)
            self.notify('Ошибка: %s' % exc)

    def menu(self):
        self.add_item('[COLOR=FF00FF00]Поиск[/COLOR]', self.make_uri('search'), True)
        self.add_item('[COLOR=FF00FFF0]Категории каналов[/COLOR]', self.make_uri('categories'), True)
        self.end('files')

    def categories(self):
        text = self.get_text('/menu.php')
        if not text:
            self.notify('Не удалось загрузить меню')
            self.end('files')
            return
        seen = set()
        for match in re.finditer(r'<a[^>]+href="\?cat=(\d+)"[^>]*>(.*?)</a>', text, re.S):
            cat_id = match.group(1)
            title = self.clean(match.group(2))
            if not title or cat_id in seen:
                continue
            seen.add(cat_id)
            self.add_item(title, self.make_uri('category', cat=cat_id, page=1), True)
        self.end('files')

    def parse_channels(self, text):
        channels = {}
        for match in re.finditer(
            r'<a[^>]*class=[\'"]video-link[\'"][^>]*data-id=[\'"](\d+)[\'"][^>]*>(.*?)</a>',
            text, re.S
        ):
            channel_id = match.group(1)
            inner = match.group(2)
            image_match = re.search(r'<img[^>]+src=[\'"]([^\'"]+)[\'"]', inner)
            title = self.clean(inner)
            item = channels.setdefault(channel_id, {'title': '', 'image': ''})
            if title and not item['title']:
                item['title'] = title
            if image_match and not item['image']:
                item['image'] = self.abs_url(image_match.group(1))
        return channels

    def category(self, cat_id, page):
        text = self.get_text('/menu.php?cat=%s' % cat_id)
        if not text:
            self.notify('Не удалось загрузить категорию')
            self.end('videos')
            return
        channels = self.parse_channels(text)
        for channel_id, data in channels.items():
            title = data['title'] or ('Канал %s' % channel_id)
            image = data['image'] or self.icon
            play_uri = self.make_uri('play', id=channel_id, name=title)
            program_uri = self.make_uri('program', id=channel_id, name=title)
            self.add_item(
                title,
                play_uri,
                False,
                image,
                {'title': title},
                [('Программа передач', 'RunPlugin(%s)' % program_uri)],
            )
        if not channels:
            self.notify('Каналы не найдены')
        self.end('videos')

    def play(self, channel_id, name):
        if not channel_id:
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        text = self.get_text('/channel.php?id=%s' % channel_id)
        if not text:
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        match = re.search(r'file\s*:\s*[\'"]([^\'"]+)[\'"]', text)
        if not match:
            self.notify('Не удалось найти поток канала')
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        stream_url = html.unescape(match.group(1).strip())
        if stream_url.startswith('//'):
            stream_url = 'https:' + stream_url
        item = xbmcgui.ListItem(path=stream_url)
        item.setContentLookup(False)
        if '.m3u8' in stream_url.split('?')[0].lower():
            item.setMimeType('application/x-mpegURL')
            item.setProperty('inputstream', 'inputstream.adaptive')
            headers = urllib.parse.urlencode({
                'Referer': self.base_url + '/',
                'User-Agent': USER_AGENT,
            })
            item.setProperty('inputstream.adaptive.stream_headers', headers)
            item.setProperty('inputstream.adaptive.manifest_headers', headers)
            try:
                version = xbmc.getInfoLabel('System.BuildVersion')
                if int(re.search(r'(\d+)', version).group(1)) < 21:
                    item.setProperty('inputstream.adaptive.manifest_type', 'hls')
            except Exception:
                pass
        xbmcplugin.setResolvedUrl(self.handle, True, item)

    def program(self, channel_id, name):
        text = self.get_text('/program.php?id=%s' % channel_id)
        if not text:
            self.notify('Не удалось загрузить программу передач')
            return
        block = re.search(
            r'<div class="multi-column">(.*?)</div>', text, re.S
        )
        content = block.group(1) if block else text
        content = re.sub(r'<br\s*/?>', '\n', content, flags=re.I)
        content = self.clean(content)
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        if not lines:
            self.notify('Программа передач пуста')
            return
        xbmcgui.Dialog().textviewer(name or 'Программа передач', '\n'.join(lines))

    def get_all_channels(self):
        cache_path = os.path.join(self.profile_dir(), 'channels_cache.json')
        try:
            if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < 86400:
                data = json.load(open(cache_path, encoding='utf-8'))
                if isinstance(data, dict) and data:
                    return data
        except Exception:
            pass
        menu_text = self.get_text('/menu.php')
        if not menu_text:
            return {}
        categories = re.findall(r'href="\?cat=(\d+)"', menu_text)
        categories = list(dict.fromkeys(categories))
        all_channels = {}

        def fetch_cat(cat_id):
            text = self.get_text('/menu.php?cat=%s' % cat_id)
            return self.parse_channels(text) if text else {}

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(fetch_cat, categories))
        for result in results:
            for channel_id, data in result.items():
                all_channels.setdefault(channel_id, data)
        if all_channels:
            try:
                os.makedirs(self.profile_dir(), exist_ok=True)
                with open(cache_path, 'w', encoding='utf-8') as handle:
                    json.dump(all_channels, handle, ensure_ascii=False)
            except Exception:
                pass
        return all_channels

    def search(self, keyword):
        if not keyword:
            keyboard = xbmc.Keyboard('', 'Поиск каналов')
            keyboard.doModal()
            if not keyboard.isConfirmed():
                return
            keyword = keyboard.getText().strip()
            if not keyword:
                return
        channels = self.get_all_channels()
        needle = keyword.lower()
        found = 0
        for channel_id, data in channels.items():
            title = data.get('title') or ''
            if needle not in title.lower():
                continue
            play_uri = self.make_uri('play', id=channel_id, name=title)
            program_uri = self.make_uri('program', id=channel_id, name=title)
            self.add_item(
                title,
                play_uri,
                False,
                data.get('image') or self.icon,
                {'title': title},
                [('Программа передач', 'RunPlugin(%s)' % program_uri)],
            )
            found += 1
        if not found:
            self.notify('Каналы не найдены')
        self.end('videos')


Tivix = Tivix()
Tivix.main()
