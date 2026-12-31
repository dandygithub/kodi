#!/usr/bin/python
# -*- coding: utf-8 -*-
# Tivix.net -> tvix.live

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

DEFAULT_DOMAIN = 'https://tvix.live'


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
        if not domain or 'tivix.vip' in domain or 'tivix.co' in domain or 'tivix.tv' in domain or 'ip.tivix' in domain:
            domain = DEFAULT_DOMAIN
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

    def get_text(self, path, headers=None):
        url = path if path.startswith('http') else self.base_url + path
        try:
            response = self.session.get(url, headers=headers or None, timeout=30)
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
                self.category(params.get('url', '/'))
            elif mode == 'channel':
                self.channel(params.get('slug'), params.get('name'), params.get('image'))
            elif mode == 'play':
                self.play(params.get('slug'), params.get('name'))
            elif mode == 'search':
                self.search(params.get('keyword'))
            elif mode == 'now':
                self.now(params.get('cat'))
            else:
                self.menu()
        except Exception as exc:
            import traceback
            self.log(traceback.format_exc(), xbmc.LOGERROR)
            self.notify('Ошибка: %s' % exc)

    def menu(self):
        self.add_item('[COLOR=FF00FF00]Поиск[/COLOR]', self.make_uri('search'), True)
        self.add_item('[COLOR=FF00FFF0]Смотри сейчас[/COLOR]', self.make_uri('now'), True)
        self.add_item('[COLOR=FF00FFF0]Основные каналы[/COLOR]', self.make_uri('category', url='/'), True)
        self.add_item('[COLOR=FF00FFF0]Категории каналов[/COLOR]', self.make_uri('categories'), True)
        self.end('files')

    def categories(self):
        text = self.get_text('/')
        if not text:
            self.notify('Не удалось загрузить категории')
            self.end('files')
            return
        seen = set()
        for match in re.finditer(r'<a[^>]+href="(/tv-online/[^"]+\.html)"[^>]*>(.*?)</a>', text, re.S):
            url = match.group(1)
            title = self.clean(match.group(2))
            if not title or url in seen:
                continue
            seen.add(url)
            self.add_item(title, self.make_uri('category', url=url), True)
        self.end('files')

    def parse_channels(self, text):
        channels = {}
        pattern = r'<a[^>]+href="(/[^"]+\.html)"[^>]*>\s*<img[^>]*class="[^"]*loim[^"]*"[^>]*>'
        for match in re.finditer(pattern, text, re.I | re.S):
            href = match.group(1)
            tag = match.group(0)
            slug = href.rsplit('/', 1)[-1][:-5]
            if not slug or slug in channels:
                continue
            src = re.search(r'src="([^"]+)"', tag)
            alt = re.search(r'(?:alt|title)="([^"]*)"', tag)
            title = html.unescape(alt.group(1)) if alt else slug
            title = re.sub(r'\s*прямой эфир\s*$', '', title, flags=re.I).strip()
            channels[slug] = {
                'title': title or slug,
                'image': self.abs_url(src.group(1)) if src else '',
            }
        return channels

    def category(self, url):
        text = self.get_text(url)
        if not text:
            self.notify('Не удалось загрузить каналы')
            self.end('videos')
            return
        channels = self.parse_channels(text)
        for slug, data in channels.items():
            title = data['title']
            image = data['image'] or self.icon
            uri = self.make_uri('channel', slug=slug, name=title, image=image)
            self.add_item(title, uri, True, image, {'title': title})
        if not channels:
            self.notify('Каналы не найдены')
        self.end('videos')

    def parse_epg(self, text):
        programs = []
        pattern = r'<div class="pItem([^"]*)"[^>]*>\s*<a[^>]*class="general"[^>]*>(.*?)</a>'
        for match in re.finditer(pattern, text, re.S):
            classes, block = match.group(1), match.group(2)
            time_match = re.search(r'class="time">\s*([0-9]{1,2}:[0-9]{2})', block)
            if not time_match:
                continue
            parts = [
                self.clean(span)
                for span in re.findall(
                    r'<span class="(?:primary|secondary|third|sn)[^"]*">(.*?)</span>',
                    block, re.S
                )
            ]
            title = ' '.join(part for part in parts if part)
            desc_match = re.search(r'<div class="description">(.*?)</div>', block, re.S)
            programs.append({
                'time': time_match.group(1),
                'title': title,
                'desc': self.clean(desc_match.group(1)) if desc_match else '',
                'past': 'past' in classes,
            })
        return programs

    def channel(self, slug, name, image):
        if not slug:
            self.end('videos')
            return
        page = self.get_text('/%s.html' % slug) or ''

        image_match = re.search(r'<img[^>]+class="titimg2"[^>]+src="([^"]+)"', page)
        if image_match:
            image = self.abs_url(image_match.group(1))
        title = name or slug
        if not name:
            title_match = re.search(r'<title>(.*?)</title>', page, re.S)
            if title_match:
                title = self.clean(title_match.group(1)).replace('прямой эфир', '').strip('«» -')

        self.add_item(
            '[COLOR=FF00FF00]Смотреть[/COLOR]',
            self.make_uri('play', slug=slug, name=title),
            False,
            image,
            {'title': title},
        )

        epg_match = re.search(
            r'<iframe[^>]+src="(https?://programma-peredach\.com/iframe/[^"]+)"', page
        )
        if epg_match:
            epg_url = html.unescape(epg_match.group(1))
            epg_text = self.get_text(epg_url, headers={'Referer': self.base_url + '/'})
            if epg_text:
                for program in self.parse_epg(epg_text):
                    if program['past']:
                        continue
                    label = '[%s] %s' % (program['time'], program['title'] or 'Без названия')
                    self.add_item(
                        label,
                        self.make_uri('play', slug=slug, name=title),
                        False,
                        image,
                        {'title': program['title'] or title, 'plot': program['desc']},
                    )
        self.end('videos')

    def resolve_stream(self, slug):
        page = self.get_text('/%s.html' % slug)
        if not page:
            return None
        stream_match = re.search(r'<iframe[^>]+src="(https?://cdntvmedia\.com/[^"]+)"', page)
        if not stream_match:
            return None
        public_url = html.unescape(stream_match.group(1))
        headers = {
            'User-Agent': USER_AGENT,
            'Referer': self.base_url + '/%s.html' % slug,
            'Sec-Fetch-Dest': 'iframe',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'cross-site',
            'Upgrade-Insecure-Requests': '1',
        }
        try:
            public = self.session.get(public_url, headers=headers, timeout=30)
        except Exception as exc:
            self.log('public player error: %s' % exc)
            return None
        inner_match = re.search(r'<iframe[^>]+src="([^"]+)"', public.text)
        if not inner_match:
            return None
        inner_url = html.unescape(inner_match.group(1))
        if 'playerjs.php' not in inner_url:
            self.log('unsupported player: %s' % inner_url)
            return None
        inner_headers = dict(headers)
        inner_headers['Referer'] = public_url
        inner_headers['Sec-Fetch-Site'] = 'same-origin'
        try:
            player = self.session.get(inner_url, headers=inner_headers, timeout=30)
        except Exception as exc:
            self.log('playerjs error: %s' % exc)
            return None
        file_match = re.search(r'generatedFile\s*=\s*"([^"]+)"', player.text)
        if not file_match:
            return None
        value = file_match.group(1).replace('\\/', '/')
        urls = [item.strip() for item in value.split(' or ') if item.strip()]
        for url in urls:
            url = html.unescape(url)
            try:
                response = self.session.get(url, headers={'Referer': self.base_url + '/'}, stream=True, timeout=20)
                if response.status_code == 200:
                    return response.url
                response.close()
            except Exception as exc:
                self.log('stream check error %s: %s' % (url, exc))
        return None

    def play(self, slug, name):
        if not slug:
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        stream_url = self.resolve_stream(slug)
        if not stream_url:
            self.notify('Не удалось найти поток канала')
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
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

    def fetch_now_program(self, slug):
        url = ('https://programma-peredach.com/iframe/kanal_%s/na_segodnya/'
               '?i_set_theme=telik&i_set_title=empty' % slug)
        try:
            response = self.session.get(url, timeout=20)
            if response.status_code != 200:
                return None
            text = response.text
        except Exception:
            return None
        match = re.search(
            r'<div class="pItem simple\s+active">\s*<a[^>]*class="general"[^>]*>(.*?)</a>',
            text, re.S
        )
        if not match:
            return None
        block = match.group(1)
        time_match = re.search(r'class="time">\s*([0-9]{1,2}:[0-9]{2})', block)
        parts = [
            self.clean(span)
            for span in re.findall(
                r'<span class="(?:primary|secondary|third|sn)[^"]*">(.*?)</span>',
                block, re.S
            )
        ]
        desc_match = re.search(r'<div class="description">(.*?)</div>', block, re.S)
        timeline = re.search(r'data-time-start="([^"]+)"\s+data-time-stop="([^"]+)"', block)
        return {
            'time': time_match.group(1) if time_match else '',
            'title': ' '.join(part for part in parts if part),
            'desc': self.clean(desc_match.group(1)) if desc_match else '',
            'stop': timeline.group(2) if timeline else '',
        }

    def now(self, cat=None):
        data = self.get_channels_data()
        channels = data.get('channels') or {}
        categories = data.get('categories') or []
        if not channels:
            self.notify('Не удалось загрузить каналы')
            self.end('files')
            return

        if cat is None:
            self.add_item('[COLOR=FF00FF00]Все каналы[/COLOR]', self.make_uri('now', cat='all'), True)
            for category in categories:
                self.add_item(category['title'], self.make_uri('now', cat=category['url']), True)
            self.end('files')
            return

        if cat and cat != 'all':
            channels = {
                slug: item for slug, item in channels.items()
                if cat in (item.get('cats') or [])
            }

        cache_path = os.path.join(self.profile_dir(), 'now_cache.json')
        programs = None
        try:
            if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < 180:
                data = json.load(open(cache_path, encoding='utf-8'))
                if isinstance(data, dict):
                    programs = data
        except Exception:
            programs = None

        if programs is None:
            programs = {}
            slugs = list(channels.keys())
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
                for slug, data in zip(slugs, pool.map(self.fetch_now_program, slugs)):
                    if data and data.get('title'):
                        programs[slug] = data
            try:
                os.makedirs(self.profile_dir(), exist_ok=True)
                with open(cache_path, 'w', encoding='utf-8') as handle:
                    json.dump(programs, handle, ensure_ascii=False)
            except Exception:
                pass

        with_program = [slug for slug in channels if slug in programs]
        without_program = [slug for slug in channels if slug not in programs]

        for slug in with_program + without_program:
            data = channels[slug]
            title = data.get('title') or slug
            image = data.get('image') or self.icon
            program = programs.get(slug)
            channel_uri = self.make_uri('channel', slug=slug, name=title, image=image)
            if program:
                label = '[COLOR=FF00FFFF]%s[/COLOR] — [%s] %s' % (
                    title, program['time'], program['title']
                )
                info = {
                    'title': title,
                    'plot': 'Сейчас: %s (%s)\n%s' % (
                        program['title'], program['time'], program['desc']
                    ),
                }
            else:
                label = title
                info = {'title': title}
            self.add_item(
                label,
                self.make_uri('play', slug=slug, name=title),
                False,
                image,
                info,
                [('Открыть канал', 'Container.Update(%s)' % channel_uri)],
            )
        self.end('videos')

    def get_channels_data(self):
        cache_path = os.path.join(self.profile_dir(), 'channels_cache_v2.json')
        try:
            if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < 86400:
                data = json.load(open(cache_path, encoding='utf-8'))
                if isinstance(data, dict) and data.get('channels'):
                    return data
        except Exception:
            pass
        index_text = self.get_text('/')
        if not index_text:
            return {'categories': [], 'channels': {}}

        categories = []
        for match in re.finditer(r'<a[^>]+href="(/tv-online/[^"]+\.html)"[^>]*>(.*?)</a>', index_text, re.S):
            url = match.group(1)
            title = self.clean(match.group(2))
            if title and url not in [item['url'] for item in categories]:
                categories.append({'url': url, 'title': title})

        channels = self.parse_channels(index_text)
        for item in channels.values():
            item.setdefault('cats', [])

        def fetch_cat(category):
            text = self.get_text(category['url'])
            return category, (self.parse_channels(text) if text else {})

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for category, result in pool.map(fetch_cat, categories):
                for slug, item in result.items():
                    channel = channels.setdefault(slug, {
                        'title': item.get('title') or slug,
                        'image': item.get('image') or '',
                        'cats': [],
                    })
                    channel.setdefault('cats', [])
                    if category['url'] not in channel['cats']:
                        channel['cats'].append(category['url'])

        result = {'categories': categories, 'channels': channels}
        if channels:
            try:
                os.makedirs(self.profile_dir(), exist_ok=True)
                with open(cache_path, 'w', encoding='utf-8') as handle:
                    json.dump(result, handle, ensure_ascii=False)
            except Exception:
                pass
        return result

    def get_all_channels(self):
        return self.get_channels_data().get('channels') or {}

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
        for slug, data in channels.items():
            title = data.get('title') or ''
            if needle not in title.lower():
                continue
            image = data.get('image') or self.icon
            uri = self.make_uri('channel', slug=slug, name=title, image=image)
            self.add_item(title, uri, True, image, {'title': title})
            found += 1
        if not found:
            self.notify('Каналы не найдены')
        self.end('videos')


Tivix = Tivix()
Tivix.main()
