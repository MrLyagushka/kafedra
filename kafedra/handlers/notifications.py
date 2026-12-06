"""Уведомления: отметка прочитанным."""


def mark_read(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if b.get("all"):
        c.execute("UPDATE notifications SET read=1 WHERE user_id=?", (user["id"],))
    else:
        c.execute("UPDATE notifications SET read=1 WHERE id=? AND user_id=?",
                  (b.get("id"), user["id"]))
    return {"ok": True}
