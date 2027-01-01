#!/usr/bin/python
# -*- coding: utf-8 -*-
import concurrent.futures
import hashlib
import io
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
import XbmcHelpers
common = XbmcHelpers

import SearchHistory as history
from videohosts import host_manager

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'
)
QUALITY_MAP = {0: None, 1: 1080, 2: 720, 3: 480}


class Yohoho:
    def __init__(self):
        self.id = 'plugin.video.dandy.yohoho'
        self.addon = xbmcaddon.Addon(self.id)
        self.icon = self.addon.getAddonInfo('icon')
        self.fanart = self.addon.getAddonInfo('fanart')
        self.path = self.addon.getAddonInfo('path')
        self.profile = self.addon.getAddonInfo('profile')
        self.icons_dir = os.path.join(self.path, 'resources', 'icons')
        self.handle = int(sys.argv[1])
        self.params = sys.argv[2] if len(sys.argv) > 2 else ''

        domain = (self.addon.getSetting('domain') or 'reyhoho.fun').strip()
        domain = domain.replace('https://', '').replace('http://', '')
        domain = domain.strip('/')
        if domain.startswith('api.'):
            self.api_base = 'https://' + domain
            self.site_base = 'https://' + domain[4:]
        else:
            self.site_base = 'https://' + domain
            self.api_base = 'https://api.' + domain
        self.referer = self.site_base + '/'
        self.details_cache = {}
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': USER_AGENT,
            'Accept': 'application/json',
        })

    def log(self, message):
        xbmc.log('[%s] %s' % (self.id, message), xbmc.LOGDEBUG)

    def icon_path(self, name):
        path = os.path.join(self.icons_dir, name)
        if os.path.exists(path):
            return path
        return self.icon

    def _setting_int(self, key, default=0):
        try:
            value = self.addon.getSetting(key)
            return int(value) if value else default
        except (TypeError, ValueError):
            return default

    def _setting_bool(self, key, default=True):
        value = self.addon.getSetting(key)
        if value == '':
            return default
        return value.lower() == 'true'

    def _subtitles_enabled(self):
        return self._setting_int('subtitles', 0) != 1

    def quality(self):
        return QUALITY_MAP.get(self._setting_int('quality', 0))

    def uri(self, **params):
        return sys.argv[0] + '?' + urllib.parse.urlencode(params)

    def _param(self, params, key, default=''):
        value = params.get(key)
        if value is None:
            return default
        return urllib.parse.unquote_plus(value)

    def add_item(self, label, params, is_folder=True, poster=None, info=None, fanart=None, icon=None):
        item = xbmcgui.ListItem(label=label, offscreen=True)
        art = {}
        if poster:
            art['poster'] = poster
        if icon:
            art['icon'] = icon
            art['thumb'] = icon
        elif poster:
            art['thumb'] = poster
            art['icon'] = poster
        elif self.icon:
            art['icon'] = self.icon
            art['thumb'] = self.icon
        if fanart:
            art['fanart'] = fanart
        elif self.fanart:
            art['fanart'] = self.fanart
        if art:
            item.setArt(art)
        if info:
            item.setInfo('video', info)
        if not is_folder:
            item.setProperty('IsPlayable', 'true')
        xbmcplugin.addDirectoryItem(
            self.handle, self.uri(**params), item, isFolder=is_folder
        )

    def fix_poster(self, url):
        if not url:
            return ''
        if url.startswith('//'):
            return 'https:' + url
        return url

    def title_of(self, title):
        if isinstance(title, dict):
            return title.get('russian') or title.get('original') or 'Без названия'
        return str(title or 'Без названия')

    def rating_of(self, item):
        rating = item.get('rating') or {}
        for key in ('kinopoisk', 'imdb'):
            value = rating.get(key)
            if isinstance(value, dict):
                value = value.get('value')
            if value is not None:
                try:
                    return float(value)
                except (TypeError, ValueError):
                    pass
        return None

    def is_series_type(self, value):
        return str(value or '').lower() in (
            'tvseries', 'tv', 'serial', 'series',
        )

    def _api_get(self, path, params=None):
        last_error = None
        for attempt in range(3):
            try:
                response = self.session.get(
                    self.api_base + path, params=params, timeout=25
                )
                if response.status_code == 404:
                    response.raise_for_status()
                if response.status_code in (429, 500, 502, 503, 504):
                    last_error = Exception('HTTP %s' % response.status_code)
                else:
                    response.raise_for_status()
                    return response.json()
            except requests.exceptions.RequestException as exc:
                last_error = exc
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
        raise last_error or Exception('API error')

    def search_api(self, query):
        payload = self._api_get('/api/movies/search/', {'query': query})
        return (payload.get('data') or {}).get('items') or []

    def top_api(self, kind='movie', page=1, limit=36):
        payload = self._api_get(
            '/api/kinopoisk/top',
            {'type': kind, 'page': page, 'limit': limit},
        )
        data = payload.get('data') or {}
        return (
            data.get('items') or [],
            int(data.get('total') or 0),
            data.get('name') or '',
        )

    def latest_api(self, limit=36):
        payload = self._api_get('/api/kinoapi/latest', {'limit': limit})
        return (payload.get('data') or {}).get('items') or []

    def movie_api(self, kp_id):
        payload = self._api_get('/api/movies/%s' % kp_id)
        return (payload.get('data') or {}).get('movie') or {}

    def players_api(self, kp_id):
        payload = self._api_get('/api/movies/%s/players' % kp_id)
        return payload.get('data') or []

    def _fetch_movie_details(self, kp_id):
        headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
        for attempt in range(2):
            try:
                response = requests.get(
                    self.api_base + '/api/movies/%s' % kp_id,
                    headers=headers,
                    timeout=20,
                )
                if response.status_code == 200:
                    payload = response.json()
                    return (payload.get('data') or {}).get('movie') or {}
            except Exception as exc:
                self.log('details %s error: %s' % (kp_id, exc))
        return {}

    def get_movie_details(self, kp_id):
        key = str(kp_id)
        if key not in self.details_cache:
            self.details_cache[key] = self._fetch_movie_details(key)
        return self.details_cache.get(key) or {}

    def _item_movie(self, item):
        return item.get('movie') if isinstance(item.get('movie'), dict) else item

    def _item_id(self, item):
        movie = self._item_movie(item)
        return (
            movie.get('id')
            or movie.get('kinopoiskId')
            or item.get('id')
            or item.get('kinopoiskId')
        )

    def enrich_items(self, items):
        ids = []
        for item in items or []:
            kp_id = self._item_id(item)
            if not kp_id:
                continue
            key = str(kp_id)
            if key not in self.details_cache and key not in ids:
                ids.append(key)
        if not ids:
            return
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(self._fetch_movie_details, ids))
        for key, details in zip(ids, results):
            self.details_cache[key] = details or {}

    def main(self):
        params = common.getParameters(self.params)
        mode = params.get('mode')
        self.log('mode=%s params=%s' % (mode, self.params))

        if mode == 'search':
            external = 'main' in params
            keyword = self._param(params, 'keyword') if external else None
            self.search(keyword, external)
        elif mode == 'history':
            self.history()
        elif mode == 'clear_history':
            self.clear_history()
        elif mode == 'top':
            self.list_top(params)
        elif mode == 'latest':
            self.list_latest(params)
        elif mode == 'genres':
            self.genres_menu(params)
        elif mode == 'movie':
            self.movie_menu(params)
        elif mode == 'watch':
            self.watch(params)
        elif mode == 'players':
            self.players_menu(params)
        elif mode == 'play_player':
            self.play_player(params)
        elif mode == 'seasons':
            self.seasons_menu(params)
        elif mode == 'episodes':
            self.episodes_menu(params)
        elif mode == 'play_episode':
            self.play_episode(params)
        elif mode == 'plot':
            self.show_plot(params)
        elif mode == 'settings':
            self.addon.openSettings()
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)
        elif mode is None:
            self.menu()

    def menu(self):
        xbmcplugin.setPluginCategory(self.handle, 'Yohoho')
        xbmcplugin.setContent(self.handle, 'files')
        self.add_item(
            '[COLOR=FF00FF00]Поиск[/COLOR]',
            {'mode': 'search'},
            icon=self.icon_path('search.png'),
        )
        self.add_item(
            '[COLOR=FF00FFF0]История поиска[/COLOR]',
            {'mode': 'history'},
            icon=self.icon_path('history.png'),
        )
        self.add_item(
            'Фильмы — Топ-250',
            {'mode': 'top', 'kind': 'movie', 'page': 1},
            icon=self.icon_path('movies.png'),
        )
        self.add_item(
            'Сериалы — Топ-250',
            {'mode': 'top', 'kind': 'series', 'page': 1},
            icon=self.icon_path('series.png'),
        )
        self.add_item(
            'Новинки',
            {'mode': 'latest'},
            icon=self.icon_path('latest.png'),
        )
        self.add_item(
            'Жанры',
            {'mode': 'genres'},
            icon=self.icon_path('genres.png'),
        )
        self.add_item(
            'Настройки',
            {'mode': 'settings'},
            icon=self.icon_path('settings.png'),
        )
        xbmcplugin.endOfDirectory(self.handle)

    def getUserInput(self):
        keyboard = xbmc.Keyboard()
        keyboard.setDefault('')
        keyboard.setHeading('Поиск на Yohoho')
        keyboard.doModal()
        if not keyboard.isConfirmed():
            return None
        keyword = keyboard.getText().strip()
        if keyword:
            history.add_to_history(keyword)
        return keyword or None

    def search(self, keyword, external):
        if not keyword:
            keyword = self.getUserInput()
        if not keyword:
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)
            return
        xbmcplugin.setPluginCategory(self.handle, 'Поиск: %s' % keyword)
        xbmcplugin.setContent(self.handle, 'movies')
        try:
            items = self.search_api(keyword)
        except Exception as exc:
            self.log('search error: %s' % exc)
            items = []
        self.enrich_items(items)
        for item in items:
            self.add_media_item(item)
        xbmcplugin.endOfDirectory(self.handle)

    def history(self):
        xbmcplugin.setPluginCategory(self.handle, 'История поиска')
        xbmcplugin.setContent(self.handle, 'files')
        words = history.get_history()
        for word in reversed(words):
            self.add_item(
                word,
                {'mode': 'search', 'keyword': word, 'main': '1'},
                is_folder=True,
                icon=self.icon_path('history.png'),
            )
        if words:
            self.add_item(
                'Очистить историю',
                {'mode': 'clear_history'},
                is_folder=True,
                icon=self.icon_path('clear.png'),
            )
        xbmcplugin.endOfDirectory(self.handle)

    def clear_history(self):
        history.clean()
        self.history()

    def add_media_item(self, item):
        movie = self._item_movie(item)
        kp_id = self._item_id(item)
        if not kp_id:
            return
        details = self.get_movie_details(kp_id) or {}
        source = details if details else movie
        title = self.title_of(source.get('title')) or self.title_of(
            movie.get('title')
        )
        year = (
            source.get('year')
            or movie.get('year')
            or item.get('year')
            or ''
        )
        gallery = source.get('gallery') or {}
        poster = self.fix_poster(
            gallery.get('posterUrl')
            or movie.get('posterUrl')
            or (movie.get('gallery') or {}).get('posterUrl')
            or ''
        )
        fanart = self.fix_poster(gallery.get('coverUrl') or poster)
        kind = 'series' if self.is_series_type(
            source.get('type') or movie.get('type') or item.get('type')
        ) else 'movie'
        label = title
        if year:
            label = '%s (%s)' % (title, year)
        info = {
            'title': title,
            'mediatype': 'tvshow' if kind == 'series' else 'movie',
        }
        if year:
            try:
                info['year'] = int(year)
            except (TypeError, ValueError):
                pass
        rating = self.rating_of(source)
        if rating is None:
            rating = self.rating_of(movie)
        if rating is not None:
            info['rating'] = rating
        plot = source.get('description') or source.get('synopsis') or ''
        if plot:
            info['plot'] = plot
        if source.get('synopsis'):
            info['tagline'] = source.get('synopsis')
        genres = [
            genre.get('name')
            for genre in (source.get('genres') or [])
            if genre.get('name')
        ]
        if genres:
            info['genre'] = ', '.join(genres)
        countries = [
            country.get('name')
            for country in (source.get('countries') or [])
            if country.get('name')
        ]
        if countries:
            info['country'] = ', '.join(countries)
        duration = source.get('duration')
        if duration:
            try:
                info['duration'] = int(duration) * 60
            except (TypeError, ValueError):
                pass
        self.add_item(
            label,
            {
                'mode': 'movie',
                'id': str(kp_id),
                'title': title,
                'year': str(year),
                'poster': poster,
                'kind': kind,
            },
            is_folder=True,
            poster=poster,
            info=info,
            fanart=fanart,
        )

    def _item_genres(self, item):
        movie = self._item_movie(item)
        genres = movie.get('genres') or []
        result = []
        for genre in genres:
            if isinstance(genre, dict):
                name = genre.get('name') or genre.get('genre')
            else:
                name = str(genre)
            if name:
                result.append(name.strip())
        return result

    def top_all(self, api_kind):
        items = []
        total = 0
        name = ''
        page = 1
        while page <= 5:
            try:
                batch, total, name = self.top_api(api_kind, page, 50)
            except Exception as exc:
                self.log('top_all page %s error: %s' % (page, exc))
                break
            if not batch:
                break
            items.extend(batch)
            if len(items) >= total or len(batch) < 50:
                break
            page += 1
        return items, total, name

    def genres_menu(self, params):
        kind = self._param(params, 'kind')
        if not kind:
            xbmcplugin.setPluginCategory(self.handle, 'Жанры')
            xbmcplugin.setContent(self.handle, 'files')
            self.add_item(
                'Фильмы по жанрам',
                {'mode': 'genres', 'kind': 'movie'},
                icon=self.icon_path('movies.png'),
            )
            self.add_item(
                'Сериалы по жанрам',
                {'mode': 'genres', 'kind': 'series'},
                icon=self.icon_path('series.png'),
            )
            self.add_item(
                'Новинки по жанрам',
                {'mode': 'genres', 'kind': 'latest'},
                icon=self.icon_path('latest.png'),
            )
            xbmcplugin.endOfDirectory(self.handle)
            return
        if kind == 'latest':
            try:
                items = self.latest_api(36)
            except Exception as exc:
                self.log('genres latest error: %s' % exc)
                items = []
            title = 'Новинки'
        else:
            api_kind = 'series' if kind == 'series' else 'movie'
            items, total, name = self.top_all(api_kind)
            title = name or (
                'Топ-250' if kind == 'movie' else 'Топ-250 сериалов'
            )
        counts = {}
        for item in items:
            for genre in self._item_genres(item):
                counts[genre] = counts.get(genre, 0) + 1
        xbmcplugin.setPluginCategory(self.handle, 'Жанры: %s' % title)
        xbmcplugin.setContent(
            self.handle, 'tvshows' if kind == 'series' else 'movies'
        )
        target_mode = 'latest' if kind == 'latest' else 'top'
        all_params = {'mode': target_mode}
        if target_mode == 'top':
            all_params['kind'] = kind
            all_params['page'] = 1
        self.add_item(
            'Все жанры',
            all_params,
            icon=self.icon_path('clear.png'),
        )
        for genre in sorted(counts.keys(), key=lambda value: value.lower()):
            params_out = {
                'mode': target_mode,
                'genre': genre,
                'page': 1,
            }
            if target_mode == 'top':
                params_out['kind'] = kind
            self.add_item(
                '%s (%d)' % (genre, counts[genre]),
                params_out,
                icon=self.icon_path('genres.png'),
            )
        xbmcplugin.endOfDirectory(self.handle)

    def list_top(self, params):
        kind = self._param(params, 'kind', 'movie')
        genre = self._param(params, 'genre')
        try:
            page = max(1, int(self._param(params, 'page', '1')))
        except (TypeError, ValueError):
            page = 1
        limit = 36
        api_kind = 'series' if kind == 'series' else 'movie'
        name = ''
        total = 0
        if genre:
            all_items, total_all, name = self.top_all(api_kind)
            genre_lower = genre.lower()
            filtered = [
                item for item in all_items
                if genre_lower in [
                    value.lower() for value in self._item_genres(item)
                ]
            ]
            total = len(filtered)
            start = (page - 1) * limit
            items = filtered[start:start + limit]
        else:
            try:
                items, total, name = self.top_api(api_kind, page, limit)
            except Exception as exc:
                self.log('top error: %s' % exc)
                items, total, name = [], 0, ''
        base_name = name or (
            'Топ-250' if kind == 'movie' else 'Топ-250 сериалов'
        )
        category = '%s — %s' % (base_name, genre) if genre else base_name
        xbmcplugin.setPluginCategory(self.handle, category)
        xbmcplugin.setContent(
            self.handle, 'tvshows' if kind == 'series' else 'movies'
        )
        self.add_item(
            'Фильтр по жанру',
            {'mode': 'genres', 'kind': kind},
            icon=self.icon_path('genres.png'),
        )
        if genre:
            self.add_item(
                'Сбросить фильтр',
                {'mode': 'top', 'kind': kind, 'page': 1},
                icon=self.icon_path('clear.png'),
            )
        self.enrich_items(items)
        for item in items:
            self.add_media_item(item)
        if page * limit < total:
            next_params = {
                'mode': 'top',
                'kind': kind,
                'page': page + 1,
            }
            if genre:
                next_params['genre'] = genre
            self.add_item(
                'Следующая страница',
                next_params,
                icon=self.icon_path('next.png'),
            )
        xbmcplugin.endOfDirectory(self.handle)

    def list_latest(self, params):
        genre = self._param(params, 'genre')
        try:
            items = self.latest_api(36)
        except Exception as exc:
            self.log('latest error: %s' % exc)
            items = []
        if genre:
            genre_lower = genre.lower()
            items = [
                item for item in items
                if genre_lower in [
                    value.lower() for value in self._item_genres(item)
                ]
            ]
        category = 'Новинки'
        if genre:
            category = 'Новинки — %s' % genre
        xbmcplugin.setPluginCategory(self.handle, category)
        xbmcplugin.setContent(self.handle, 'movies')
        self.add_item(
            'Фильтр по жанру',
            {'mode': 'genres', 'kind': 'latest'},
            icon=self.icon_path('genres.png'),
        )
        if genre:
            self.add_item(
                'Сбросить фильтр',
                {'mode': 'latest'},
                icon=self.icon_path('clear.png'),
            )
        self.enrich_items(items)
        for item in items:
            self.add_media_item(item)
        xbmcplugin.endOfDirectory(self.handle)

    def movie_menu(self, params):
        kp_id = self._param(params, 'id')
        if not kp_id:
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)
            return
        title = self._param(params, 'title') or 'Фильм'
        kind = self._param(params, 'kind')
        details = self.get_movie_details(kp_id)
        if details:
            title = self.title_of(details.get('title')) or title
        if not kind:
            kind = 'series' if self.is_series_type(
                (details or {}).get('type')
            ) else 'movie'
        gallery = (details or {}).get('gallery') or {}
        poster = self.fix_poster(gallery.get('posterUrl') or '')
        fanart = self.fix_poster(gallery.get('coverUrl') or poster)
        info = {
            'title': title,
            'mediatype': 'tvshow' if kind == 'series' else 'movie',
        }
        if details:
            year = details.get('year')
            if year:
                try:
                    info['year'] = int(year)
                except (TypeError, ValueError):
                    pass
            rating = self.rating_of(details)
            if rating is not None:
                info['rating'] = rating
            plot = details.get('description') or details.get('synopsis') or ''
            if plot:
                info['plot'] = plot
            if details.get('synopsis'):
                info['tagline'] = details.get('synopsis')
            genres = [
                genre.get('name')
                for genre in (details.get('genres') or [])
                if genre.get('name')
            ]
            if genres:
                info['genre'] = ', '.join(genres)
            countries = [
                country.get('name')
                for country in (details.get('countries') or [])
                if country.get('name')
            ]
            if countries:
                info['country'] = ', '.join(countries)
            duration = details.get('duration')
            if duration:
                try:
                    info['duration'] = int(duration) * 60
                except (TypeError, ValueError):
                    pass
        xbmcplugin.setPluginCategory(self.handle, title)
        xbmcplugin.setContent(
            self.handle, 'tvshows' if kind == 'series' else 'movies'
        )
        base_params = {'id': kp_id, 'title': title, 'kind': kind}
        self.add_item(
            'Смотреть',
            dict(base_params, mode='watch'),
            is_folder=(kind == 'series'),
            poster=poster or None,
            fanart=fanart or None,
            icon=self.icon_path('play.png'),
            info=info,
        )
        self.add_item(
            'Выбрать плеер',
            dict(base_params, mode='players'),
            is_folder=True,
            poster=poster or None,
            fanart=fanart or None,
            icon=self.icon_path('players.png'),
            info=info,
        )
        xbmcplugin.endOfDirectory(self.handle)

    def watch(self, params):
        kp_id = self._param(params, 'id')
        kind = self._param(params, 'kind', 'movie')
        title = self._param(params, 'title')
        try:
            players = self.players_api(kp_id)
        except Exception as exc:
            self.log('players error: %s' % exc)
            players = []
        if not players:
            self._play_error('Не удалось получить список плееров')
            return
        if kind == 'series':
            seasons, player, errors = host_manager.get_reyhoho_seasons_with_fallback(
                players, referer=self.referer, log=self.log
            )
            if not seasons:
                self._play_error('Не удалось найти серии')
                return
            self.render_seasons(
                kp_id, title, (player or {}).get('type', ''), seasons
            )
        else:
            streams, player, errors = host_manager.resolve_reyhoho_players(
                players,
                quality=None,
                referer=self.referer,
                log=self.log,
                with_subtitles=self._subtitles_enabled(),
            )
            if not streams:
                self._play_error('Не удалось найти видеопоток')
                return
            self.play_streams(streams, title)

    def players_menu(self, params):
        kp_id = self._param(params, 'id')
        kind = self._param(params, 'kind', 'movie')
        title = self._param(params, 'title')
        try:
            players = self.players_api(kp_id)
        except Exception as exc:
            self.log('players error: %s' % exc)
            players = []
        ordered = host_manager.order_reyhoho_players(players)
        xbmcplugin.setPluginCategory(self.handle, 'Плееры: %s' % title)
        xbmcplugin.setContent(self.handle, 'files')
        for player in ordered:
            ptype = player.get('type') or ''
            self.add_item(
                ptype,
                {
                    'mode': 'play_player' if kind != 'series' else 'seasons',
                    'id': kp_id,
                    'title': title,
                    'kind': kind,
                    'ptype': ptype,
                },
                is_folder=(kind == 'series'),
            )
        xbmcplugin.endOfDirectory(self.handle)

    def _find_player(self, players, ptype):
        key = (ptype or '').lower()
        for player in players or []:
            if (player.get('type') or '').lower() == key:
                return player
        return None

    def render_seasons(self, kp_id, title, ptype, seasons):
        details = self.get_movie_details(kp_id) or {}
        gallery = details.get('gallery') or {}
        poster = self.fix_poster(gallery.get('posterUrl') or '')
        fanart = self.fix_poster(gallery.get('coverUrl') or poster)
        xbmcplugin.setPluginCategory(self.handle, title)
        xbmcplugin.setContent(self.handle, 'seasons')
        for season in seasons:
            self.add_item(
                season.get('title') or ('Сезон %s' % season.get('number')),
                {
                    'mode': 'episodes',
                    'id': kp_id,
                    'title': title,
                    'kind': 'series',
                    'ptype': ptype,
                    'season': season.get('number'),
                },
                is_folder=True,
                poster=poster or None,
                fanart=fanart or None,
            )
        xbmcplugin.endOfDirectory(self.handle)

    def seasons_menu(self, params):
        kp_id = self._param(params, 'id')
        ptype = self._param(params, 'ptype')
        title = self._param(params, 'title')
        try:
            players = self.players_api(kp_id)
        except Exception as exc:
            self.log('players error: %s' % exc)
            players = []
        player = self._find_player(players, ptype)
        seasons = []
        if player:
            seasons = host_manager.get_reyhoho_seasons(
                player, referer=self.referer
            )
        if not seasons:
            seasons, player, errors = host_manager.get_reyhoho_seasons_with_fallback(
                players, referer=self.referer, log=self.log
            )
        if not seasons or not player:
            xbmcgui.Dialog().notification(
                'Yohoho', 'Серии не найдены',
                xbmcgui.NOTIFICATION_ERROR, 4000,
            )
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)
            return
        self.render_seasons(kp_id, title, player.get('type'), seasons)

    def episodes_menu(self, params):
        kp_id = self._param(params, 'id')
        ptype = self._param(params, 'ptype')
        title = self._param(params, 'title')
        try:
            season_number = int(self._param(params, 'season', '1'))
        except (TypeError, ValueError):
            season_number = 1
        try:
            players = self.players_api(kp_id)
        except Exception as exc:
            self.log('players error: %s' % exc)
            players = []
        player = self._find_player(players, ptype)
        seasons = []
        if player:
            seasons = host_manager.get_reyhoho_seasons(
                player, referer=self.referer
            )
        season = next(
            (item for item in seasons if item.get('number') == season_number),
            None,
        )
        if not season:
            seasons, player, errors = host_manager.get_reyhoho_seasons_with_fallback(
                players, referer=self.referer, log=self.log
            )
            season = next(
                (item for item in (seasons or [])
                 if item.get('number') == season_number),
                None,
            )
        if not season or not player:
            xbmcgui.Dialog().notification(
                'Yohoho', 'Серия не найдена',
                xbmcgui.NOTIFICATION_ERROR, 4000,
            )
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)
            return
        xbmcplugin.setPluginCategory(
            self.handle,
            '%s — %s' % (title, season.get('title') or ''),
        )
        xbmcplugin.setContent(self.handle, 'episodes')
        details = self.get_movie_details(kp_id) or {}
        if details:
            title = self.title_of(details.get('title')) or title
        gallery = details.get('gallery') or {}
        poster = self.fix_poster(gallery.get('posterUrl') or '')
        fanart = self.fix_poster(gallery.get('coverUrl') or poster)
        plot = details.get('description') or details.get('synopsis') or ''
        genres = [
            genre.get('name')
            for genre in (details.get('genres') or [])
            if genre.get('name')
        ]
        for episode in season.get('episodes') or []:
            number = episode.get('number')
            info = {
                'title': episode.get('title') or ('Серия %s' % number),
                'season': season_number,
                'episode': number,
                'mediatype': 'episode',
                'plot': plot,
                'tvshowtitle': title,
            }
            if genres:
                info['genre'] = ', '.join(genres)
            self.add_item(
                episode.get('title') or ('Серия %s' % number),
                {
                    'mode': 'play_episode',
                    'id': kp_id,
                    'title': title,
                    'kind': 'series',
                    'ptype': player.get('type'),
                    'season': season_number,
                    'episode': number,
                },
                is_folder=False,
                poster=poster or None,
                info=info,
                fanart=fanart or None,
            )
        xbmcplugin.endOfDirectory(self.handle)

    def play_player(self, params):
        kp_id = self._param(params, 'id')
        ptype = self._param(params, 'ptype')
        title = self._param(params, 'title')
        try:
            players = self.players_api(kp_id)
        except Exception as exc:
            self.log('players error: %s' % exc)
            players = []
        player = self._find_player(players, ptype)
        if not player:
            self._play_error('Плеер не найден')
            return
        streams = host_manager.get_reyhoho_streams(
            player,
            quality=None,
            referer=self.referer,
            with_subtitles=self._subtitles_enabled(),
        )
        if not streams:
            other_players = [
                item for item in players
                if (item.get('type') or '').lower()
                != (player.get('type') or '').lower()
            ]
            streams, fallback_player, errors = host_manager.resolve_reyhoho_players(
                other_players,
                quality=None,
                referer=self.referer,
                log=self.log,
                with_subtitles=self._subtitles_enabled(),
            )
        if not streams:
            self._play_error('Не удалось найти видеопоток')
            return
        self.play_streams(streams, title)

    def play_episode(self, params):
        kp_id = self._param(params, 'id')
        ptype = self._param(params, 'ptype')
        title = self._param(params, 'title')
        try:
            season = int(self._param(params, 'season', '1'))
            episode = int(self._param(params, 'episode', '1'))
        except (TypeError, ValueError):
            season, episode = 1, 1
        try:
            players = self.players_api(kp_id)
        except Exception as exc:
            self.log('players error: %s' % exc)
            players = []
        streams, player, errors = host_manager.resolve_reyhoho_players(
            players,
            preferred=ptype or None,
            season=season,
            episode=episode,
            quality=None,
            referer=self.referer,
            log=self.log,
            with_subtitles=self._subtitles_enabled(),
        )
        if not streams:
            self._play_error('Не удалось найти серию')
            return
        label = '%s — S%02dE%02d' % (title, season, episode)
        self.play_streams(streams, label)

    def show_plot(self, params):
        kp_id = self._param(params, 'id')
        title = self._param(params, 'title', 'Описание')
        try:
            movie = self.get_movie_details(kp_id)
        except Exception as exc:
            self.log('movie details error: %s' % exc)
            movie = {}
        plot = (
            movie.get('description')
            or movie.get('synopsis')
            or 'Описание отсутствует.'
        )
        extra = []
        if movie.get('year'):
            extra.append(str(movie.get('year')))
        genres = [
            genre.get('name')
            for genre in (movie.get('genres') or [])
            if genre.get('name')
        ]
        if genres:
            extra.append(', '.join(genres))
        countries = [
            country.get('name')
            for country in (movie.get('countries') or [])
            if country.get('name')
        ]
        if countries:
            extra.append(', '.join(countries))
        header = title
        if extra:
            header = '%s — %s' % (title, ' · '.join(extra))
        xbmcgui.Dialog().textviewer(header, plot)
        xbmcplugin.endOfDirectory(self.handle, succeeded=False)

    def _play_error(self, message):
        self.log('play error: %s' % message)
        xbmcgui.Dialog().notification(
            'Yohoho', message, xbmcgui.NOTIFICATION_ERROR, 5000
        )
        xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())

    def _kodi_major(self):
        try:
            version = xbmc.getInfoLabel('System.BuildVersion') or ''
            return int(version.split('.')[0])
        except (TypeError, ValueError):
            return 19

    def _preselect_quality(self, streams):
        preferred = self.quality()
        if preferred is None:
            return 0
        for index, stream in enumerate(streams):
            height = stream.get('quality')
            if height and height <= preferred:
                return index
        return 0

    def _subtitle_dir(self):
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
        if not base:
            return ''
        return os.path.join(base, 'subtitles')

    def _decode_text(self, response):
        content = response.content or b''
        if content.startswith(b'\xff\xfe') or content.startswith(b'\xfe\xff'):
            try:
                return content.decode('utf-16')
            except UnicodeDecodeError:
                pass
        encodings = []
        try:
            charset = response.headers.get_content_charset()
        except Exception:
            charset = None
        if charset:
            encodings.append(charset)
        encodings.extend(['utf-8-sig', 'utf-8', 'cp1251'])
        seen = set()
        for encoding in encodings:
            key = (encoding or '').lower()
            if not key or key in seen:
                continue
            seen.add(key)
            try:
                return content.decode(encoding)
            except (UnicodeDecodeError, LookupError):
                continue
        return content.decode('utf-8', errors='replace')

    def _normalize_subtitle_ts(self, value):
        value = (value or '').strip().replace(',', '.')
        parts = value.split(':')
        if len(parts) == 3:
            hours, minutes, seconds = parts
        elif len(parts) == 2:
            hours, minutes, seconds = '0', parts[0], parts[1]
        else:
            hours, minutes, seconds = '0', '0', parts[0]
        try:
            hours = int(hours)
            minutes = int(minutes)
        except ValueError:
            return value.replace('.', ',')
        if ',' in seconds:
            whole, millis = seconds.split(',', 1)
            millis = (millis + '000')[:3]
        else:
            whole, millis = seconds, '000'
        try:
            sec = int(whole)
        except ValueError:
            return value.replace('.', ',')
        return '%02d:%02d:%02d,%s' % (hours, minutes, sec, millis)

    def _clean_subtitle_line(self, line):
        line = re.sub(r'<[0-9:.,]+>', '', line or '')
        line = re.sub(
            r'</?(?:v|c|lang|ruby|rt)(?:\.[^ >]*)?(?:\s[^>]*)?>',
            '',
            line,
        )
        return line.strip()

    def _vtt_to_srt(self, text):
        text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
        blocks = []
        current = []
        for line in text.split('\n'):
            if line.strip() == '':
                if current:
                    blocks.append(current)
                    current = []
                continue
            current.append(line)
        if current:
            blocks.append(current)
        cues = []
        seen = set()
        number = 1
        for block in blocks:
            timing_index = None
            for index, line in enumerate(block):
                if '-->' in line:
                    timing_index = index
                    break
            if timing_index is None:
                continue
            match = re.search(
                r'([0-9:.,]+)\s*-->\s*([0-9:.,]+)', block[timing_index]
            )
            if not match:
                continue
            start = self._normalize_subtitle_ts(match.group(1))
            end = self._normalize_subtitle_ts(match.group(2))
            lines = []
            for line in block[timing_index + 1:]:
                cleaned = self._clean_subtitle_line(line)
                if cleaned:
                    lines.append(cleaned)
            if not lines:
                continue
            text = '\n'.join(lines)
            key = (start, end, text)
            if key in seen:
                continue
            seen.add(key)
            cues.append(
                '%d\n%s --> %s\n%s\n'
                % (number, start, end, text)
            )
            number += 1
        return '\n'.join(cues)

    def _fetch_subtitle(self, url, headers_list, timeout=6):
        for headers in headers_list or [{}]:
            request_headers = {
                'Accept': 'text/vtt, text/plain, */*',
                'User-Agent': USER_AGENT,
            }
            request_headers.update(headers or {})
            try:
                response = requests.get(
                    url, headers=request_headers, timeout=timeout
                )
                if response.status_code == 200 and response.content:
                    return response
            except Exception as exc:
                self.log(
                    'subtitle fetch error (%s): %s'
                    % (sorted(request_headers.keys()), exc)
                )
        return None

    def _playlist_segments(self, text, base_url):
        segments = []
        has_map = False
        for line in (text or '').splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith('#EXT-X-MAP'):
                has_map = True
                continue
            if line.startswith('#'):
                continue
            segments.append(urllib.parse.urljoin(base_url, line))
        return segments, has_map

    def _fetch_subtitle_playlist(
        self, text, base_url, headers_list, depth=0
    ):
        segments, has_map = self._playlist_segments(text, base_url)
        if not segments:
            return ''
        if has_map or all(
            segment.split('?')[0].lower().endswith('.m4s')
            for segment in segments
        ):
            self.log(
                'subtitle playlist uses fMP4, skipping: %s' % base_url[:120]
            )
            return ''
        segments = segments[:200]
        deadline = time.monotonic() + 20.0
        results = [None] * len(segments)

        def fetch(index):
            if time.monotonic() >= deadline:
                return index, ''
            response = self._fetch_subtitle(
                segments[index], headers_list, timeout=6
            )
            if response is None:
                return index, ''
            try:
                part = self._decode_text(response)
            except Exception:
                return index, ''
            if depth < 1 and part.lstrip().startswith('#EXTM3U'):
                part = self._fetch_subtitle_playlist(
                    part,
                    response.url or segments[index],
                    headers_list,
                    depth=depth + 1,
                )
            return index, part

        workers = min(6, len(segments))
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
        try:
            futures = [
                pool.submit(fetch, index)
                for index in range(len(segments))
            ]
            done, pending = concurrent.futures.wait(
                futures, timeout=max(0.0, deadline - time.monotonic())
            )
            for future in done:
                try:
                    index, part = future.result()
                except Exception:
                    continue
                if part:
                    results[index] = part
            for future in pending:
                future.cancel()
        finally:
            pool.shutdown(wait=False)
        return '\n\n'.join(part for part in results if part)

    def _cleanup_subtitles(self, directory):
        try:
            entries = []
            now = time.time()
            for name in os.listdir(directory):
                if not name.endswith('.srt'):
                    continue
                full = os.path.join(directory, name)
                try:
                    mtime = os.path.getmtime(full)
                except OSError:
                    continue
                if now - mtime > 14 * 24 * 3600:
                    try:
                        os.remove(full)
                    except OSError:
                        pass
                else:
                    entries.append((mtime, full))
            if len(entries) > 100:
                entries.sort()
                for _mtime, full in entries[:-100]:
                    try:
                        os.remove(full)
                    except OSError:
                        pass
        except Exception:
            pass

    def _download_subtitle(self, subtitle, stream):
        url = subtitle.get('url')
        if not url:
            return None
        directory = self._subtitle_dir()
        if not directory:
            return None
        try:
            os.makedirs(directory, exist_ok=True)
        except Exception as exc:
            self.log('subtitle dir error: %s' % exc)
            return None
        path_part = urllib.parse.urlsplit(url).path.strip('/')
        parts = path_part.split('/')
        key_tail = '/'.join(parts[-3:]) if len(parts) >= 3 else path_part
        key_source = '%s|%s' % (
            key_tail,
            subtitle.get('label') or '',
        )
        key = hashlib.md5(key_source.encode('utf-8')).hexdigest()
        path = os.path.join(directory, key + '.srt')
        try:
            if os.path.getsize(path) > 0:
                return path
        except OSError:
            pass
        headers_list = []
        for headers in (
            subtitle.get('headers'),
            stream.get('headers'),
            stream.get('manifest_headers'),
        ):
            if headers and headers not in headers_list:
                headers_list.append(headers)
        try:
            response = self._fetch_subtitle(url, headers_list)
            if response is None:
                self.log('subtitle download failed: %s' % url[:120])
                return None
            text = self._decode_text(response)
            is_playlist = (
                subtitle.get('format') == 'hls'
                or url.split('?')[0].lower().endswith('.m3u8')
                or text.lstrip().startswith('#EXTM3U')
            )
            if is_playlist:
                text = self._fetch_subtitle_playlist(
                    text, response.url or url, headers_list
                )
            srt = self._vtt_to_srt(text)
            if not srt.strip():
                return None
            tmp_path = path + '.tmp'
            with io.open(tmp_path, 'w', encoding='utf-8-sig') as handle:
                handle.write(srt)
            os.replace(tmp_path, path)
            self._cleanup_subtitles(directory)
            return path
        except Exception as exc:
            self.log('subtitle download error: %s' % exc)
            return None

    def _choose_subtitle(self, subtitles, stream):
        if not subtitles:
            return None
        mode = self._setting_int('subtitles', 0)
        if mode == 1:
            return None
        if mode == 2:
            for item in subtitles:
                language = (item.get('language') or '').lower()
                label = (item.get('label') or '').lower()
                if language in ('rus', 'ru', 'russian') or 'рус' in label:
                    return item
            for item in subtitles:
                if item.get('default'):
                    return item
            return None
        labels = ['Без субтитров']
        preselect = 0
        for item_index, item in enumerate(subtitles):
            label = item.get('label') or 'Субтитры'
            language = item.get('language') or ''
            if language and language.lower() not in label.lower():
                label = '%s (%s)' % (label, language)
            labels.append(label)
            if item.get('default') and preselect == 0:
                preselect = item_index + 1
        dialog = xbmcgui.Dialog()
        try:
            index = dialog.select(
                'Выбор субтитров', labels, preselect=preselect
            )
        except TypeError:
            index = dialog.select('Выбор субтитров', labels)
        if index <= 0 or index - 1 >= len(subtitles):
            return None
        return subtitles[index - 1]

    def _notify_subtitle_error(self):
        try:
            icon = getattr(
                xbmcgui, 'NOTIFICATION_WARNING', xbmcgui.NOTIFICATION_ERROR
            )
            xbmcgui.Dialog().notification(
                'Yohoho', 'Не удалось загрузить субтитры', icon, 4000
            )
        except Exception:
            pass

    def play_streams(self, streams, title):
        if not streams:
            self._play_error('Нет потоков')
            return
        dialog = xbmcgui.Dialog()
        audio_order = []
        audio_groups = {}
        for item in streams:
            audio = item.get('audio') or ''
            if audio not in audio_groups:
                audio_groups[audio] = []
                audio_order.append(audio)
            audio_groups[audio].append(item)
        if len(audio_order) > 1:
            labels = []
            default_index = 0
            for index, audio in enumerate(audio_order):
                group = audio_groups[audio]
                label = audio or 'Без озвучки'
                source_quality = group[0].get('source_quality')
                if source_quality:
                    label = '%s (%s)' % (label, source_quality)
                labels.append(label)
                if any(item.get('audio_default') for item in group):
                    default_index = index
            try:
                audio_index = dialog.select(
                    'Выбор звуковой дорожки',
                    labels,
                    preselect=default_index,
                )
            except TypeError:
                audio_index = dialog.select(
                    'Выбор звуковой дорожки', labels
                )
            if audio_index < 0:
                xbmcplugin.setResolvedUrl(
                    self.handle, False, xbmcgui.ListItem()
                )
                return
            streams = audio_groups[audio_order[audio_index]]
        else:
            streams = audio_groups[audio_order[0]] if audio_order else streams

        stream = streams[0]
        if len(streams) > 1:
            labels = [
                item.get('label') or ('Поток %d' % (index + 1))
                for index, item in enumerate(streams)
            ]
            preselect = self._preselect_quality(streams)
            try:
                index = dialog.select(
                    'Выбор качества', labels, preselect=preselect
                )
            except TypeError:
                index = dialog.select('Выбор качества', labels)
            if index < 0:
                xbmcplugin.setResolvedUrl(
                    self.handle, False, xbmcgui.ListItem()
                )
                return
            stream = streams[index]
        url = stream.get('url')
        manifest_type = stream.get('manifest_type') or 'hls'
        headers = stream.get('headers') or {}
        manifest_headers = stream.get('manifest_headers') or headers
        item = xbmcgui.ListItem(path=url)
        item.setContentLookup(False)
        if manifest_type == 'hls':
            item.setMimeType('application/vnd.apple.mpegurl')
        elif manifest_type == 'mpd':
            item.setMimeType('application/dash+xml')
        else:
            item.setMimeType('video/mp4')
        if title:
            item.setLabel(title)
            item.setInfo('video', {'title': title})
        kodi_version = self._kodi_major()
        use_isa = (
            self._setting_bool('use_isa', True)
            and manifest_type in ('hls', 'mpd')
            and xbmc.getCondVisibility('System.HasAddon(inputstream.adaptive)')
        )
        if use_isa:
            item.setProperty('inputstream', 'inputstream.adaptive')
            if kodi_version < 21:
                item.setProperty(
                    'inputstream.adaptive.manifest_type', manifest_type
                )
                item.setProperty(
                    'inputstream.adaptive.manifest_update_parameter', 'full'
                )
            if headers:
                item.setProperty(
                    'inputstream.adaptive.stream_headers',
                    urllib.parse.urlencode(headers),
                )
            if manifest_headers and kodi_version >= 20:
                item.setProperty(
                    'inputstream.adaptive.manifest_headers',
                    urllib.parse.urlencode(manifest_headers),
                )
            isa_resolution = stream.get('isa_resolution')
            if isa_resolution:
                item.setProperty(
                    'inputstream.adaptive.stream_selection_type',
                    'fixed-res',
                )
                item.setProperty(
                    'inputstream.adaptive.chooser_resolution_max',
                    isa_resolution,
                )
                item.setProperty(
                    'inputstream.adaptive.chooser_resolution_secure_max',
                    isa_resolution,
                )
        try:
            subtitle = self._choose_subtitle(
                stream.get('subtitles') or [], stream
            )
            if subtitle:
                path = self._download_subtitle(subtitle, stream)
                if path:
                    item.setSubtitles([path])
                else:
                    self._notify_subtitle_error()
        except Exception as exc:
            self.log('subtitle error: %s' % exc)
        self.log(
            'play_streams handle=%s type=%s url=%s headers=%s'
            % (self.handle, manifest_type, url[:160], sorted(headers.keys()))
        )
        xbmcplugin.setResolvedUrl(self.handle, True, item)


Yohoho = Yohoho()
Yohoho.main()
