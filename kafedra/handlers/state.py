"""GET /api/state — полное состояние для авторизованного пользователя."""
from ..state import state


def get_state(ctx):
    user = ctx.auth()
    return state(ctx.c, user)
