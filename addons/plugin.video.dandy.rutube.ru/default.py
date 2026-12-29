#!/usr/bin/python
# -*- coding: utf-8 -*-
# Writer (c) 2014-2026, dandy, MrStealth
# Rev. 2.1.0
# Licence: GPL v.3: http://www.gnu.org/copyleft/gpl.html

import json
import os
import re
import sys
import time
import traceback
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

try:
    sys.path.append(os.path.dirname(__file__) + '/../plugin.video.unified.search')
    from unified_search import UnifiedSearch
except Exception:
    UnifiedSearch = None

BASE_URL = 'https://rutube.ru'
USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/134.0.0.0 Safari/537.36'
)
HTML_ACCEPT = (
    'text/html,application/xhtml+xml,application/xml;q=0.9,'
    'image/avif,image/webp,image/apng,*/*;q=0.8'
)
JSON_ACCEPT = 'application/json, text/plain, */*'


class RuTube():

    def __init__(self):
        self.id = 'plugin.video.dandy.rutube.ru'
        self.addon = xbmcaddon.Addon(self.id)
        self.path = self.addon.getAddonInfo('path')
        self.icon = self.addon.getAddonInfo('icon')
        self.fanart = self.addon.getAddonInfo('fanart')
        self.profile = self.addon.getAddonInfo('profile')
        self.version = self.addon.getAddonInfo('version')
        self.language = self.addon.getLocalizedString

        self.handle = int(sys.argv[1])
        self.params = sys.argv[2] if len(sys.argv) > 2 else ''

        self.inext = os.path.join(self.path, 'resources/icons/next.png')
        self.debug = False

        self.quality = self.addon.getSetting('quality') or 'auto'
        self.session = requests.Session()
        self.session.headers.update(self._headers())
        self.translit = None
        if translit_module is not None:
            try:
                self.translit = translit_module.Translit()
            except Exception:
                self.translit = None

    def _headers(self, accept=JSON_ACCEPT, referer=None):
        return {
            'User-Agent': USER_AGENT,
            'Accept': accept,
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
            'Referer': referer or (BASE_URL + '/'),
        }

    def log(self, message, level=xbmc.LOGDEBUG):
        try:
            xbmc.log('[%s] %s' % (self.id, message), level)
        except Exception:
            pass

    def notify(self, message):
        try:
            xbmcgui.Dialog().notification(
                'RuTube', message, xbmcgui.NOTIFICATION_ERROR, 5000
            )
        except Exception:
            pass

    def text(self, string_id, default=''):
        try:
            value = self.language(string_id)
        except Exception:
            value = ''
        return value or default

    def parse_params(self):
        query = self.params.split('?', 1)[1] if '?' in self.params else ''
        parsed = urllib.parse.parse_qs(query)
        return {key: values[-1] for key, values in parsed.items() if values}

    def make_uri(self, mode, **params):
        params['mode'] = mode
        return sys.argv[0] + '?' + urllib.parse.urlencode(params)

    def normalize_url(self, url):
        url = (url or '').strip()
        if url.startswith('//'):
            return 'https:' + url
        if url.startswith('/'):
            return BASE_URL + url
        if url.startswith('http://'):
            return 'https://' + url[len('http://'):]
        return url

    def _with_limit(self, url, limit=100):
        url = self.normalize_url(url)
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
        if '/api/' in parts.path:
            query['limit'] = [str(limit)]
            if 'sort' not in query and any(
                part in parts.path
                for part in (
                    '/api/tags/video/',
                    '/api/video/person/',
                    '/api/video/category/',
                    '/api/video/topic/',
                    '/api/playlist/',
                )
            ):
                query['sort'] = ['series_d']
            return urllib.parse.urlunsplit((
                parts.scheme,
                parts.netloc,
                parts.path,
                urllib.parse.urlencode(query, doseq=True),
                parts.fragment,
            ))
        return url

    def get_json(self, url, params=None, headers=None, retries=1):
        url = self.normalize_url(url)
        for attempt in range(retries + 1):
            try:
                response = self.session.get(
                    url, params=params, headers=headers, timeout=30
                )
            except Exception as exc:
                self.log('request error %s: %s' % (url, exc), xbmc.LOGWARNING)
                if attempt < retries:
                    time.sleep(1)
                    continue
                return None
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError:
                    self.log(
                        'invalid json %s: %s' % (url, response.text[:200]),
                        xbmc.LOGWARNING,
                    )
                    return None
            if response.status_code in (429, 503) and attempt < retries:
                time.sleep(1)
                continue
            self.log(
                'HTTP %s %s' % (response.status_code, url),
                xbmc.LOGWARNING,
            )
            return None
        return None

    def get_text(self, url, params=None, headers=None):
        url = self.normalize_url(url)
        try:
            response = self.session.get(
                url, params=params, headers=headers, timeout=30
            )
            if response.status_code == 200:
                return response.text
            self.log(
                'HTTP %s %s' % (response.status_code, url),
                xbmc.LOGWARNING,
            )
        except Exception as exc:
            self.log('request error %s: %s' % (url, exc), xbmc.LOGWARNING)
        return None

    def extract_video_id(self, value):
        value = (value or '').strip()
        if re.fullmatch(r'[0-9a-fA-F]{32}', value) or re.fullmatch(r'\d+', value):
            return value
        match = re.search(
            r'rutube\.ru/(?:video|play/embed)/([0-9a-fA-F]{32}|\d+)', value
        )
        if match:
            return match.group(1)
        match = re.search(r'([0-9a-fA-F]{32})', value)
        if match:
            return match.group(1)
        match = re.search(r'(\d{5,})', value)
        if match:
            return match.group(1)
        return None

    def add_item(self, label, uri, is_folder=True, image=None, info=None,
                 context=None):
        item = xbmcgui.ListItem(label)
        image = image or self.icon
        item.setArt({
            'thumb': image,
            'icon': image,
            'fanart': self.fanart,
        })
        if info:
            item.setInfo('video', info)
        if not is_folder:
            item.setProperty('IsPlayable', 'true')
        if context:
            item.addContextMenuItems(context)
        xbmcplugin.addDirectoryItem(self.handle, uri, item, is_folder)

    def end_directory(self, content='videos'):
        xbmcplugin.setContent(self.handle, content)
        xbmcplugin.endOfDirectory(self.handle, True)

    def getUserInput(self):
        keyboard = xbmc.Keyboard('', self.text(1000, 'Поиск'))
        keyboard.doModal()
        if keyboard.isConfirmed():
            keyword = keyboard.getText()
            if keyword:
                if self.addon.getSetting('translit') == 'true' and self.translit:
                    keyword = self.translit.rus(keyword)
                return keyword
        return None

    def main(self):
        self.log('Addon: %s' % self.id)
        self.log('Handle: %d' % self.handle)
        self.log('Params: %s' % self.params)
        params = self.parse_params()
        mode = params.get('mode')
        url = params.get('url')
        name = params.get('name') or ''
        external = params.get('external')
        if 'unified' in params:
            external = 'unified'
        elif 'usearch' in params:
            external = 'usearch'
        try:
            if mode == 'search':
                self.search(params.get('keyword'), external)
            elif mode == 'feeds':
                self.feeds(url)
            elif mode == 'feed_tabs':
                self.feed_tabs(url, params.get('tab'), name)
            elif mode == 'videos':
                self.videos(url, name)
            elif mode == 'play':
                self.play(params.get('id'), url, name)
            else:
                self.mainMenu()
        except Exception as exc:
            self.log(traceback.format_exc(), xbmc.LOGERROR)
            self.notify('Ошибка: %s' % exc)
            if mode == 'play':
                xbmcplugin.setResolvedUrl(
                    self.handle, False, xbmcgui.ListItem()
                )

    def mainMenu(self):
        self.add_item(
            '[COLOR=FF00FF00]%s[/COLOR]' % self.text(1000, 'Поиск'),
            self.make_uri('search'),
            True,
            self.icon,
        )
        links = self.getMainLinks()
        for link in links:
            title = link.get('title') or ''
            url = link.get('url') or ''
            if title in ('Подписки', 'Моё', 'Shorts'):
                continue
            target = self.route_for_url(url, title)
            if target:
                self.add_item(title, target, True, self.icon)
        self.end_directory('files')

    def getMainLinks(self):
        text = self.get_text(
            BASE_URL + '/', headers=self._headers(accept=HTML_ACCEPT)
        )
        fallback = [
            {'title': 'Главная', 'url': '/'},
            {'title': 'Каталог', 'url': '/categories/'},
            {'title': 'Кино и сериалы', 'url': '/feeds/movies-serials/'},
            {'title': 'Детям', 'url': '/feeds/kids/'},
            {'title': 'ТВ-каналы', 'url': '/feeds/live/'},
            {'title': 'Новости и СМИ', 'url': '/feeds/news/'},
            {'title': 'Спорт', 'url': '/feeds/sport/'},
        ]
        if not text:
            return fallback
        matches = re.findall(r'\{"appSettings".*\};', text)
        if not matches:
            return fallback
        raw = matches[0][:-1]
        for source, target in (
            ('\\x3d', '='),
            ('\\x26', '&'),
            ('\\x60', '`'),
            ('\\x3c', '<'),
            ('\\x3e', '>'),
            ('\\/', '/'),
        ):
            raw = raw.replace(source, target)
        try:
            data = json.loads(raw)
            queries = data['api']['queries']
            for key, value in queries.items():
                if key.startswith('getLinks'):
                    links = value['data']['main']['links']
                    if links:
                        return links
        except Exception as exc:
            self.log('main links parse error: %s' % exc, xbmc.LOGWARNING)
        return fallback

    def route_for_url(self, url, title=''):
        url = (url or '').strip()
        if not url:
            return None
        if url.startswith('http') and 'rutube.ru' not in url:
            return None
        path = urllib.parse.urlsplit(url).path if url.startswith('http') else url
        query = urllib.parse.urlsplit(url).query if url.startswith('http') else ''
        if path in ('', '/'):
            return self.make_uri(
                'feed_tabs',
                url=(
                    'https://rutube.ru/pangolin/api/web/feed/'
                    'new_main_page/?limit=100&sort=series_d'
                ),
                tab='all',
                name=title or 'Главная',
            )
        if path.startswith('/categories'):
            return self.make_uri(
                'feeds',
                url=(
                    'https://rutube.ru/api/v1/feeds/promogroup/382'
                    '?limit=100&sort=series_d'
                ),
                name=title or 'Каталог',
            )
        if path.startswith('/feeds/'):
            if url.startswith('http'):
                feed_url = path + (('?' + query) if query else '')
            else:
                feed_url = path + (('?' + query) if query else '')
            return self.make_uri('feeds', url=feed_url, name=title)
        if path.startswith('/tags/video/') or path.startswith('/video/person/'):
            api_url = BASE_URL + '/api' + path + (('?' + query) if query else '')
            return self.make_uri(
                'videos', url=self._with_limit(api_url), name=title
            )
        if path.startswith('/api/') or path.startswith('/pangolin/api/'):
            return self.make_uri('videos', url=url, name=title)
        if url.startswith('https://rutube.ru/api/') or url.startswith(
            'https://rutube.ru/pangolin/api/'
        ):
            return self.make_uri('videos', url=url, name=title)
        return None

    def feeds(self, url):
        url = self.normalize_url(url)
        if not url:
            self.end_directory('files')
            return
        if '/api/v1/feeds/promogroup/' in url:
            data = self.get_json(url)
            results = (data or {}).get('results') or []
            for item in results:
                title = item.get('title') or item.get('name') or ''
                target = item.get('target')
                if not target:
                    button = item.get('button') or {}
                    target = button.get('button_url')
                if not title or not target:
                    continue
                if '/feeds/' not in target:
                    continue
                self.add_item(
                    title,
                    self.make_uri('feeds', url=target, name=title),
                    True,
                    item.get('picture') or self.icon,
                    {'title': title, 'plot': item.get('description') or ''},
                )
            self.end_directory('files')
            return
        path = urllib.parse.urlsplit(url).path
        if '/feeds/' in path and '/api/' not in path:
            feed_name = path.split('/feeds/', 1)[1].strip('/').split('/')[0]
            if not feed_name:
                self.notify('Лента не найдена')
                self.end_directory('files')
                return
            feed_url = (
                'https://rutube.ru/pangolin/api/web/feed/%s/'
                '?limit=100&sort=series_d' % feed_name
            )
            data = self.get_json(feed_url)
            feed = ((data or {}).get('result') or {}).get('feed') or {}
            tabs = feed.get('tabs') or []
            for tab in tabs:
                if tab.get('id') in (19911,):
                    continue
                title = tab.get('name') or ''
                slug = tab.get('slug')
                if not title or slug is None:
                    continue
                self.add_item(
                    title,
                    self.make_uri(
                        'feed_tabs', url=feed_url, tab=slug, name=title
                    ),
                    True,
                    self.icon,
                    {'title': title},
                )
            if not tabs:
                self.notify('В ленте нет разделов')
            self.end_directory('files')
            return
        self.videos(url)

    def feed_tabs(self, url, tab_slug, name):
        url = self.normalize_url(url)
        data = self.get_json(url)
        feed = ((data or {}).get('result') or {}).get('feed') or {}
        tabs = feed.get('tabs') or []
        tab = None
        for item in tabs:
            if item.get('slug') == tab_slug:
                tab = item
                break
        if tab is None and tabs:
            tab = tabs[0]
        if tab is None:
            self.notify('Раздел не найден')
            self.end_directory('files')
            return
        resources = tab.get('resources') or []
        for resource in resources:
            if resource.get('id') in (54414, 53074, 54680):
                continue
            title = resource.get('name') or resource.get('title') or ''
            target_url = resource.get('url') or ''
            if not title or not target_url:
                continue
            if 'widget_type=' in target_url:
                continue
            if target_url.startswith('/tags/video/') or target_url.startswith(
                '/video/person/'
            ):
                target_url = self._with_limit(
                    BASE_URL + '/api' + target_url
                )
            target = self.route_for_url(target_url, title)
            if not target:
                continue
            self.add_item(
                title,
                target,
                True,
                self.icon,
                {'title': title, 'plot': resource.get('description') or ''},
            )
        if not resources:
            self.notify('Раздел пуст')
        self.end_directory('files')

    def videos(self, url, name=''):
        url = self._with_limit(url)
        data = self.get_json(url)
        if data is None:
            self.notify('Не удалось загрузить список')
            self.end_directory('videos')
            return
        self.show_results(data, url, name)
        self.end_directory('videos')

    def search(self, keyword, external):
        if not keyword:
            keyword = self.getUserInput()
        if not keyword:
            return
        url = (
            'https://rutube.ru/api/v3/search/video?'
            + urllib.parse.urlencode({
                'query': keyword,
                'limit': 100,
                'sort': 'series_d',
            })
        )
        data = self.get_json(url)
        if data is None:
            self.notify(self.text(
                1001,
                'К сожалению, поиск по сайту не дал никаких результатов.',
            ))
            self.end_directory('videos')
            return
        unified_results = []
        self.show_results(
            data,
            url,
            'Поиск',
            external=external,
            unified_results=unified_results,
        )
        if external in ('unified', 'usearch'):
            if UnifiedSearch is not None:
                try:
                    UnifiedSearch().collect(unified_results)
                except Exception as exc:
                    self.log('unified search error: %s' % exc, xbmc.LOGWARNING)
            else:
                self.notify('Unified search недоступен')
            return
        self.end_directory('videos')

    def show_results(self, data, base_url, name='', external=None,
                     unified_results=None):
        results = data.get('results') if isinstance(data, dict) else data
        if not isinstance(results, list):
            results = []
        if external in ('unified', 'usearch') and unified_results is not None:
            for result in results:
                video = self.result_to_video(result)
                if not video:
                    continue
                title, vid, image, _plot, _info = video
                url = 'https://rutube.ru/video/%s/' % vid
                unified_results.append({
                    'title': title,
                    'url': url,
                    'image': image,
                    'plugin': self.id,
                })
            return
        for result in results:
            if isinstance(result, dict) and isinstance(
                result.get('object'), dict
            ) and result['object'].get('content') and not result[
                'object'
            ].get('video_url'):
                obj = result['object']
                title = obj.get('name') or obj.get('title') or 'Без названия'
                image = (
                    obj.get('picture')
                    or obj.get('poster_url')
                    or obj.get('icon')
                    or self.icon
                )
                content_url = obj.get('content')
                if not content_url and obj.get('id'):
                    content_url = (
                        'https://rutube.ru/api/video/person/%s/'
                        '?limit=100&sort=series_d' % obj['id']
                    )
                if not content_url:
                    continue
                self.add_item(
                    title,
                    self.make_uri(
                        'videos',
                        url=self._with_limit(content_url),
                        name=title,
                    ),
                    True,
                    image,
                    {
                        'title': title,
                        'plot': obj.get('description') or '',
                    },
                )
                continue
            video = self.result_to_video(result)
            if not video:
                continue
            title, vid, image, plot, info = video
            author = result.get('author') if isinstance(result, dict) else None
            category = (
                result.get('category') if isinstance(result, dict) else None
            )
            if isinstance(result, dict) and isinstance(
                result.get('video'), dict
            ):
                nested = result['video']
                author = nested.get('author') or author
                category = nested.get('category') or category
            context = []
            if isinstance(author, dict) and author.get('id'):
                author_name = author.get('name') or str(author['id'])
                channel_url = self._with_limit(
                    'https://rutube.ru/api/video/person/%s/' % author['id']
                )
                context.append((
                    'Канал: %s' % author_name,
                    'Container.Update(%s)' % self.make_uri(
                        'videos', url=channel_url, name=author_name
                    ),
                ))
            if isinstance(category, dict) and category.get('id'):
                category_name = category.get('name') or str(category['id'])
                category_url = self._with_limit(
                    'https://rutube.ru/api/video/category/%s/'
                    % category['id']
                )
                context.append((
                    'Категория: %s' % category_name,
                    'Container.Update(%s)' % self.make_uri(
                        'videos', url=category_url, name=category_name
                    ),
                ))
            self.add_item(
                title,
                self.make_uri('play', id=vid, name=title),
                False,
                image,
                info,
                context or None,
            )
        if isinstance(data, dict) and data.get('next'):
            next_label = self.text(2001, 'следующая страница >>>')
            self.add_item(
                next_label,
                self.make_uri('videos', url=data['next'], name=name),
                True,
                self.inext,
                {'title': next_label},
            )

    def result_to_video(self, result):
        if not isinstance(result, dict):
            return None
        item = result
        if isinstance(result.get('video'), dict):
            item = result['video']
        elif isinstance(result.get('object'), dict):
            item = result['object']
        if item.get('is_paid') is True:
            return None
        if item.get('track_id') in (13212012,):
            return None
        title = item.get('title') or item.get('name') or ''
        vid = item.get('id')
        if not (isinstance(vid, str) and re.fullmatch(r'[0-9a-fA-F]{32}', vid)):
            vid = self.extract_video_id(
                item.get('video_url') or item.get('url') or ''
            )
        if not title or not vid:
            return None
        image = (
            item.get('thumbnail_url')
            or item.get('picture_url')
            or item.get('thumbnail')
            or item.get('picture')
            or self.icon
        )
        plot = item.get('description') or item.get('short_description') or ''
        author = item.get('author') if isinstance(item.get('author'), dict) else {}
        if author.get('name'):
            plot = '[B]%s[/B]\n\n%s' % (author['name'], plot)
        category = (
            item.get('category') if isinstance(item.get('category'), dict) else {}
        )
        created = item.get('publication_ts') or item.get('created_ts') or ''
        info = {
            'title': title,
            'plot': plot,
            'duration': item.get('duration') or 0,
        }
        if created:
            info['premiered'] = created[:10]
        if category.get('name'):
            info['genre'] = category['name']
        return title, vid, image, plot, info

    def _resolve_play_url(self, vid):
        data = self.get_json(
            'https://rutube.ru/api/play/options/%s/' % vid,
            params={
                'no_404': 'true',
                'referer': 'https://rutube.ru',
                'pver': 'v2',
            },
        )
        if not isinstance(data, dict):
            self.notify('Не удалось получить ссылку на видео')
            return None
        detail = data.get('detail')
        if detail:
            title = 'RuTube'
            description = ''
            try:
                languages = detail.get('languages') or []
                if languages:
                    title = languages[0].get('title') or title
                    description = languages[0].get('description') or ''
            except Exception:
                pass
            if detail.get('name') == 'stream_access_fail' or description:
                xbmcgui.Dialog().ok(title, description)
            else:
                self.notify(title)
            return None
        video_balancer = data.get('video_balancer')
        if isinstance(video_balancer, dict):
            play_url = video_balancer.get('m3u8') or video_balancer.get('default')
            if play_url:
                return play_url
        live_streams = data.get('live_streams')
        if isinstance(live_streams, dict):
            hls = live_streams.get('hls') or []
            if hls:
                first = hls[0]
                if isinstance(first, dict):
                    return first.get('url')
                return first
        iframe_url = data.get('iframe_url')
        if iframe_url:
            return self.resolve_iframe(iframe_url)
        if not data.get('has_video'):
            self.notify('Видео недоступно')
        else:
            self.notify('Не удалось найти поток видео')
        return None

    def resolve_iframe(self, iframe_url):
        url = self.normalize_url(iframe_url)
        if 'mediavitrina' in url:
            return self.resolve_mediavitrina(url)
        self.notify('Сторонний плеер не поддерживается')
        return None

    def resolve_mediavitrina(self, url):
        html = self.get_text(
            url,
            headers=self._headers(
                accept=HTML_ACCEPT, referer='https://rutube.ru/'
            ),
        )
        if not html:
            return None
        try:
            domains_raw = re.search(
                r'allowedDomains:\s*(\[.*?\])', html
            ).group(1)
            domains = json.loads(domains_raw)
            non_wild = [item for item in domains[::-1][:2] if '*' not in item]
            refer_host = non_wild[0] if non_wild else 'rutube.ru'
            players_tpl = re.search(r"url:\s*'([^']+)'", html).group(1)
            players_url = (
                players_tpl
                .replace('{{APPLICATION_ID}}', '')
                .replace('{{PLAYER_REFERER_HOSTNAME}}', refer_host)
                .replace('{{CONFIG_CHECKSUM_SHA256}}', '')
            )
            data = self.get_json(
                players_url,
                headers=self._headers(
                    accept=JSON_ACCEPT,
                    referer='https://mediavitrina.ru/',
                ),
            )
            if isinstance(data, dict):
                hls = data.get('hls')
                if isinstance(hls, list) and hls:
                    first = hls[0]
                    if isinstance(first, dict):
                        return first.get('url')
                    return first
                if isinstance(hls, str):
                    return hls
        except Exception as exc:
            self.log('mediavitrina error: %s' % exc, xbmc.LOGWARNING)
        return None

    def _select_quality(self, url):
        quality = (self.addon.getSetting('quality') or 'auto').lower()
        if quality == 'auto' or '.m3u8' not in url.lower():
            return url
        text = self.get_text(url)
        if not text or '#EXTM3U' not in text or '#EXT-X-STREAM-INF' not in text:
            return url
        lines = [line.strip() for line in text.splitlines()]
        variants = []
        for index, line in enumerate(lines):
            if not line.startswith('#EXT-X-STREAM-INF'):
                continue
            bw_match = re.search(r'BANDWIDTH=(\d+)', line)
            res_match = re.search(r'RESOLUTION=(\d+)x(\d+)', line)
            variant_url = None
            for next_line in lines[index + 1:]:
                if next_line and not next_line.startswith('#'):
                    variant_url = urllib.parse.urljoin(url, next_line)
                    break
            if not variant_url:
                continue
            variants.append({
                'url': variant_url,
                'bandwidth': int(bw_match.group(1)) if bw_match else 0,
                'height': int(res_match.group(2)) if res_match else 0,
            })
        unique = []
        seen = set()
        for variant in variants:
            key = (variant['height'], variant['bandwidth'])
            if key in seen:
                continue
            seen.add(key)
            unique.append(variant)
        if len(unique) <= 1:
            return url
        unique.sort(key=lambda item: (item['height'], item['bandwidth']))
        if quality == 'select':
            ordered = list(reversed(unique))
            labels = []
            for variant in ordered:
                resolution = (
                    '%dp' % variant['height']
                    if variant['height']
                    else '?'
                )
                labels.append(
                    '%s (%d kbps)'
                    % (resolution, variant['bandwidth'] // 1000)
                )
            selected = xbmcgui.Dialog().select(
                self.text(3000, 'Выбор качества'), labels
            )
            if selected < 0:
                return None
            return ordered[selected]['url']
        if quality == 'lq':
            candidates = [
                item for item in unique if item['bandwidth'] <= 1000000
            ]
            return candidates[-1]['url'] if candidates else unique[0]['url']
        if quality == 'mq':
            candidates = [
                item for item in unique
                if 1000001 <= item['bandwidth'] <= 1500000
            ]
            if candidates:
                return candidates[-1]['url']
            target = 1250000
        elif quality == 'hq':
            candidates = [
                item for item in unique
                if 1500001 <= item['bandwidth'] <= 2000000
            ]
            if candidates:
                return candidates[-1]['url']
            target = 1750000
        elif quality == 'hd':
            return unique[-1]['url']
        else:
            return url
        return min(
            unique, key=lambda item: abs(item['bandwidth'] - target)
        )['url']

    def _kodi_major(self):
        try:
            version = xbmc.getInfoLabel('System.BuildVersion')
            match = re.search(r'(\d+)', version)
            if match:
                return int(match.group(1))
        except Exception:
            pass
        return 21

    def play(self, video_id, url, name):
        vid = video_id or self.extract_video_id(url)
        if not vid:
            self.notify('Не удалось определить ID видео')
            xbmcplugin.setResolvedUrl(
                self.handle, False, xbmcgui.ListItem()
            )
            return
        play_url = self._resolve_play_url(vid)
        if not play_url:
            xbmcplugin.setResolvedUrl(
                self.handle, False, xbmcgui.ListItem()
            )
            return
        play_url = self._select_quality(play_url)
        if not play_url:
            xbmcplugin.setResolvedUrl(
                self.handle, False, xbmcgui.ListItem()
            )
            return
        item = xbmcgui.ListItem(path=play_url)
        is_hls = '.m3u8' in play_url.split('?')[0].lower()
        item.setMimeType('application/x-mpegURL' if is_hls else 'video/mp4')
        item.setContentLookup(False)
        if is_hls:
            item.setProperty('inputstream', 'inputstream.adaptive')
            if self._kodi_major() < 21:
                item.setProperty('inputstream.adaptive.manifest_type', 'hls')
        xbmcplugin.setResolvedUrl(self.handle, True, item)


ruTube = RuTube()
ruTube.main()
