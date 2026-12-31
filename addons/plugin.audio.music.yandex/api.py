# -*- coding: utf-8 -*-
from abc import abstractmethod
from xml.etree import ElementTree
import uuid

import requests


GENRES = {"all": "Музыка всех жанров",
        "pop": "Поп",
        "indie": "Инди",
        "rock": "Рок",
        "metal": "Метал",
        "alternative": "Альтернатива",
        "electronics": "Электроника",
        "electronic": "Электроника",
        "dance": "Танцевальная",
        "rap": "Рэп и хип-хоп",
        "hip-hop": "Рэп и хип-хоп",
        "rnb": "R&B",
        "r-n-b": "R&B",
        "jazz": "Джаз",
        "blues": "Блюз",
        "reggae": "Регги",
        "ska": "Ска",
        "punk": "Панк",
        "folk": "Музыка мира",
        "world": "Музыка мира",
        "classical": "Классика",
        "estrada": "Эстрада",
        "shanson": "Шансон",
        "country": "Кантри",
        "soundtrack": "Саундтреки",
        "relax": "Лёгкая музыка",
        "easy": "Лёгкая музыка",
        "bard": "Авторская песня",
        "singer-songwriter": "Авторская песня",
        "forchildren": "Детская",
        "for-children": "Детская",
        "fairytales": "Аудиосказки",
        "other": "Другое",
        "ruspop": "Русская поп-музыка",
        "disco": "Диско",
        "kpop": "K-pop",
        "local-indie": "Местное",
        "rusrock": "Русский рок",
        "rnr": "Рок-н-ролл",
        "rock-n-roll": "Рок-н-ролл",
        "prog": "Прогрессивный рок",
        "prog-rock": "Прогрессивный рок",
        "postrock": "Пост-рок",
        "post-rock": "Пост-рок",
        "newwave": "New Wave",
        "new-wave": "New Wave",
        "ukrrock": "Украинский рок",
        "folkrock": "Фолк-рок",
        "stonerrock": "Стоунер-рок",
        "hardrock": "Хард-рок",
        "classicmetal": "Классический метал",
        "progmetal": "Прогрессив метал",
        "numetal": "Ню-метал",
        "epicmetal": "Эпический метал",
        "folkmetal": "Фолк метал",
        "extrememetal": "Экстрим метал",
        "industrial": "Индастриал",
        "posthardcore": "Пост-хардкор",
        "hardcore": "Хардкор",
        "dubstep": "Дабстеп",
        "experimental": "Экспериментальная",
        "house": "Хаус",
        "techno": "Техно",
        "trance": "Транс",
        "dnb": "Драм-н-бэйс",
        "drum-n-bass": "Драм-н-бэйс",
        "rusrap": "Русский рэп",
        "foreignrap": "Иностранный рэп",
        "urban": "R&B и Урбан",
        "soul": "Соул",
        "funk": "Фанк",
        "tradjazz": "Традиционный",
        "trad-jass": "Традиционный",
        "conjazz": "Современный",
        "modern-jazz": "Современный",
        "reggaeton": "Реггетон",
        "dub": "Даб",
        "rusfolk": "Русская",
        "russian": "Русская",
        "tatar": "Татарская",
        "caucasian": "Кавказская",
        "celtic": "Кельтская",
        "balkan": "Балканская",
        "eurofolk": "Европейская",
        "european": "Европейская",
        "jewish": "Еврейская",
        "eastern": "Восточная",
        "african": "Африканская",
        "latinfolk": "Латиноамериканская",
        "latin-american": "Латиноамериканская",
        "amerfolk": "Американская",
        "american": "Американская",
        "romances": "Романсы",
        "argentinetango": "Аргентинское танго",
        "vocal": "Вокал",
        "opera": "Вокал",
        "modern": "Современная классика",
        "modern-classical": "Современная классика",
        "rusestrada": "Русская",
        "films": "Из фильмов",
        "tvseries": "Из сериалов",
        "tv-series": "Из сериалов",
        "animated": "Из мультфильмов",
        "animated-films": "Из мультфильмов",
        "videogame": "Из видеоигр",
        "videogame-music": "Из видеоигр",
        "musical": "Мюзиклы",
        "bollywood": "Болливуд",
        "lounge": "Лаундж",
        "newage": "Нью-эйдж",
        "new-age": "Нью-эйдж",
        "meditation": "Медитация",
        "meditative": "Медитация",
        "rusbards": "Русская",
        "foreignbard": "Иностранная",
        "sport": "Спортивная",
        "holiday": "Праздничная",
        "spoken": "Аудиокниги",
        "audio-books": "Аудиокниги",
        "children": "Детская",
        "news": "Новости",
        "society": "Общество и культура",
        "education": "Образование",
        }


