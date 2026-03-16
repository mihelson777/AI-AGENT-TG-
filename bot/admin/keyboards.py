from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def get_main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="\U0001F4CA \u0421\u0442\u0430\u0442\u0443\u0441", callback_data="admin:status"),
            InlineKeyboardButton(text="\U0001F4DD \u041B\u043E\u0433\u0438", callback_data="admin:logs"),
        ],
        [
            InlineKeyboardButton(text="\U0001F4E2 \u041F\u043E\u0441\u0442", callback_data="admin:post"),
            InlineKeyboardButton(text="\u270F\uFE0F \u0427\u0435\u0440\u043D\u043E\u0432\u0438\u043A", callback_data="admin:draft"),
        ],
        [
            InlineKeyboardButton(text="\U0001F4E1 \u041A\u0430\u043D\u0430\u043B\u044B", callback_data="admin:channels"),
            InlineKeyboardButton(text="\U0001F3AF \u0426\u0435\u043B\u0438", callback_data="admin:targets"),
        ],
        [
            InlineKeyboardButton(text="\U0001F4B0 \u0420\u0435\u043A\u043B\u0430\u043C\u0430", callback_data="admin:ads"),
            InlineKeyboardButton(text="\u23F0 \u0420\u0430\u0441\u043F\u0438\u0441\u0430\u043D\u0438\u0435", callback_data="admin:schedule"),
        ],
        [
            InlineKeyboardButton(text="\u23F8 \u041F\u0430\u0443\u0437\u0430 \u0432\u0441\u0435\u0445", callback_data="admin:pause_all"),
            InlineKeyboardButton(text="\u25B6\uFE0F \u0412\u043E\u0437\u043E\u0431\u043D\u043E\u0432\u0438\u0442\u044C", callback_data="admin:resume_all"),
        ],
    ])


def get_agents_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="\u23F8 Content Creator", callback_data="agent:pause:content_creator"),
            InlineKeyboardButton(text="\u25B6 Content Creator", callback_data="agent:resume:content_creator"),
        ],
        [
            InlineKeyboardButton(text="\u23F8 Commenter", callback_data="agent:pause:commenter"),
            InlineKeyboardButton(text="\u25B6 Commenter", callback_data="agent:resume:commenter"),
        ],
        [
            InlineKeyboardButton(text="\u23F8 Ad Hunter", callback_data="agent:pause:ad_hunter"),
            InlineKeyboardButton(text="\u25B6 Ad Hunter", callback_data="agent:resume:ad_hunter"),
        ],
        [InlineKeyboardButton(text="\u2B05 \u041D\u0430\u0437\u0430\u0434", callback_data="admin:menu")],
    ])
