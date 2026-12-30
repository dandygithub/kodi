#!/usr/bin/python
# Writer (c) 2014-2021, MrStealth, dandy
# -*- coding: utf-8 -*-

import os
import json
import html
import urllib.request, urllib.parse, urllib.error
import urllib.request, urllib.error, urllib.parse
import sys
import re
import socket
import xbmc
import xbmcplugin
import xbmcgui
import xbmcaddon
import requests
import XbmcHelpers
common = XbmcHelpers

import Translit as translit
translit = translit.Translit()

from operator import itemgetter

from videohosts import host_manager

import SearchHistory as history

socket.setdefaulttimeout(120)

SORT_OPTIONS = [
    ('date', 'desc', 'По дате (сначала новые)'),
    ('date', 'asc', 'По дате (сначала старые)'),
    ('rating', 'desc', 'По популярности'),
    ('news_read', 'desc', 'По посещаемости'),
    ('comm_num', 'desc', 'По комментариям'),
    ('title', 'asc', 'По алфавиту (А-Я)'),
    ('title', 'desc', 'По алфавиту (Я-А)'),
    ('kp_rating', 'desc', 'По рейтингу Кинопоиск'),
    ('imdb_rating', 'desc', 'По рейтингу IMDb'),
]

class Kinokong():
    def __init__(self):
        self.id = 'plugin.video.kinokong.net'
        self.addon = xbmcaddon.Addon(self.id)
        self.icon = self.addon.getAddonInfo('icon')
        self.path = self.addon.getAddonInfo('path')
        self.profile = self.addon.getAddonInfo('profile')

        self.language = self.addon.getLocalizedString

        self.handle = int(sys.argv[1])
        self.params = sys.argv[2]

        self.domain = self.addon.getSetting('domain')
        self.url = 'https://'  + self.domain

        self.inext = os.path.join(self.path, 'resources/icons/next.png')
        self.debug = False
        
        self.news = self.addon.getSetting('news')
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
        })
        self._menu_cache = None

    def text(self, string_id, default=''):
        try:
            value = self.language(string_id)
        except Exception:
            value = ''
        return value or default

    def make_uri(self, mode, **params):
        params['mode'] = mode
        return sys.argv[0] + '?' + urllib.parse.urlencode(params)

    def normalize_url(self, url):
        url = (url or '').strip()
        if url.startswith('//'):
            return 'https:' + url
        if url.startswith('/'):
            return self.url + url
        if url.startswith('http://'):
            return 'https://' + url[len('http://'):]
        return url

    def abs_image(self, src):
        src = (src or '').strip()
        if not src:
            return self.icon
        if src.startswith('//'):
            return 'https:' + src
        if src.startswith('http'):
            return src
        if src.startswith('/'):
            return self.url + src
        return self.url + '/' + src

    def clean_text(self, value):
        value = re.sub(r'<[^>]+>', '', value or '')
        return html.unescape(value).replace('\xa0', ' ').strip()

    def parse_menu_link(self, raw):
        count_match = re.search(r'<b>(.*?)</b>', raw or '', re.S)
        count = self.clean_text(count_match.group(1)) if count_match else ''
        label = self.clean_text(re.sub(r'<b>.*?</b>', '', raw or '', flags=re.S))
        if count and count.isdigit():
            return '%s (%s)' % (label, count)
        return label

    def parse_params(self):
        query = self.params.split('?', 1)[1] if '?' in self.params else ''
        parsed = urllib.parse.parse_qs(query)
        return {key: values[-1] for key, values in parsed.items() if values}

    def fetch_html(self, url, post_data=None, headers=None):
        url = self.normalize_url(url)
        try:
            if post_data is not None:
                response = self.session.post(url, data=post_data, headers=headers, timeout=40)
            else:
                response = self.session.get(url, headers=headers, timeout=40)
        except Exception as e:
            self.log("fetch_html error %s: %s" % (url, e))
            return None
        if response.status_code != 200:
            self.log("fetch_html HTTP %s: %s" % (response.status_code, url))
            return None
        raw = response.content or b''
        try:
            return raw.decode('cp1251')
        except Exception:
            return raw.decode('utf-8', 'replace')

    def add_folder_item(self, label, uri, image=None):
        item = xbmcgui.ListItem(label)
        image = image or self.icon
        item.setArt({'thumb': image, 'icon': image})
        xbmcplugin.addDirectoryItem(self.handle, uri, item, True)

    def main(self):
        self.log("Addon: %s"  % self.id)
        self.log("Handle: %d" % self.handle)
        self.log("Params: %s" % self.params)

        params = self.parse_params()
        mode = params.get('mode')
        url = params.get('url')
        page = params.get('page') or 1
        season = params.get('season')
        episode = params.get('episode')
        manifest_type = params.get('manifest_type') or ''
        headers = params.get('headers') or ''
        manifest_headers = params.get('manifest_headers') or ''
        sort = params.get('sort') or ''
        direction = params.get('dir') or ''
        section = params.get('section') or ''
        group = params.get('group') or ''
        keyword = params.get('keyword')
        external = 'main' if 'main' in params else None
        if not external:
            external = 'usearch' if 'usearch' in params else None

        if mode == 'play':
            self.playItem(url, manifest_type, headers, manifest_headers)
        elif mode == 'search':
            self.search(keyword, external, page)
        elif mode == 'history':
            self.history()
        elif mode == 'categories':
            self.listCategories(url)
        elif mode == 'section':
            self.sectionMenu(section)
        elif mode == 'group':
            self.groupItems(section, group)
        elif mode == 'years':
            self.yearsMenu()
        elif mode == 'top':
            self.topMenu()
        elif mode == 'top_list':
            self.topItems(url)
        elif mode == 'sort':
            self.sortMenu(url, page, sort, direction)
        elif mode == 'podborka':
            self.podborka(url)
        elif mode == 'show':
            self.getFilmInfo(url, season, episode)
        elif mode == 'category':
            self.getCategoryItems(url, page, sort, direction)
        elif mode is None:
            self.menu()

    def menu(self):
        items = [
            ('[COLOR=FF00FF00]%s[/COLOR]' % self.text(2000, 'Поиск'), self.make_uri('search')),
            ('[COLOR=FF00FF00]%s[/COLOR]' % self.text(2002, 'История поиска'), self.make_uri('history')),
            ('[COLOR=FF00FFF0]%s[/COLOR]' % self.text(1000, 'Категории'), self.make_uri('categories', url=self.url)),
            ('[COLOR=FF00FFF0]Фильмы[/COLOR]', self.make_uri('section', section='films')),
            ('[COLOR=FF00FFF0]Сериалы[/COLOR]', self.make_uri('section', section='serials')),
            ('[COLOR=FF00FFF0]Аниме[/COLOR]', self.make_uri('section', section='anime')),
            ('[COLOR=FF00FFF0]Топ[/COLOR]', self.make_uri('top')),
            ('[COLOR=orange]%s[/COLOR]' % self.text(1003, 'Лучшие подборки'), self.make_uri('podborka', url=self.url + '/kino-podborka.html')),
            ('[COLOR=orange]Новинки[/COLOR]', self.make_uri('category', url=self.url + '/' + ((self.news or '').strip('/') or 'kino/novinki-2026') + '/', page=1)),
        ]
        for label, uri in items:
            self.add_folder_item(label, uri)
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def get_top_menu(self):
        if self._menu_cache is not None:
            return self._menu_cache
        menu = {}
        content = self.fetch_html(self.url + '/')
        if content:
            match = re.search(r'<ul[^>]*class="[^"]*top-menu[^"]*"[^>]*>(.*?)</ul>', content, re.S)
            menu_html = match.group(1) if match else ''
            for li in re.findall(r'<li[^>]*>(.*?)</li>', menu_html, re.S):
                anchor = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', li, re.S)
                if not anchor:
                    continue
                title = self.clean_text(anchor.group(2))
                href = html.unescape(anchor.group(1)).strip()
                entry = {'title': title, 'url': href, 'groups': [], 'links': []}
                for span in re.findall(r'<span[^>]*>(.*?)</span>', li, re.S):
                    ems = re.findall(r'<em[^>]*>(.*?)</em>', span, re.S)
                    if not ems:
                        for h, raw in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', span, re.S):
                            entry['links'].append((self.clean_text(raw), html.unescape(h).strip()))
                        continue
                    for em in ems:
                        tokens = re.findall(r'<i[^>]*class="kgm-t"[^>]*>(.*?)</i>|<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', em, re.S)
                        heading = None
                        links = []
                        for heading_raw, h, raw in tokens:
                            if heading_raw:
                                if heading is not None:
                                    entry['groups'].append((heading, links))
                                heading = self.clean_text(heading_raw)
                                links = []
                            elif h:
                                href_item = html.unescape(h).strip()
                                if not href_item or href_item == '#' or 'raspisanie' in href_item:
                                    continue
                                links.append((self.parse_menu_link(raw), href_item))
                        if heading is not None:
                            entry['groups'].append((heading, links))
                menu[title] = entry
        self._menu_cache = menu
        return menu

    def find_group(self, section_title, heading_query):
        menu = self.get_top_menu()
        entry = menu.get(section_title)
        if not entry:
            for value in menu.values():
                if value.get('title') == section_title:
                    entry = value
                    break
        if not entry:
            return []
        for heading, links in entry.get('groups', []):
            if heading_query.lower() in heading.lower():
                return links
        return []

    def get_years(self):
        menu = self.get_top_menu()
        entry = menu.get('Год')
        years = []
        if entry:
            for heading, links in entry.get('groups', []):
                years.extend(links)
        return years

    def sectionMenu(self, section):
        entries = []
        if section == 'films':
            entries = [
                ('Жанры', self.make_uri('group', section='films', group='Жанры')),
                ('Подборки', self.make_uri('group', section='films', group='Подборки')),
                ('По годам', self.make_uri('years')),
                ('Все фильмы', self.make_uri('category', url=self.url + '/kino/', page=1)),
            ]
        elif section == 'serials':
            entries = [
                ('Жанры', self.make_uri('group', section='serials', group='Жанры')),
                ('Страны и платформы', self.make_uri('group', section='serials', group='Страны и платформы')),
                ('По каналам', self.make_uri('group', section='serials', group='По каналам')),
                ('Все сериалы', self.make_uri('category', url=self.url + '/serialo/', page=1)),
            ]
        elif section == 'anime':
            entries = [
                ('Жанры', self.make_uri('group', section='anime', group='Жанры')),
                ('Все аниме', self.make_uri('category', url=self.url + '/animes/', page=1)),
            ]
        for label, uri in entries:
            self.add_folder_item(label, uri)
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def groupItems(self, section, group):
        mapping = {'films': 'Фильмы', 'serials': 'Сериалы', 'anime': 'Аниме'}
        links = self.find_group(mapping.get(section, section), group or '')
        for label, href in links:
            self.add_folder_item(
                label,
                self.make_uri('category', url=self.normalize_url(href), page=1)
            )
        if not links:
            self.showErrorMessage('Раздел не найден')
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def yearsMenu(self):
        years = self.get_years()
        if not years:
            years = self.find_group('Фильмы', 'По годам')
        for label, href in years:
            if 'treiler' in href.lower():
                continue
            self.add_folder_item(
                label,
                self.make_uri('category', url=self.normalize_url(href), page=1)
            )
        if not years:
            self.showErrorMessage('Годы не найдены')
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def topMenu(self):
        menu = self.get_top_menu()
        entry = menu.get('Топ')
        links = entry.get('links', []) if entry else []
        filtered = [(label, href) for label, href in links if 'do=top' in href]
        if not filtered:
            filtered = [
                ('По рейтингу', '/?do=top&mode=rating'),
                ('По просмотрам', '/?do=top&mode=views'),
                ('По комментариям', '/?do=top&mode=comments'),
            ]
        for label, href in filtered:
            self.add_folder_item(
                label,
                self.make_uri('top_list', url=self.normalize_url(href))
            )
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def topItems(self, url):
        text = self.fetch_html(url)
        rows = []
        if text:
            rows = re.findall(
                r"<tr>\s*<td[^>]*>\s*(\d+)\s*</td>\s*<td[^>]*>\s*<a[^>]*href=['\"]([^'\"]+)['\"][^>]*>(.*?)</a>.*?</td>\s*<td[^>]*>\s*([^<]*)</td>",
                text, re.S
            )
        seen = set()
        count = 0
        for rank, href, raw_title, value in rows:
            href = html.unescape(href).strip()
            if not href or href in seen:
                continue
            seen.add(href)
            title = self.clean_text(raw_title)
            value = self.clean_text(value)
            if not title:
                continue
            label = '#%s %s' % (rank, title)
            if value:
                label += ' [COLOR=lightgreen][%s][/COLOR]' % value
            item = xbmcgui.ListItem(label)
            item.setArt({'thumb': self.icon, 'icon': self.icon})
            item.setInfo('video', {'title': title, 'plot': 'Значение: %s' % value if value else title})
            xbmcplugin.addDirectoryItem(
                self.handle,
                self.make_uri('show', url=self.normalize_url(href)),
                item,
                True
            )
            count += 1
        if not count:
            self.showErrorMessage('Не удалось загрузить топ')
        xbmcplugin.setContent(self.handle, 'movies')
        xbmcplugin.endOfDirectory(self.handle, True)

    def sortLabel(self, sort, direction):
        if not sort:
            return SORT_OPTIONS[0][2]
        for key, dir_, label in SORT_OPTIONS:
            if key == sort and dir_.lower() == (direction or 'desc').lower():
                return label
        for key, dir_, label in SORT_OPTIONS:
            if key == sort:
                return label
        return SORT_OPTIONS[0][2]

    def sortMenu(self, url, page, sort, direction):
        current = self.sortLabel(sort, direction)
        for key, dir_, label in SORT_OPTIONS:
            is_current = label == current and (sort or (key == 'date' and dir_ == 'desc'))
            display = '[COLOR=lightgreen]%s[/COLOR]' % label if is_current else label
            uri = self.make_uri(
                'category',
                url=self.normalize_url(url),
                page=page or 1,
                sort=key,
                dir=dir_
            )
            self.add_folder_item(display, uri)
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def getCategoryItems(self, url, page, sort='', direction=''):
        base_url = self.normalize_url(url).replace('/serials/', '/serialo/').rstrip('/')
        try:
            page_number = int(page)
        except Exception:
            page_number = 1
        if page_number <= 1:
            page_url = base_url + '/'
        else:
            page_url = "%s/page/%s/" % (base_url, str(page_number))
        post_data = None
        if sort:
            post_data = {
                'dlenewssortby': sort,
                'dledirection': (direction or 'desc').lower(),
                'set_new_sort': 'dle_sort_cat',
                'set_direction_sort': 'dle_direction_cat',
            }
        text = self.fetch_html(page_url, post_data=post_data)
        if text is None:
            self.showErrorMessage("Ошибка загрузки категории")
            xbmcplugin.endOfDirectory(self.handle, False)
            return

        sort_display = 'Сортировка: %s' % self.sortLabel(sort, direction)
        if '/tags/' not in base_url:
            self.add_folder_item(
                '[COLOR=orange]%s[/COLOR]' % sort_display,
                self.make_uri('sort', url=base_url, page=page_number, sort=sort, dir=direction)
            )

        marker = '<div class="owl-item item-main">'
        blocks = []
        for part in text.split(marker)[1:]:
            cut = part.find('<div class="basenavi">')
            if cut >= 0:
                part = part[:cut]
            blocks.append(part)

        for block in blocks:
            title_match = re.search(
                r'<h2 class="main-sliders-title">\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                block, re.S
            )
            if not title_match:
                continue
            link = html.unescape(title_match.group(1).strip())
            title = self.clean_text(title_match.group(2))
            if not title or not link:
                continue
            link = self.normalize_url(link)

            image_match = re.search(
                r'<div class="main-sliders-img">.*?<img[^>]*(?:data-src|src)="([^"]+)"',
                block, re.S
            )
            image = self.abs_image(html.unescape(image_match.group(1))) if image_match else self.icon

            genres = []
            em_match = re.search(r'<em>(.*?)</em>', block, re.S)
            if em_match:
                for genre_item in re.findall(r'<a[^>]*>(.*?)</a>', em_match.group(1), re.S):
                    genre_item = self.clean_text(genre_item)
                    if genre_item:
                        genres.append(genre_item)
            genre = self.encode(', '.join(genres))

            desc_match = re.search(
                r'<span class="main-sliders-popup">.*?<i>(.*?)</i>', block, re.S
            )
            description = self.clean_text(desc_match.group(1)) if desc_match else ''
            quality_match = re.search(
                r'<span class="main-sliders-popup">.*?<b>(.*?)</b>', block, re.S
            )
            quality = self.clean_text(quality_match.group(1)) if quality_match else ''
            if not quality:
                quality = 'NONE'
            title_label = title + " [COLOR=lightgreen][" + quality + "][/COLOR]"

            item = xbmcgui.ListItem(title_label)
            item.setArt({'thumb': image, 'icon': image})
            item.setInfo('video', {'title': title_label, 'genre': genre, 'plot': description})
            xbmcplugin.addDirectoryItem(
                self.handle,
                self.make_uri('show', url=link),
                item,
                True
            )

        nav_match = re.search(r'<div class="navigation">(.*?)</div>', text, re.S)
        if nav_match and ('page/%d/' % (page_number + 1)) in nav_match.group(1):
            item = xbmcgui.ListItem(
                "[COLOR=orange]" + self.text(9000, 'Следующая страница ...') + "[/COLOR]"
            )
            item.setArt({'thumb': self.inext, 'icon': self.inext})
            next_params = {'url': base_url, 'page': page_number + 1}
            if sort:
                next_params['sort'] = sort
                next_params['dir'] = direction
            xbmcplugin.addDirectoryItem(
                self.handle,
                self.make_uri('category', **next_params),
                item,
                True
            )

        xbmcplugin.setContent(self.handle, 'movies')
        xbmcplugin.endOfDirectory(self.handle, True)

    def podborka(self, url):
        self.log("*** podborka for url %s " % url)
        text = self.fetch_html(url)
        if text:
            for match in re.finditer(r'<a([^>]*)class="podborki-item"([^>]*)>(.*?)</a>', text, re.S):
                attrs = match.group(1) + ' ' + match.group(2)
                href_match = re.search(r'href="([^"]+)"', attrs)
                if not href_match:
                    continue
                href = html.unescape(href_match.group(1)).strip()
                block = match.group(3)
                title_match = re.search(
                    r'<span[^>]*class="podborki-title"[^>]*>(.*?)</span>', block, re.S
                )
                title = self.clean_text(title_match.group(1)) if title_match else ''
                if not title:
                    continue
                img_match = re.search(r'<img[^>]*src="([^"]+)"', block)
                image = self.abs_image(img_match.group(1)) if img_match else self.icon
                item = xbmcgui.ListItem(title)
                item.setArt({'thumb': image, 'icon': image})
                item.setInfo('video', {'title': title})
                xbmcplugin.addDirectoryItem(
                    self.handle,
                    self.make_uri('category', url=self.normalize_url(href), page=1),
                    item,
                    True
                )
        xbmcplugin.setContent(self.handle, 'movies')
        xbmcplugin.endOfDirectory(self.handle, True)

    def getFilmInfo(self, url, season=None, episode=None):
        self.log("*** getFilmInfo for url %s season=%s episode=%s" % (url, season, episode))
        if not url:
            self.showErrorMessage("Не указана ссылка")
            xbmcplugin.endOfDirectory(self.handle, False)
            return
        content = self.fetch_html(url)
        if content is None:
            self.showErrorMessage("Ошибка загрузки страницы")
            xbmcplugin.endOfDirectory(self.handle, False)
            return

        title = ''
        image = ''
        h1_match = re.search(r'<h1[^>]*>(.*?)</h1>', content, re.S)
        if h1_match:
            title = self.strip(html.unescape(h1_match.group(1))).strip()
        image_match = re.search(r'<img[^>]*id="imgbigp"[^>]*src="([^"]+)"', content)
        if not image_match:
            image_match = re.search(r'<img[^>]*src="([^"]+)"[^>]*id="imgbigp"', content)
        if image_match:
            image = html.unescape(image_match.group(1)).strip()
        if image and not image.startswith('http'):
            image = self.url + image
        if not image:
            image = self.icon

        newtabs = ''
        tabs_match = re.search(r'<ul[^>]*class="[^"]*newTabs[^"]*"[^>]*>(.*?)</ul>', content, re.S)
        if tabs_match:
            newtabs = tabs_match.group(0)

        season_number = None
        episode_number = None
        try:
            if season is not None and str(season) != '':
                season_number = int(season)
        except Exception:
            season_number = None
        try:
            if episode is not None and str(episode) != '':
                episode_number = int(episode)
        except Exception:
            episode_number = None

        players = self.get_reyhoho_players(newtabs, content)
        if players:
            seasons, player, errors = host_manager.get_reyhoho_seasons_with_fallback(
                players, preferred='collaps', referer=self.url, log=self.log
            )
            if season_number is None:
                if seasons:
                    self.show_seasons(seasons, url, title, image)
                    return
                streams, player, errors = host_manager.resolve_reyhoho_players(
                    players, preferred='collaps', quality=None, referer=self.url, log=self.log
                )
                if streams:
                    self.show_streams(streams, title, image)
                    return
            elif seasons:
                current_season = None
                for item in seasons:
                    if item.get('number') == season_number:
                        current_season = item
                        break
                if current_season:
                    if episode_number is None:
                        self.show_episodes(current_season, url, title, image, season_number)
                        return
                    streams, player, errors = host_manager.resolve_reyhoho_players(
                        players, preferred='collaps', season=season_number,
                        episode=episode_number, quality=None, referer=self.url,
                        log=self.log
                    )
                    if streams:
                        self.show_streams(streams, title, image, season_number, episode_number)
                        return

        if newtabs:
            try:
                manifest_links, subtitles, old_season, old_episode = host_manager.get_playlist(newtabs)
            except Exception as e:
                self.log("old get_playlist error: %s" % e)
                manifest_links = {}
            if manifest_links:
                self.show_old_playlist(
                    manifest_links, subtitles, old_season, old_episode, title, image
                )
                return

        self.showErrorMessage("Не удалось найти источник видео")
        xbmcplugin.endOfDirectory(self.handle, False)

    def get_reyhoho_players(self, newtabs, content):
        players = []
        seen = set()
        source = newtabs or content
        for match in re.finditer(r'<li[^>]*data-iframe="([^"]+)"[^>]*>(.*?)</li>', source, re.S):
            iframe_url = match.group(1).strip()
            label = self.strip(match.group(2))
            if not iframe_url or '/trailer' in iframe_url.lower() or 'трейлер' in label.lower():
                continue
            if iframe_url.startswith('//'):
                iframe_url = 'https:' + iframe_url
            elif iframe_url.startswith('/'):
                iframe_url = self.url + iframe_url
            ptype = self.detect_player_type(iframe_url)
            if ptype and iframe_url not in seen:
                seen.add(iframe_url)
                players.append({'type': ptype, 'iframeUrl': iframe_url})
        if not players:
            for iframe_url in common.parseDOM(source, "iframe", ret="src"):
                iframe_url = iframe_url.strip()
                if iframe_url.startswith('//'):
                    iframe_url = 'https:' + iframe_url
                ptype = self.detect_player_type(iframe_url)
                if ptype and iframe_url not in seen:
                    seen.add(iframe_url)
                    players.append({'type': ptype, 'iframeUrl': iframe_url})
        return players

    def detect_player_type(self, url):
        url = (url or '').lower()
        if any(x in url for x in ('datavex', 'ortified', 'collaps', 'buildplayer', 'zombie-film')):
            return 'collaps'
        if any(x in url for x in ('stravers', 'serseya', 'alloha', 'standoffyc')):
            return 'alloha'
        return None

    def show_seasons(self, seasons, url, title, image):
        for season in seasons:
            number = season.get('number')
            label = season.get('title') or ('%s %s' % (self.language(5000) or 'Сезон', number))
            uri = sys.argv[0] + '?mode=show&url=%s&season=%s' % (
                urllib.parse.quote_plus(url), str(number)
            )
            item = xbmcgui.ListItem(label)
            item.setArt({'thumb': image, 'icon': image})
            item.setInfo('video', {'title': label, 'tvshowtitle': title})
            xbmcplugin.addDirectoryItem(self.handle, uri, item, True)
        xbmcplugin.setContent(self.handle, 'seasons')
        xbmcplugin.endOfDirectory(self.handle, True)

    def show_episodes(self, season, url, title, image, season_number):
        for episode in season.get('episodes') or []:
            number = episode.get('number')
            label = episode.get('title') or ('%s %s' % (self.language(5001) or 'Серия', number))
            uri = sys.argv[0] + '?mode=show&url=%s&season=%s&episode=%s' % (
                urllib.parse.quote_plus(url), str(season_number), str(number)
            )
            item = xbmcgui.ListItem(label)
            item.setArt({'thumb': image, 'icon': image})
            item.setInfo('video', {
                'title': label,
                'tvshowtitle': title,
                'season': int(season_number),
                'episode': int(number),
            })
            xbmcplugin.addDirectoryItem(self.handle, uri, item, True)
        xbmcplugin.setContent(self.handle, 'episodes')
        xbmcplugin.endOfDirectory(self.handle, True)

    def show_streams(self, streams, title, image, season=None, episode=None):
        suffix = ''
        if season is not None and episode is not None:
            suffix = ' - s%02de%02d' % (int(season), int(episode))
        for stream in streams:
            stream_url = stream.get('url') or ''
            if not stream_url:
                continue
            label = stream.get('label') or self.language(5003) or 'Онлайн'
            film_title = '[COLOR=lightgreen][%s][/COLOR] %s%s' % (label, title, suffix)
            manifest_type = stream.get('manifest_type') or (
                'hls' if '.m3u8' in stream_url.split('?')[0].lower() else ''
            )
            headers = stream.get('headers') or {}
            manifest_headers = stream.get('manifest_headers') or headers
            uri = sys.argv[0] + '?mode=play&url=%s&manifest_type=%s&headers=%s&manifest_headers=%s' % (
                urllib.parse.quote_plus(stream_url),
                urllib.parse.quote_plus(manifest_type),
                urllib.parse.quote_plus(json.dumps(headers, ensure_ascii=False)),
                urllib.parse.quote_plus(json.dumps(manifest_headers, ensure_ascii=False)),
            )
            item = xbmcgui.ListItem(film_title)
            item.setArt({'thumb': image, 'icon': image})
            info = {'title': film_title, 'plot': title, 'tvshowtitle': title}
            if season is not None and episode is not None:
                info['season'] = int(season)
                info['episode'] = int(episode)
            item.setInfo('video', info)
            item.setProperty('IsPlayable', 'true')
            xbmcplugin.addDirectoryItem(self.handle, uri, item, False)
        xbmcplugin.setContent(self.handle, 'episodes' if season is not None else 'movies')
        xbmcplugin.endOfDirectory(self.handle, True)

    def show_old_playlist(self, manifest_links, subtitles, season, episode, title, image):
        if season and episode:
            title = title + " - s%se%s" % (str(season).zfill(2), str(episode).zfill(2))
        for quality, link in sorted(iter(manifest_links.items()), key=itemgetter(0)):
            film_title = "[COLOR=lightgreen][%s][/COLOR] %s" % (str(quality), title)
            uri = sys.argv[0] + '?mode=play&url=%s' % urllib.parse.quote_plus(link)
            item = xbmcgui.ListItem(film_title)
            item.setArt({'thumb': image, 'icon': image})
            item.setInfo('video', {'title': film_title, 'label': film_title, 'plot': film_title})
            item.setProperty('IsPlayable', 'true')
            if subtitles:
                try:
                    item.setSubtitles([subtitles])
                except Exception:
                    pass
            xbmcplugin.addDirectoryItem(self.handle, uri, item, False)
        xbmcplugin.setContent(self.handle, 'movies')
        xbmcplugin.endOfDirectory(self.handle, True)

    def getFilmInfo_(self, url):
        print("*** getFilmInfo for url %s " % url)
        response = common.fetchPage({"link": url})

        container = common.parseDOM(response["content"].decode("utf-8"), "div", attrs={"id": "container"})
        js_container = common.parseDOM(response["content"].decode("utf-8"), "div", attrs={"class": "section"})
        source2 = common.parseDOM(response["content"].decode("utf-8"), "div", attrs={"id": "players"})[0]
        try:
            source = common.parseDOM(js_container, "script", attrs={"type": "text/javascript"})[6]
        except:
            source = source2    

        title = self.encode(common.parseDOM(container, "h1")[0])
        image = common.parseDOM(container, "img", attrs={"id": "imgbigp"}, ret="src")[0]
        quality = common.parseDOM(container, "div", attrs={"class": "full-quality"})
    
        movie = source.split('file":"')[-1].split('"};')[0] if 'file":"' in source else None
        if (not movie):
            movie = source2.split('file:"')[-1].split('"')[0] if 'file:"' in source2 else None
    
        playlist = source.split(',pl:"')[-1].split('"};')[0] if ',pl:"' in source else None
        playlist = playlist.split('",')[0] if playlist and '",' in playlist else playlist

        labels = {
            'title': title,
            'genre': 'genres',
            'plot': 'description',
            'playCount': 0,
            'year': 1970,
            'rating' : 0
        }

        if not playlist:
            links = movie.replace(' or ', ',').split(',') if(',' or ' or ') in movie else [movie]
            image = image if 'http' in image else self.url+image
            format = quality[0] if quality else ''

            for i, link in enumerate(links):
                if ("]" in link):
                    link = link.split("]")[1]
            
                if '_720' in link:
                    quality = '720P'
                else:
                    quality = '480P'

                link_title = "%s [%s - %s]" % (title, quality, format)
                link_title = link_title.replace(self.language(5002).encode('utf-8'), '').replace('720 hd', '')

                uri = sys.argv[0] + '?mode=play&url=%s' % link
                item = xbmcgui.ListItem(link_title)
                item.setArt({ 'thumb': image, 'icon' : image })

                item.setInfo(type='Video', infoLabels={})
                item.setProperty('IsPlayable', 'true')
                xbmcplugin.addDirectoryItem(self.handle, uri, item, False)

            xbmcplugin.setContent(self.handle, 'files')

        else:
            headers = {
                "Host": self.domain,
                "Referer": url,
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/57.0.2987.133 Safari/537.36"
            }
            
            request = urllib.request.Request(playlist, dict(""), headers)
            request.get_method = lambda: 'GET'
            response = eval(urllib.request.urlopen(request).read().decode("utf-8"))

            if 'playlist' in response['playlist'][0]:
                print("This is a season multiple seasons")

                for season in response['playlist']:
                    episods = season['playlist']

                    for episode in episods:
                        etitle =  episode['comment'].replace('<br>', '  ')
                        url = episode['file'].split(',')[-1] if '_720' in episode['file'] else episode['file'].split(',')[0]
                        uri = sys.argv[0] + '?mode=play&url=%s' % url
                        item = xbmcgui.ListItem(etitle.replace('<br>', '  '))
                        item.setArt({ 'thumb': image, 'icon' : image })
                        item.setInfo(type='Video', infoLabels=labels)
                        item.setProperty('IsPlayable', 'true')
                        xbmcplugin.addDirectoryItem(self.handle, uri, item, False)
            else:
                print("This is one season")
                for episode in response['playlist']:
                    try:
                        etitle = episode['comment']
                    except KeyError:
                        etitle = episode['commet']

                    url = episode['file'].split(',')[-1] if '_720' in episode['file'] else episode['file'].split(',')[0]
                    uri = sys.argv[0] + '?mode=play&url=%s' % url
                    item = xbmcgui.ListItem(etitle.replace('<br>', '  '))
                    item.setArt({ 'thumb': image, 'icon' : image })                    
                    item.setInfo(type='Video', infoLabels=labels)
                    item.setProperty('IsPlayable', 'true')
                    xbmcplugin.addDirectoryItem(self.handle, uri, item, False)

            xbmcplugin.setContent(self.handle, 'episodes')

        xbmcplugin.endOfDirectory(self.handle, True)


    def listCategories(self, url):
        self.log("list categories")
        menu = self.get_top_menu()
        items = []
        for title, entry in menu.items():
            if title in ('Год', 'Топ'):
                continue
            href = entry.get('url') or ''
            if not href or href == '#':
                continue
            link = self.normalize_url(href).replace('/serials/', '/serialo/')
            items.append((title, link))
        if not items:
            items = [
                ('Фильмы', self.url + '/kino/'),
                (self.text(1001, 'Сериалы'), self.url + '/serialo/'),
                (self.text(1002, 'Мультфильмы'), self.url + '/multiki/'),
                ('Аниме', self.url + '/animes/'),
                ('ТВ-шоу', self.url + '/doc/'),
            ]
        for title, link in items:
            self.add_folder_item(
                self.encode(title),
                self.make_uri('category', url=link, page=1)
            )
        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def getPlaylist(self, url):
        self.log("getPlaylist")

    def kodi_major(self):
        try:
            version = xbmc.getInfoLabel('System.BuildVersion')
            match = re.search(r'(\d+)', version or '')
            if match:
                return int(match.group(1))
        except Exception:
            pass
        return 21

    def playItem(self, url, manifest_type='', headers_raw='', manifest_headers_raw=''):
        if not url:
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        headers = {}
        if headers_raw:
            try:
                headers = json.loads(headers_raw)
            except Exception:
                headers = {}
        manifest_headers = {}
        if manifest_headers_raw:
            try:
                manifest_headers = json.loads(manifest_headers_raw)
            except Exception:
                manifest_headers = {}
        if not manifest_headers:
            manifest_headers = headers
        if ' or ' in url:
            link = url.split(' or ')[-1]
        else:
            link = url
        link = link.strip()
        is_hls = manifest_type == 'hls' or '.m3u8' in link.split('?')[0].lower()
        if is_hls:
            item = xbmcgui.ListItem(path=link)
            item.setMimeType('application/x-mpegURL')
            item.setContentLookup(False)
            item.setProperty('inputstream', 'inputstream.adaptive')
            if headers:
                item.setProperty(
                    'inputstream.adaptive.stream_headers',
                    urllib.parse.urlencode(headers)
                )
            if manifest_headers:
                item.setProperty(
                    'inputstream.adaptive.manifest_headers',
                    urllib.parse.urlencode(manifest_headers)
                )
            if self.kodi_major() < 21:
                item.setProperty('inputstream.adaptive.manifest_type', 'hls')
        else:
            if headers:
                item = xbmcgui.ListItem(path=link + '|' + urllib.parse.urlencode(headers))
            else:
                item = xbmcgui.ListItem(path=link + "|Referer=" + self.url)
        xbmcplugin.setResolvedUrl(self.handle, True, item)

    def getUserInput(self):
        kbd = xbmc.Keyboard()
        kbd.setDefault('')
        kbd.setHeading(self.text(4000, 'Поиск'))
        kbd.doModal()
        keyword = None

        if kbd.isConfirmed():
            keyword = kbd.getText()
            if keyword and self.addon.getSetting('translit') == 'true':
                keyword = translit.rus(keyword)
            if keyword:
                history.add_to_history(keyword)

        return keyword

    def history(self):
        words = history.get_history()
        for word in reversed(words):
            uri = self.make_uri('search', keyword=word, main=1)
            item = xbmcgui.ListItem(word)
            item.setArt({'thumb': self.icon, 'icon': self.icon})
            xbmcplugin.addDirectoryItem(self.handle, uri, item, True)

        xbmcplugin.setContent(self.handle, 'files')
        xbmcplugin.endOfDirectory(self.handle, True)

    def search(self, keyword, external, page=1):
        if not keyword:
            keyword = self.getUserInput()
        if not keyword:
            return
        try:
            page_number = int(page)
        except Exception:
            page_number = 1
        try:
            story = keyword.encode('cp1251')
        except Exception:
            story = keyword
        post_data = {
            'do': 'search',
            'subaction': 'search',
            'search_start': page_number,
            'result_from': (page_number - 1) * 35 + 1,
            'full_search': 0,
            'story': story,
            'sortby': 'date',
            'resorder': 'desc',
            'titleonly': 0,
        }
        text = self.fetch_html(self.url + '/', post_data=post_data)
        if text is None:
            self.showErrorMessage('Ошибка поиска')
            xbmcplugin.endOfDirectory(self.handle, False)
            return

        hits = re.findall(r'<article[^>]*class="kg-search-hit"[^>]*>(.*?)</article>', text, re.S)
        for block in hits:
            title_match = re.search(
                r'<a[^>]*class="kg-search-hit-title"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                block, re.S
            )
            if not title_match:
                continue
            href = html.unescape(title_match.group(1)).strip()
            title = self.clean_text(title_match.group(2))
            if not title or not href:
                continue
            img_match = re.search(r'<img[^>]*src="([^"]+)"', block)
            image = self.abs_image(img_match.group(1)) if img_match else self.icon
            muted = re.search(r'<div[^>]*class="kg-search-hit-muted"[^>]*>(.*?)</div>', block, re.S)
            year = ''
            genre = ''
            if muted:
                spans = [self.clean_text(x) for x in re.findall(r'<span[^>]*>(.*?)</span>', muted.group(1), re.S)]
                if spans:
                    year = spans[0]
                if len(spans) > 1:
                    genre = spans[1]
            desc_match = re.search(r'<div[^>]*class="kg-search-hit-description"[^>]*>(.*?)</div>', block, re.S)
            plot = self.clean_text(desc_match.group(1)) if desc_match else ''
            info = {'title': title, 'plot': plot, 'genre': genre}
            if year.isdigit():
                info['year'] = int(year)
            kp_match = re.search(r'kg-search-score-kp[^>]*>\s*<b>.*?</b>\s*([0-9.,]+)', block, re.S)
            if kp_match:
                try:
                    info['rating'] = float(kp_match.group(1).replace(',', '.'))
                except Exception:
                    pass
            item = xbmcgui.ListItem(title)
            item.setArt({'thumb': image, 'icon': image})
            item.setInfo('video', info)
            xbmcplugin.addDirectoryItem(
                self.handle,
                self.make_uri('show', url=self.normalize_url(href)),
                item,
                True
            )

        if not hits:
            self.showErrorMessage(self.text(2001, 'К сожалению, поиск по сайту не дал никаких результатов.'))
        has_next = len(hits) >= 35
        if has_next:
            item = xbmcgui.ListItem('[COLOR=orange]%s[/COLOR]' % self.text(9000, 'Следующая страница ...'))
            item.setArt({'thumb': self.inext, 'icon': self.inext})
            xbmcplugin.addDirectoryItem(
                self.handle,
                self.make_uri('search', keyword=keyword, page=page_number + 1),
                item,
                True
            )

        xbmcplugin.setContent(self.handle, 'movies')
        xbmcplugin.endOfDirectory(self.handle, True)


    # *** Add-on helpers
    def log(self, message):
        if self.debug:
            print("### %s: %s" % (self.id, message))

    def error(self, message):
        print("%s ERROR: %s" % (self.id, message))

    def showErrorMessage(self, msg):
        print(msg)
        try:
            xbmcgui.Dialog().notification('Kinokong', msg, xbmcgui.NOTIFICATION_ERROR, 5000)
        except Exception:
            xbmc.executebuiltin("Notification(%s,%s,%s)" % ("ERROR", msg, str(10 * 1000)))

    def strip(self, string):
        return common.stripTags(string)

    def encode(self, string):
        if isinstance(string, bytes):
            try:
                return string.decode('utf-8')
            except Exception:
                return string.decode('cp1251', 'replace')
        return string

    def decode(self, string):
        if isinstance(string, str):
            return string.encode('cp1251')
        return string

Kinokong = Kinokong()
Kinokong.main()