def get_image(image):
    if not image:
        return 'https://music.yandex.ru/blocks/common/default.200x200.png'
    image = image.replace('%%', 'orig')
    if image.startswith('//'):
        return 'https:' + image
    if image.startswith('http'):
        return image
    return 'https://' + image


def get_artists(obj):
    artists = obj.get('artists') or []
    return ', '.join(artist.get('name', '') for artist in artists if isinstance(artist, dict))


def get_labels(obj):
    labels = obj.get('labels') or []
    return ', '.join(label.get('name', '') for label in labels if isinstance(label, dict))


def get_genre(obj, multiply=False):
    if multiply:
        genres_list = []
        for genre in obj or []:
            genres_list.append(GENRES.get(genre, genre))
        return ', '.join(genres_list)
    genre = obj.get('genre') if isinstance(obj, dict) else None
    return GENRES.get(genre, genre)


def get_duration(obj):
    return obj.get('durationMs', 0) / 1000


OAUTH_CLIENT_ID = '23cabbbdc6cd418abb4b39c32c41195d'
OAUTH_CLIENT_SECRET = '53bc75238f0c4d08a118e51fe9203300'
OAUTH_DEVICE_CODE_URL = 'https://oauth.yandex.ru/device/code'
OAUTH_TOKEN_URL = 'https://oauth.yandex.ru/token'


def request_device_code():
    try:
        response = requests.post(OAUTH_DEVICE_CODE_URL, data={
            'client_id': OAUTH_CLIENT_ID,
            'device_id': 'kodi-' + uuid.uuid4().hex[:16],
            'device_name': 'Kodi',
        }, timeout=30)
        return response.json()
    except Exception:
        return {}


def poll_device_token(device_code):
    try:
        response = requests.post(OAUTH_TOKEN_URL, data={
            'grant_type': 'device_code',
            'code': device_code,
            'client_id': OAUTH_CLIENT_ID,
            'client_secret': OAUTH_CLIENT_SECRET,
        }, timeout=30)
        data = response.json()
    except Exception:
        return None
    return data.get('access_token')


class AbstractYandexModel(object):
    url = 'https://api.music.yandex.net'
    default_params = {}
    default_headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
        'X-Yandex-Music-Client': 'YandexMusicWeb/2.0',
        'Referer': 'https://music.yandex.ru/',
    }
    token = ''
    session = None

    def __init__(self):
        self.body = self.connect()
        AbstractYandexModel.session = AbstractYandexModel.session or requests.Session()

    @abstractmethod
    def connect(self):
        pass

    def make_response(self, url, params=None, data=None, cookies=None, headers={}, method='get'):
        params = dict(params or {})
        params.update(**self.default_params)
        request_headers = dict(self.default_headers)
        request_headers.update(headers or {})
        if self.token:
            request_headers['Authorization'] = 'OAuth ' + self.token
        response = getattr(AbstractYandexModel.session, method)(
            self.url + url,
            params=params,
            data=data,
            cookies=cookies,
            headers=request_headers,
            timeout=30,
        )
        try:
            return response.json()
        except ValueError:
            return {}

    def __getattr__(self, item):
        return self.body.get(item)


def set_token(token):
    AbstractYandexModel.token = (token or '').strip()


class Album(AbstractYandexModel):
    def __init__(self, id):
        self.id = id
        super(Album, self).__init__()

    @property
    def image(self):
        return get_image(self.body['coverUri'])

    @property
    def artist(self):
        return get_artists(self.body)

    @property
    def genre(self):
        return get_genre(self.body)

    def connect(self):
        response = self.make_response('/albums/%s/with-tracks' % self.id)
        return response.get('result', {})


class Playlist(AbstractYandexModel):
    def __init__(self, owner_id, id):
        self.owner_id = owner_id
        self.id = id
        super(Playlist, self).__init__()

    @property
    def image(self):
        return get_image(self.body.get('ogImage'))

    def connect(self):
        response = self.make_response('/users/%s/playlists/%s' % (self.owner_id, self.id))
        return response.get('result', {})


