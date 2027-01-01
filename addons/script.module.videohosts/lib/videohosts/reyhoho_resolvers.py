# -*- coding: utf-8 -*-
import base64
import hashlib
import json
import random
import re
import string
import time
from urllib.parse import urljoin

from .reyhoho_borth import compute_borth
from .reyhoho_http import (
    DEFAULT_TIMEOUT,
    USER_AGENT_CHROME,
    USER_AGENT_FIREFOX,
    make_session,
)
from .reyhoho_ws import get_alloha_configs, get_alloha_hashes

SITE_REFERER = 'https://reyhoho.fun/'
ALLOHA_GUARD = (
    'pXzvbyDGLYyB6VkwsWZDv3iMKZtsXNzpzRyxZUcsKHXxsSeaYakbo3hw9mBFRc5VQTpq'
    'AX6BW8aDEqyLaHYcXSQiV6KHYTVTK6MYRphNAy5sBjtrevqkDzKmLqNdfMZGEU9NELjmt'
    'KfZy3RNGzCd767sNh1mXEj4tCcvqndHtzmwAbZNkhm4ghDEasodotMBewypNQ56uotJAQGX'
    '11csfeRfBAPk8DcUWWkkqzxca8vbnEw12vUFbBzT6hz8ZB3F3dzUhUXoL2cr1WM1bXQAr'
    'RCS1MUNMz3X5WDMMQoZKxj2AMTRqp7QQX4dDB9B7VzEZTmyFULhm1AcHHMkoMvSVvKYoB'
    'oAKLycYAgMHeD4ECJcGEAGpnkJhrV57zQ7'
)


class ResolveError(Exception):
    pass


class Player(object):
    def __init__(self, ptype, url, raw=None):
        self.type = ptype
        self.url = url or ''
        self.raw = raw or {}

    @property
    def key(self):
        return (self.type or '').lower()


def parse_players(raw_players):
    players = []
    for item in raw_players or []:
        if not isinstance(item, dict):
            continue
        ptype = (item.get('type') or '').strip()
        if not ptype:
            continue
        players.append(Player(ptype, item.get('iframeUrl') or '', item))
    return players


SUPPORTED_PLAYERS = ('alloha', 'veoveo', 'collaps')


def order_players(players, preferred=None):
    by_type = {}
    for player in players:
        by_type.setdefault(player.key, []).append(player)
    ordered = []
    if preferred and preferred.lower() in SUPPORTED_PLAYERS:
        ordered.extend(by_type.pop(preferred.lower(), []))
    for key in SUPPORTED_PLAYERS:
        ordered.extend(by_type.pop(key, []))
    return ordered


def pick_quality(qualities, preferred_height=None):
    items = []
    for key, url in (qualities or {}).items():
        if not url:
            continue
        try:
            height = int(re.sub(r'[^0-9]', '', str(key)) or 0)
        except ValueError:
            height = 0
        items.append((height, url))
    if not items:
        return None
    items.sort(key=lambda item: item[0])
    if preferred_height:
        lower = [item for item in items if item[0] <= preferred_height]
        if lower:
            return lower[-1][1]
        return items[0][1]
    return items[-1][1]


def _first_int(text):
    match = re.search(r'(\d+)', str(text or ''))
    return int(match.group(1)) if match else None


def _to_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _resolution_label(height):
    if height >= 2000:
        return '4K'
    if height >= 1400:
        return '1440p'
    if height >= 1000:
        return '1080p'
    if height >= 650:
        return '720p'
    if height >= 580:
        return '640p'
    return '480p'


def _as_text(value):
    if value is None:
        return ''
    if isinstance(value, str):
        return value
    return str(value)


def _fetch_master(url, headers):
    session = make_session(USER_AGENT_CHROME)
    try:
        response = session.get(url, headers=headers, timeout=DEFAULT_TIMEOUT)
        if response.status_code != 200:
            return None, url
        return response.text, response.url or url
    except Exception:
        return None, url


def _parse_master_heights(text):
    heights = {}
    for line in (text or '').splitlines():
        if '#EXT-X-STREAM-INF' not in line:
            continue
        match = re.search(r'RESOLUTION=(\d+)x(\d+)', line)
        if match:
            width = int(match.group(1))
            height = int(match.group(2))
            if height not in heights:
                heights[height] = width
    return sorted(heights.items(), key=lambda item: item[0], reverse=True)


def _master_heights(url, headers):
    text, _final_url = _fetch_master(url, headers)
    return _parse_master_heights(text)


def _parse_master_subtitles(text, base_url, headers):
    items = []
    for line in (text or '').splitlines():
        if 'TYPE=SUBTITLES' not in line:
            continue
        attrs = dict(re.findall(r'([A-Z0-9-]+)="([^"]*)"', line))
        uri = attrs.get('URI')
        if not uri:
            continue
        name = attrs.get('NAME') or 'Субтитры'
        language = attrs.get('LANGUAGE') or ''
        if not language:
            language = _guess_language(name)
        items.append({
            'url': urljoin(base_url, uri),
            'label': name,
            'language': language,
            'default': attrs.get('DEFAULT') == 'YES',
            'headers': dict(headers),
            'format': 'hls',
        })
    return _clean_subtitles(items)


