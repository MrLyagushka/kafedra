"""Контекст запроса, передаваемый обработчикам."""
from . import auth


class Ctx:
    __slots__ = ("c", "body", "params", "query", "headers")

    def __init__(self, c, body=None, params=None, query=None, headers=None):
        self.c = c
        self.body = body if body is not None else {}
        self.params = params or {}
        self.query = query or {}
        self.headers = headers if headers is not None else {}

    def auth(self, token_override=None):
        return auth.authenticate(self.c, self.headers, token_override)