class Track(AbstractYandexModel):
    def __init__(self, album_id, id, own=False):
        self.album_id = album_id
        self.id = id
        self.own = own
        super(Track, self).__init__()

    def connect(self):
        response = self.make_response('/tracks/%s/download-info' % self.id)
        return response.get('result') or []

    @property
    def mp3(self):
        info = self.body
        if isinstance(info, list):
            info = info[0] if info else {}
        if not isinstance(info, dict):
            return ''
        uri = info.get('downloadInfoUrl')
        if not uri:
            return ''
        headers = dict(self.default_headers)
        if self.token:
            headers['Authorization'] = 'OAuth ' + self.token
        response = requests.get(uri, headers=headers, timeout=30)
        try:
            tree = ElementTree.fromstring(response.content)
            host = tree.find('.//host').text
            path = tree.find('.//path').text
            ts = tree.find('.//ts').text
            s = tree.find('.//s').text
        except Exception:
            return ''
        return 'https://%s/get-mp3/%s/%s%s?track-id=%s' % (
            host, s, ts, path, self.id,
        )


class Artist(AbstractYandexModel):
    def __init__(self, artist_id):
        self.artist_id = artist_id
        super(Artist, self).__init__()

    def connect(self):
        response = self.make_response('/artists/%s' % self.artist_id)
        return response.get('result', {})


def _result_list(response):
    result = response.get('result') if isinstance(response, dict) else None
    return result if isinstance(result, list) else []


def _liked(response, key):
    objects = []
    for item in _result_list(response):
        if not isinstance(item, dict):
            continue
        obj = item.get(key)
        if isinstance(obj, dict):
            objects.append(obj)
        elif item.get('id') is not None:
            objects.append(item)
    return objects


class YandexMusic(AbstractYandexModel):
    def connect(self):
        pass

    def main(self, what, **kwargs):
        blocks = {
            'new-playlists': 'new-playlists',
            'new-releases': 'new-releases',
            'chart': 'chart',
        }.get(what, what)
        response = self.make_response('/landing3', params={'blocks': blocks})
        return response.get('result', {})

    def get_albums(self, ids):
        return self.make_response('/albums', params={'album-ids': ','.join(map(str, ids))}).get('result', [])

    def get_playlists(self, ids):
        return []

    def search(self, text, search_type='all'):
        response = self.make_response('/search', params={
            'text': text,
            'type': search_type or 'all',
            'page': 0,
            'limit': 50,
        })
        return response.get('result', {})

    def account_uid(self):
        response = self.make_response('/account/status')
        account = (response.get('result') or {}).get('account') or {}
        return account.get('uid')

    def tracks(self, short_tracks):
        track_ids = []
        for item in short_tracks or []:
            if not isinstance(item, dict):
                continue
            track_id = item.get('id')
            if not track_id:
                continue
            album_id = item.get('albumId') or item.get('album_id')
            track_ids.append('%s:%s' % (track_id, album_id) if album_id else str(track_id))
        tracks = []
        for index in range(0, len(track_ids), 50):
            response = self.make_response(
                '/tracks',
                data={'track-ids': ','.join(track_ids[index:index + 50])},
                method='post',
            )
            tracks.extend(response.get('result') or [])
        return tracks

    def library(self, owner, filter_name):
        uid = self.account_uid() or owner
        if not uid:
            return {}
        if filter_name == 'tracks':
            response = self.make_response('/users/%s/likes/tracks' % uid)
            library = (response.get('result') or {}).get('library') or {}
            return {'owner': {'uid': uid}, 'tracks': self.tracks(library.get('tracks'))}
        if filter_name == 'albums':
            response = self.make_response('/users/%s/likes/albums' % uid, params={'rich': 'true'})
            return {'albums': _liked(response, 'album')}
        if filter_name == 'playlists':
            liked = self.make_response('/users/%s/likes/playlists' % uid)
            own = self.make_response('/users/%s/playlists/list' % uid)
            return {'bookmarks': _liked(liked, 'playlist'), 'playlists': _result_list(own)}
        if filter_name == 'artists':
            response = self.make_response('/users/%s/likes/artists' % uid, params={'with-timestamps': 'true'})
            return {'artists': _liked(response, 'artist')}
        return {}

    def feeds(self, owner):
        return {}