def _guess_language(label):
    text = _as_text(label).lower()
    patterns = (
        ('rus', r'рус|russian|rus'),
        ('ukr', r'укр|ukrainian|ukr'),
        ('eng', r'анг|english|eng'),
    )
    for code, pattern in patterns:
        if re.search(
            r'(?:^|[^a-zа-яё])(?:%s)(?=$|[^a-zа-яё])' % pattern,
            text,
        ):
            return code
    return ''


def _clean_subtitles(items):
    result = []
    seen = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        url = _as_text(item.get('url')).strip()
        if not url or url in seen:
            continue
        seen.add(url)
        label = _as_text(item.get('label')).strip() or 'Субтитры'
        language = _as_text(item.get('language')).strip().lower()
        if not language:
            language = _guess_language(label)
        result.append({
            'url': url,
            'label': label,
            'language': language,
            'default': bool(item.get('default')),
            'headers': dict(item.get('headers') or {}),
            'format': _as_text(item.get('format')).strip().lower(),
        })
    return result


def _quality_streams(
    url, label, headers, manifest_type, quality=None, audio=None,
    subtitles=None, heights=None
):
    subtitles = list(subtitles or [])
    if manifest_type == 'hls' and quality is None:
        if heights is None:
            heights = _master_heights(url, headers)
        if len(heights) > 1:
            by_resolution = {}
            for height, width in heights:
                resolution = _resolution_label(height)
                if resolution not in by_resolution:
                    by_resolution[resolution] = (height, width)
            streams = []
            for resolution, (height, width) in by_resolution.items():
                isa_resolution = (
                    '%dx%d' % (width, height) if width else str(height)
                )
                streams.append({
                    'url': url,
                    'manifest_type': 'hls',
                    'headers': dict(headers),
                    'label': '%s [%s]' % (label, resolution),
                    'quality': height,
                    'isa_resolution': isa_resolution,
                    'audio': audio,
                    'subtitles': list(subtitles),
                })
            return streams
    return [{
        'url': url,
        'manifest_type': manifest_type,
        'headers': dict(headers),
        'label': label,
        'quality': None,
        'audio': audio,
        'subtitles': list(subtitles),
    }]


