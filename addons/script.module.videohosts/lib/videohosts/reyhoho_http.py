# -*- coding: utf-8 -*-
import requests

USER_AGENT_CHROME = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'
)
USER_AGENT_FIREFOX = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:159.0) '
    'Gecko/20100101 Firefox/159.0'
)

DEFAULT_TIMEOUT = 25


def make_session(user_agent=USER_AGENT_CHROME):
    session = requests.Session()
    session.headers.update({'User-Agent': user_agent})
    return session
