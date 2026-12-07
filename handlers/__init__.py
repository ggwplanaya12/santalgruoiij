from aiogram import Router

from . import create_game, draw, fallback, game_menu, join_game, start


def get_root_router() -> Router:
    root = Router(name="root")
    root.include_router(start.router)
    root.include_router(create_game.router)
    root.include_router(join_game.router)
    root.include_router(draw.router)
    root.include_router(game_menu.router)
    root.include_router(fallback.router)
    return root