class AllohaResolver(object):
    name = 'Alloha'
    site = 'https://theatre.standoffyc.com'

    def _load(self, url):
        session = make_session(USER_AGENT_FIREFOX)
        headers = {
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Referer': SITE_REFERER,
            'Sec-Fetch-Dest': 'iframe',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'cross-site',
            'Sec-Fetch-Storage-Access': 'none',
            'Upgrade-Insecure-Requests': '1',
        }
        response = session.get(url, headers=headers, timeout=DEFAULT_TIMEOUT)
        if response.status_code != 200:
            raise ResolveError('Alloha: HTTP %s' % response.status_code)
        html = response.text
        viewporti_match = re.search(
            r'<meta name="viewporti" content="([^"]+)"', html
        )
        if not viewporti_match:
            raise ResolveError('Alloha: не найден viewporti')
        token_match = re.search(r"token:\s*'([^']+)'", html)
        ref_match = re.search(r"refToken:\s*'([^']+)'", html)
        lid_match = re.search(r"loadId:\s*'([^']+)'", html)
        fl_match = re.search(
            r"const fileList = JSON\.parse\('(.*?)'\);", html, re.S
        )
        if not (token_match and fl_match):
            raise ResolveError('Alloha: не удалось разобрать страницу плеера')
        fl_raw = fl_match.group(1)
        try:
            file_list = json.loads(fl_raw)
        except ValueError:
            file_list = json.loads(
                fl_raw.encode('utf-8').decode('unicode_escape')
            )
        return {
            'session': session,
            'url': url,
            'viewporti': viewporti_match.group(1),
            'token': token_match.group(1),
            'ref_token': ref_match.group(1) if ref_match else '',
            'load_id': lid_match.group(1) if lid_match else '',
            'file_list': file_list,
        }

    def _leaf(self, file_list, season, episode):
        if file_list.get('type') != 'serial':
            active = file_list.get('active') or {}
            if not active.get('id'):
                raise ResolveError('Alloha: нет активного файла')
            return active
        seasons = file_list.get('all') or {}
        season_data = seasons.get(str(season))
        if season_data is None:
            season_data = seasons.get(season)
        if not season_data:
            raise ResolveError('Alloha: сезон %s не найден' % season)
        episode_data = season_data.get(str(episode))
        if episode_data is None:
            episode_data = season_data.get(episode)
        if not episode_data:
            raise ResolveError('Alloha: серия %s не найдена' % episode)
        active = file_list.get('active') or {}
        translation_id = active.get('id_translation')
        leaf = None
        if translation_id is not None:
            leaf = episode_data.get('t%s' % translation_id)
        if not leaf:
            active_translation = active.get('translation')
            for value in episode_data.values():
                if value.get('translation') == active_translation:
                    leaf = value
                    break
        if not leaf:
            leaf = next(iter(episode_data.values()))
        return leaf

    def seasons(self, player):
        data = self._load(player.url)
        file_list = data['file_list']
        if file_list.get('type') != 'serial':
            return []
        seasons = []
        for season_key, season_data in (file_list.get('all') or {}).items():
            if not isinstance(season_data, dict):
                continue
            episodes = []
            for episode_key, episode_data in season_data.items():
                if not isinstance(episode_data, dict) or not episode_data:
                    continue
                number = _to_int(episode_key)
                if number is None:
                    continue
                episodes.append({
                    'number': number,
                    'title': 'Серия %s' % episode_key,
                })
            if not episodes:
                continue
            number = _to_int(season_key)
            if number is None:
                continue
            seasons.append({
                'number': number,
                'title': 'Сезон %s' % season_key,
                'episodes': sorted(episodes, key=lambda e: e['number']),
            })
        seasons.sort(key=lambda s: s['number'])
        return seasons

    def _split_mirrors(self, raw_url):
        return [
            part.strip()
            for part in (raw_url or '').split(' or ')
            if part.strip()
        ]

    def _pick_mirror_index(self, raw_url, headers):
        mirrors = self._split_mirrors(raw_url)
        if not mirrors:
            return None
        if len(mirrors) == 1:
            return 0
        session = make_session(USER_AGENT_FIREFOX)
        for index, mirror in enumerate(mirrors):
            try:
                response = session.get(
                    mirror, headers=headers, timeout=10, stream=True
                )
                status = response.status_code
                response.close()
                if status == 200:
                    return index
            except Exception:
                continue
        return 0

    def _pick_mirror(self, raw_url, headers):
        mirrors = self._split_mirrors(raw_url)
        if not mirrors:
            return None
        index = self._pick_mirror_index(raw_url, headers)
        if index is None:
            return None
        return mirrors[index] if index < len(mirrors) else mirrors[0]

    def _subtitles(self, payload, headers, base_url=None):
        items = []
        for track in payload.get('tracks') or []:
            if not isinstance(track, dict):
                continue
            src = _as_text(track.get('src') or track.get('file')).strip()
            if not src:
                continue
            kind = _as_text(track.get('kind') or 'captions').strip().lower()
            if kind not in ('captions', 'caption', 'subtitles', 'subtitle', 'cc'):
                continue
            if base_url:
                src = urljoin(base_url, src)
            items.append({
                'url': src,
                'label': track.get('label') or track.get('language') or 'Субтитры',
                'language': track.get('language') or '',
                'default': bool(track.get('default')),
                'headers': dict(headers),
            })
        return _clean_subtitles(items)

    def _origin(self, url):
        match = re.match(r'^(https?://[^/?#]+)', url or '')
        return match.group(1) if match else self.site

    def resolve(
        self, player, season=None, episode=None, quality=None,
        with_subtitles=True
    ):
        last_error = None
        origin = self._origin(player.url)
        for attempt in range(3):
            try:
                data = self._load(player.url)
                file_list = data['file_list']
                leaf = self._leaf(file_list, season, episode)
                file_id = leaf.get('id')
                if not file_id:
                    raise ResolveError('Alloha: нет id файла')
                borth = compute_borth(data['viewporti'])
                form = {
                    'token': data['token'],
                    'av1': 'true',
                    'autoplay': '0',
                    '_ref': data['ref_token'],
                    'lid': data['load_id'],
                    'audio': '',
                    'subtitle': '',
                }
                path = (
                    '/trailers/'
                    if file_list.get('type') == 'trailer'
                    else '/movies/'
                )
                headers = {
                    'User-Agent': USER_AGENT_FIREFOX,
                    'Accept': '*/*',
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Referer': player.url,
                    'Origin': origin,
                    'X-Requested-With': 'XMLHttpRequest',
                    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                    'Borth': borth,
                    'Sec-Fetch-Dest': 'empty',
                    'Sec-Fetch-Mode': 'cors',
                    'Sec-Fetch-Site': 'same-origin',
                }
                response = data['session'].post(
                    origin + '/bnsi' + path + str(file_id),
                    data=form,
                    headers=headers,
                    timeout=DEFAULT_TIMEOUT,
                )
                if response.status_code != 200:
                    last_error = ResolveError(
                        'Alloha: HTTP %s' % response.status_code
                    )
                    if attempt < 2:
                        time.sleep(1.0)
                    continue
                payload = response.json()
                sources = payload.get('hlsSource') or []
                defaults = [
                    source for source in sources if source.get('default')
                ]
                chosen = defaults + [
                    source for source in sources
                    if source not in defaults
                ]
                pnc = payload.get('pnc') or []
                if not pnc:
                    last_error = ResolveError(
                        'Alloha: сервер не выдал токен доступа'
                    )
                    if attempt < 2:
                        time.sleep(1.0)
                    continue
                source_controls = {}
                controls_requests = []
                for source in chosen:
                    top_key = ''
                    quality_keys = [
                        key for key, value in (source.get('quality') or {}).items()
                        if value
                    ]
                    if quality_keys:
                        top_key = str(max(
                            quality_keys,
                            key=lambda key: _to_int(
                                re.sub(r'[^0-9]', '', str(key)), 0
                            ),
                        ))
                    key = (top_key, str(source.get('audioId') or '1'))
                    source_controls[id(source)] = key
                    controls_requests.append(key)
                controls_map = {}
                if payload.get('pnr') and payload.get('pnk'):
                    controls_map = get_alloha_configs(
                        payload.get('pnr'),
                        payload.get('pnk'),
                        controls_requests,
                        timeout=4.0,
                        budget=10.0,
                    )
                source_quality = (
                    leaf.get('quality')
                    or (file_list.get('active') or {}).get('quality')
                    or ''
                )
                streams = []
                shared_mirror_index = None
                for source in chosen:
                    qualities = source.get('quality') or {}
                    label = source.get('label') or 'Alloha'
                    edge_hash, playlist_hash = controls_map.get(
                        source_controls.get(id(source)), (None, None)
                    )
                    manifest_controls = playlist_hash or edge_hash or pnc[0]
                    stream_controls = edge_hash or playlist_hash or pnc[0]
                    base_headers = {
                        'User-Agent': USER_AGENT_FIREFOX,
                        'Referer': origin + '/',
                        'Origin': origin,
                        'Authorizations': 'Bearer %s' % ALLOHA_GUARD,
                    }
                    manifest_headers = dict(base_headers)
                    manifest_headers['Accepts-Controls'] = manifest_controls
                    stream_headers = dict(base_headers)
                    stream_headers['Accepts-Controls'] = stream_controls
                    subtitles = (
                        self._subtitles(
                            payload, stream_headers, base_url=player.url
                        )
                        if with_subtitles else []
                    )
                    if quality is None:
                        quality_items = []
                        for quality_key, raw_url in qualities.items():
                            if not raw_url:
                                continue
                            height = _to_int(
                                re.sub(r'[^0-9]', '', str(quality_key)), 0
                            )
                            quality_items.append(
                                (height, quality_key, raw_url)
                            )
                        quality_items.sort(
                            key=lambda item: item[0], reverse=True
                        )
                    else:
                        raw_url = pick_quality(qualities, quality)
                        quality_items = (
                            [(quality, str(quality), raw_url)]
                            if raw_url else []
                        )
                    if quality_items and shared_mirror_index is None:
                        shared_mirror_index = self._pick_mirror_index(
                            quality_items[0][2], manifest_headers
                        )
                    mirror_index = shared_mirror_index
                    for height, quality_key, raw_url in quality_items:
                        mirrors = self._split_mirrors(raw_url)
                        if not mirrors:
                            continue
                        if mirror_index is None:
                            index = 0
                        else:
                            index = (
                                mirror_index
                                if mirror_index < len(mirrors)
                                else 0
                            )
                        url = mirrors[index]
                        quality_label = (
                            '%sp' % quality_key
                            if str(quality_key).isdigit()
                            else str(quality_key)
                        )
                        suffix = (
                            ' (%s)' % source_quality
                            if source_quality else ''
                        )
                        streams.append({
                            'url': url,
                            'manifest_type': 'hls',
                            'headers': stream_headers,
                            'manifest_headers': manifest_headers,
                            'label': 'Alloha — %s%s [%s]' % (
                                label, suffix, quality_label
                            ),
                            'quality': height,
                            'audio': label,
                            'audio_id': source.get('audioId'),
                            'audio_default': bool(source.get('default')),
                            'source_quality': source_quality,
                            'subtitles': subtitles,
                        })
                if streams:
                    return streams
                last_error = ResolveError('Alloha: нет доступных зеркал')
            except ResolveError as exc:
                last_error = exc
            if attempt < 2:
                time.sleep(1.0)
        raise last_error or ResolveError('Alloha: нет видеопотоков')


class VeoveoResolver(object):
    name = 'Veoveo'
    origin = 'https://kurolesya.link'

    def _load(self, url):
        session = make_session(USER_AGENT_CHROME)
        response = session.get(
            url,
            headers={
                'Referer': SITE_REFERER,
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if response.status_code != 200:
            raise ResolveError('Veoveo: HTTP %s' % response.status_code)
        html = response.text
        headers_match = re.search(
            r'window\.REQUEST_HEADERS=(\{.*?\});', html
        )
        base_match = re.search(r"window\.ENV_BASE_URL='([^']+)'", html)
        movie_match = re.search(r'[?&]movie_id=(\d+)', response.url or url)
        if not (headers_match and base_match and movie_match):
            raise ResolveError('Veoveo: не удалось разобрать страницу плеера')
        headers = json.loads(headers_match.group(1))
        headers.update({
            'X-Ancestor-Origin': 'https://reyhoho.fun',
            'X-Parent-Referrer': SITE_REFERER,
            'X-Has-Token': 'true',
            'Origin': self.origin,
            'Referer': self.origin + '/',
            'Accept': 'application/json, text/plain, */*',
        })
        return {
            'session': session,
            'base': base_match.group(1) + '/catalog-api',
            'headers': headers,
            'content_id': movie_match.group(1),
        }

    def _api_get(self, ctx, path, params=None, allow_404=False):
        response = ctx['session'].get(
            ctx['base'] + path,
            headers=ctx['headers'],
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code != 200:
            raise ResolveError('Veoveo: HTTP %s' % response.status_code)
        return response.json()

    def _episodes(self, ctx):
        return self._api_get(
            ctx, '/episodes', {'content-id': ctx['content_id']}
        ) or []

    def _master_info(self, url, headers, with_subtitles=True):
        text, final_url = _fetch_master(url, headers)
        if not text:
            return [], []
        heights = _parse_master_heights(text)
        subtitles = (
            _parse_master_subtitles(text, final_url, headers)
            if with_subtitles else []
        )
        return heights, subtitles

    def seasons(self, player):
        ctx = self._load(player.url)
        seasons_raw = self._api_get(
            ctx,
            '/contents/%s/seasons' % ctx['content_id'],
            allow_404=True,
        )
        if not seasons_raw:
            return []
        episodes_raw = self._episodes(ctx)
        seasons = []
        for index, season in enumerate(seasons_raw):
            season_id = season.get('id')
            number = _to_int(season.get('order'), index + 1)
            episodes = []
            for episode in episodes_raw:
                episode_season = episode.get('season') or {}
                if episode_season.get('id') != season_id:
                    continue
                ep_number = _to_int(episode.get('order'), len(episodes) + 1)
                episodes.append({
                    'number': ep_number,
                    'title': episode.get('title') or ('Серия %d' % ep_number),
                })
            episodes.sort(key=lambda e: e['number'])
            if not episodes:
                continue
            seasons.append({
                'number': number,
                'title': season.get('title') or ('Сезон %d' % number),
                'episodes': episodes,
            })
        seasons.sort(key=lambda s: s['number'])
        return seasons

    def resolve(
        self, player, season=None, episode=None, quality=None,
        with_subtitles=True
    ):
        ctx = self._load(player.url)
        episodes = self._episodes(ctx)
        if not episodes:
            raise ResolveError('Veoveo: нет эпизодов')
        target = None
        if season is None and episode is None:
            target = episodes[0]
        else:
            for item in episodes:
                item_season = (item.get('season') or {}).get('order')
                item_number = item.get('order')
                if (
                    _to_int(item_season) == _to_int(season)
                    and _to_int(item_number) == _to_int(episode)
                ):
                    target = item
                    break
        if target is None:
            raise ResolveError('Veoveo: серия не найдена')
        streams = []
        for variant in target.get('episodeVariants') or []:
            filepath = variant.get('filepath')
            if not filepath:
                continue
            manifest_type = 'mp4'
            if '.m3u8' in filepath:
                manifest_type = 'hls'
            elif '.mpd' in filepath:
                manifest_type = 'mpd'
            title = variant.get('title') or 'видео'
            audio_label = 'Veoveo — %s' % title
            label = audio_label
            if manifest_type == 'mp4':
                label += ' (mp4)'
            headers = {
                'Referer': self.origin + '/',
                'User-Agent': USER_AGENT_CHROME,
            }
            heights = None
            subtitles = []
            if manifest_type == 'hls':
                heights, subtitles = self._master_info(
                    filepath, headers, with_subtitles=with_subtitles
                )
            streams.extend(_quality_streams(
                filepath,
                label,
                headers,
                manifest_type,
                quality,
                audio=audio_label,
                subtitles=subtitles,
                heights=heights,
            ))
        if not streams and target.get('m3u8MasterFilePath'):
            headers = {
                'Referer': self.origin + '/',
                'User-Agent': USER_AGENT_CHROME,
            }
            master_url = target.get('m3u8MasterFilePath')
            heights, subtitles = self._master_info(
                master_url, headers, with_subtitles=with_subtitles
            )
            streams.extend(_quality_streams(
                master_url,
                'Veoveo',
                headers,
                'hls',
                quality,
                subtitles=subtitles,
                heights=heights,
            ))
        streams.sort(key=lambda s: (
            0 if s.get('manifest_type') == 'hls' else 1,
            -(s.get('quality') or 0),
        ))
        if not streams:
            raise ResolveError('Veoveo: нет видеопотоков')
        return streams


def _scan_balanced(text, start):
    open_ch = text[start]
    close_ch = ']' if open_ch == '[' else '}'
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == open_ch:
            depth += 1
        elif char == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _extract_json_after(text, marker):
    start = 0
    while True:
        index = text.find(marker, start)
        if index < 0:
            return None
        index += len(marker)
        while index < len(text) and text[index] in ' \t\r\n:':
            index += 1
        if index < len(text) and text[index] in '[{':
            raw = _scan_balanced(text, index)
            if raw:
                return raw
        start = index + 1


class CollapsResolver(object):
    name = 'Collaps'

    def _load(self, url):
        session = make_session(USER_AGENT_CHROME)
        response = session.get(
            url,
            headers={
                'Referer': SITE_REFERER,
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if response.status_code != 200:
            raise ResolveError('Collaps: HTTP %s' % response.status_code)
        return response.text

    def _movie_hls(self, html):
        match = re.search(r'source:\s*\{', html)
        if not match:
            return None
        segment = html[match.end():match.end() + 8000]
        hls = re.search(r'hls:\s*"([^"]+)"', segment)
        if hls:
            return hls.group(1)
        return None

    def _seasons_raw(self, html):
        raw = _extract_json_after(html, 'seasons:')
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def _streams(self, url, label, quality=None, subtitles=None):
        if '.m3u8' in url:
            manifest_type = 'hls'
        elif '.mpd' in url:
            manifest_type = 'mpd'
        else:
            manifest_type = 'mp4'
        headers = {
            'Referer': SITE_REFERER,
            'User-Agent': USER_AGENT_CHROME,
        }
        return _quality_streams(
            url, label, headers, manifest_type, quality, subtitles=subtitles
        )

    def _cc_subtitles(self, raw_cc):
        if isinstance(raw_cc, str):
            try:
                raw_cc = json.loads(raw_cc)
            except ValueError:
                raw_cc = []
        headers = {
            'Referer': SITE_REFERER,
            'User-Agent': USER_AGENT_CHROME,
        }
        items = []
        for item in raw_cc or []:
            if not isinstance(item, dict):
                continue
            url = item.get('url')
            if not url:
                continue
            name = item.get('name') or 'Субтитры'
            items.append({
                'url': url,
                'label': name,
                'headers': dict(headers),
                'format': 'vtt',
            })
        return _clean_subtitles(items)

    def _html_subtitles(self, html):
        match = re.search(r'(?<![\w$])cc\s*:\s*([\[{])', html or '')
        if not match:
            return []
        raw = _scan_balanced(html, match.start(1))
        if not raw:
            return []
        try:
            cc = json.loads(raw)
        except ValueError:
            return []
        return self._cc_subtitles(cc)

    def seasons(self, player):
        html = self._load(player.url)
        raw = self._seasons_raw(html)
        if not raw:
            return []
        seasons = []
        for index, season in enumerate(raw):
            number = _to_int(season.get('season'), index + 1)
            episodes = []
            for ep_index, episode in enumerate(season.get('episodes') or []):
                ep_number = _to_int(episode.get('episode'), ep_index + 1)
                if ep_number is None:
                    continue
                episodes.append({
                    'number': ep_number,
                    'title': 'Серия %s' % episode.get('episode'),
                })
            episodes.sort(key=lambda e: e['number'])
            if not episodes:
                continue
            seasons.append({
                'number': number,
                'title': 'Сезон %s' % season.get('season'),
                'episodes': episodes,
            })
        seasons.sort(key=lambda s: s['number'])
        return seasons

    def _find_episode(self, raw, season, episode):
        for season_item in raw:
            if _to_int(season_item.get('season')) != _to_int(season):
                continue
            for episode_item in season_item.get('episodes') or []:
                if _to_int(episode_item.get('episode')) == _to_int(episode):
                    return episode_item
        return None

    def resolve(
        self, player, season=None, episode=None, quality=None,
        with_subtitles=True
    ):
        html = self._load(player.url)
        if season is None and episode is None:
            subtitles = (
                self._html_subtitles(html) if with_subtitles else []
            )
            hls = self._movie_hls(html)
            if hls:
                return self._streams(
                    hls, 'Collaps', quality, subtitles=subtitles
                )
            raw = self._seasons_raw(html)
            if raw:
                ordered = sorted(
                    raw, key=lambda item: _to_int(item.get('season'), 0)
                )
                for season_item in ordered:
                    for episode_item in season_item.get('episodes') or []:
                        url = episode_item.get('hls') or episode_item.get('dash')
                        if url:
                            return self._streams(
                                url,
                                'Collaps',
                                quality,
                                subtitles=(
                                    self._cc_subtitles(
                                        episode_item.get('cc')
                                    )
                                    if with_subtitles else []
                                ),
                            )
            raise ResolveError('Collaps: нет видеопотока')
        raw = self._seasons_raw(html)
        if not raw:
            hls = self._movie_hls(html)
            if hls:
                return self._streams(
                    hls,
                    'Collaps',
                    quality,
                    subtitles=(
                        self._html_subtitles(html)
                        if with_subtitles else []
                    ),
                )
            raise ResolveError('Collaps: нет списка серий')
        episode_item = self._find_episode(raw, season, episode)
        if not episode_item:
            raise ResolveError('Collaps: серия не найдена')
        url = episode_item.get('hls') or episode_item.get('dash')
        if not url:
            raise ResolveError('Collaps: нет ссылки на видео')
        subtitles = (
            self._cc_subtitles(episode_item.get('cc'))
            if with_subtitles else []
        )
        return self._streams(url, 'Collaps', quality, subtitles=subtitles)


VIBIX_BASE = 'https://river-3-329.kinescopecdn.net'
VIBIX_KEY_SIG = 'RTAJTmjFegZfxynQ95EwdoqYrQ2T5ZJE'
VIBIX_KEY_DEC = 'RySdvcyu5iTUxn97vn4HwoniwgxaCynA'


def _js_hash(text):
    value = 0
    if len(text) == 0:
        return '0'
    for char in text:
        value = ((value << 5) - value + ord(char)) & 0xFFFFFFFF
        if value >= 0x80000000:
            value -= 0x100000000
    first = format(abs(value), 'x')
    while len(first) < 8:
        first = '0' + first
    parts = [first]
    for index in range(0, len(text), 3):
        chunk = text[index:index + 3]
        parts.append(format(sum(ord(c) for c in chunk), 'x'))
    return ''.join(parts)


def _vibix_sign(domain, iframe_url, timestamp, nonce, meta=''):
    key = VIBIX_KEY_SIG
    data = '|'.join([
        domain or '',
        iframe_url or '',
        str(timestamp),
        nonce,
        str(meta or ''),
    ])
    if len(key) > 64:
        key = _js_hash(key)
    while len(key) < 64:
        key += '\x00'
    first = ''.join(chr(ord(key[i]) ^ 54) for i in range(64))
    second = ''.join(chr(ord(key[i]) ^ 92) for i in range(64))
    inner = _js_hash(first + data)
    return _js_hash(second + inner)


def _vibix_decode_v1(payload):
    reversed_text = payload[::-1]
    raw = base64.b64decode(reversed_text + '=' * (-len(reversed_text) % 4))
    key = VIBIX_KEY_DEC.encode('utf-8')
    decoded = bytes(
        byte ^ key[index % len(key)] for index, byte in enumerate(raw)
    )
    return json.loads(decoded.decode('utf-8'))


def _vibix_parse_urls(file_value):
    text = (file_value or '').strip()
    if not text:
        return []
    if text.startswith('http://') or text.startswith('https://'):
        return [('', text)]
    results = []
    for group in re.split(r',(?=\[)', text):
        group = group.strip()
        if not group:
            continue
        quality = ''
        match = re.match(r'^\[([^\]]+)\](.*)$', group, re.S)
        if match:
            quality = match.group(1)
            group = match.group(2)
        for part in group.split(';'):
            part = part.strip()
            if not part:
                continue
            voice_match = re.match(r'^\{[^}]*\}(.+)$', part, re.S)
            if voice_match:
                part = voice_match.group(1).strip()
            if part.startswith('http://') or part.startswith('https://'):
                results.append((quality, part))
    return results


def _vibix_pick_url(file_value, quality=None):
    urls = _vibix_parse_urls(file_value)
    if not urls:
        return None
    qualities = {}
    for quality_label, url in urls:
        qualities.setdefault(quality_label or '0', url)
    return pick_quality(qualities, quality)


class VibixResolver(object):
    name = 'Vibix'
    base = VIBIX_BASE

    def _parse_player(self, player):
        url = player.url or ''
        pub = re.search(r'data-publisher-id="(\d+)"', url)
        ctype = re.search(r'data-type="(movie|serial)"', url)
        cid = re.search(r'data-id="(\d+)"', url)
        if not (pub and ctype and cid):
            raise ResolveError('Vibix: не удалось разобрать параметры')
        return pub.group(1), ctype.group(1), cid.group(1)

    def _api(self, player):
        pub, ctype, cid = self._parse_player(player)
        segment = 'embed' if ctype == 'movie' else 'embed-serials'
        iframe_url = '%s/%s/%s/%s?lang=ru' % (
            self.base, pub, segment, cid
        )
        timestamp = int(time.time())
        nonce = ''.join(
            random.choice(string.ascii_lowercase + string.digits)
            for _ in range(11)
        )
        signature = _vibix_sign(
            'reyhoho.fun', iframe_url, timestamp, nonce, ''
        )
        params = {
            'lang': 'ru',
            'domain': 'reyhoho.fun',
            'iframe_url': iframe_url,
            'sig': signature,
            'ts': timestamp,
            'nonce': nonce,
            'meta': '',
            'a': '0',
            'nc': int(time.time() * 1000 // 60000),
        }
        session = make_session(USER_AGENT_FIREFOX)
        response = session.get(
            self.base + '/api/v1/' + segment + '/' + cid,
            params=params,
            headers={'Referer': iframe_url},
            timeout=DEFAULT_TIMEOUT,
        )
        if response.status_code != 200:
            raise ResolveError('Vibix: HTTP %s' % response.status_code)
        payload = response.json()
        if isinstance(payload, dict) and 'p' in payload and 'v' in payload:
            if payload.get('v') == 1:
                payload = _vibix_decode_v1(payload.get('p') or '')
            else:
                payload = json.loads(payload.get('p') or '{}')
        return ctype, cid, payload

    def seasons(self, player):
        ctype, _cid, payload = self._api(player)
        if ctype != 'serial' or not isinstance(payload, dict):
            return []
        data = payload.get('data') or {}
        playlist = data.get('playlist') if isinstance(data, dict) else None
        if not isinstance(playlist, list):
            return []
        seasons = []
        for index, season in enumerate(playlist):
            if not isinstance(season, dict):
                continue
            folder = season.get('folder')
            if not isinstance(folder, list):
                continue
            number = _first_int(season.get('title')) or (index + 1)
            episodes = []
            for ep_index, episode in enumerate(folder):
                if not isinstance(episode, dict):
                    continue
                ep_number = _first_int(episode.get('title')) or (ep_index + 1)
                episodes.append({
                    'number': ep_number,
                    'title': episode.get('title') or ('Серия %d' % ep_number),
                })
            if not episodes:
                continue
            seasons.append({
                'number': number,
                'title': season.get('title') or ('Сезон %d' % number),
                'episodes': episodes,
            })
        seasons.sort(key=lambda s: s['number'])
        return seasons

    def resolve(self, player, season=None, episode=None, quality=None):
        ctype, _cid, payload = self._api(player)
        if not isinstance(payload, dict):
            raise ResolveError('Vibix: пустой ответ')
        data = payload.get('data') or {}
        playlist = data.get('playlist') if isinstance(data, dict) else None
        if not playlist:
            raise ResolveError('Vibix: контент не найден')
        file_value = None
        if ctype == 'movie':
            item = playlist[0] if isinstance(playlist, list) else playlist
            if isinstance(item, dict):
                file_value = item.get('file')
            elif isinstance(item, str):
                file_value = item
        else:
            seasons = playlist if isinstance(playlist, list) else []
            target_season = None
            if season is None:
                target_season = seasons[0] if seasons else None
            else:
                for index, season_item in enumerate(seasons):
                    if not isinstance(season_item, dict):
                        continue
                    number = _first_int(season_item.get('title')) or (index + 1)
                    if number == _to_int(season):
                        target_season = season_item
                        break
            if target_season:
                folder = target_season.get('folder') or []
                target_episode = None
                if episode is None:
                    target_episode = folder[0] if folder else None
                else:
                    for ep_index, episode_item in enumerate(folder):
                        if not isinstance(episode_item, dict):
                            continue
                        number = _first_int(episode_item.get('title')) or (ep_index + 1)
                        if number == _to_int(episode):
                            target_episode = episode_item
                            break
                if isinstance(target_episode, dict):
                    file_value = target_episode.get('file')
        if not file_value:
            raise ResolveError('Vibix: нет файла')
        url = _vibix_pick_url(file_value, quality)
        if not url:
            raise ResolveError('Vibix: нет ссылки на видео')
        manifest_type = 'hls' if '.m3u8' in url else 'mp4'
        return [{
            'url': url,
            'manifest_type': manifest_type,
            'headers': {
                'Referer': self.base + '/',
                'User-Agent': USER_AGENT_FIREFOX,
            },
            'label': 'Vibix',
        }]


class TurboResolver(object):
    name = 'Turbo'

    def seasons(self, player):
        return []

    def resolve(self, player, season=None, episode=None, quality=None):
        raise ResolveError(
            'Turbo: плеер защищён JS-проверкой и не поддерживается'
        )


RESOLVERS = {
    'alloha': AllohaResolver(),
    'veoveo': VeoveoResolver(),
    'collaps': CollapsResolver(),
}


def get_resolver(ptype):
    return RESOLVERS.get((ptype or '').lower())


def seasons_with_fallback(players, preferred=None, log=None):
    errors = []
    for player in order_players(players, preferred):
        resolver = get_resolver(player.type)
        if resolver is None or player.key == 'turbo':
            continue
        try:
            seasons = resolver.seasons(player)
            if seasons:
                return seasons, player, errors
        except Exception as exc:
            errors.append('%s: %s' % (player.type, exc))
            if log:
                log('seasons %s failed: %s' % (player.type, exc))
    return None, None, errors


def resolve_with_fallback(
    players, preferred=None, season=None, episode=None,
    quality=None, log=None, with_subtitles=True
):
    errors = []
    for player in order_players(players, preferred):
        resolver = get_resolver(player.type)
        if resolver is None or player.key == 'turbo':
            continue
        try:
            streams = resolver.resolve(
                player,
                season=season,
                episode=episode,
                quality=quality,
                with_subtitles=with_subtitles,
            )
            if streams:
                return streams, player, errors
        except Exception as exc:
            errors.append('%s: %s' % (player.type, exc))
            if log:
                log('resolve %s failed: %s' % (player.type, exc))
    return None, None, errors
