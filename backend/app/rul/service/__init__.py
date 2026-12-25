"""RUL 对外公开的接口：只给门店助手（AGT，S27a）用。其他模块只能从这里导入。"""

from app.rul.schemas import (
    BasicOut,
    BasicQueryIn,
    BasicSettings,
    BookChoice,
    BuildExpansion,
    LessonAt,
    Level,
    RuleAskIn,
    RuleGames,
    RuleMessageOut,
    RuleUploadIn,
    RulSettings,
    SourceKind,
    Topic,
)
from app.rul.service.answer import wants_teaching
from app.rul.service.ask import ask as ask_rules
from app.rul.service.basic import get_basic_settings
from app.rul.service.basic import query as basic_query
from app.rul.service.budget import BudgetExceeded, CostLedger, set_ledger
from app.rul.service.build import BuildStop, book_choice, pick_book, start_lesson, start_test
from app.rul.service.build import inspect as inspect_pdf
from app.rul.service.build import run as run_build
from app.rul.service.build import start as start_build
from app.rul.service.intent import Intent, parse, topics_in
from app.rul.service.kb import edition_name, list_games
from app.rul.service.library import name_of as kb_name
from app.rul.service.prefill import run as prefill_common
from app.rul.service.settings import get_settings as get_rul_settings
from app.rul.service.sources import add_file as add_source_file
from app.rul.service.sources import (
    blocked_site,
    clean_url,
    gone_links,
    list_sources,
    saved_files,
    site_of,
)
from app.rul.service.texts import redact

__all__ = [
    "wants_teaching",
    "edition_name",
    "redact",
    "Topic",
    "BookChoice",
    "BuildExpansion",
    "book_choice",
    "pick_book",
    "BasicSettings",
    "get_basic_settings",
    "BasicOut",
    "BasicQueryIn",
    "BudgetExceeded",
    "BuildStop",
    "RuleUploadIn",
    "add_source_file",
    "inspect_pdf",
    "kb_name",
    "prefill_common",
    "run_build",
    "saved_files",
    "start_build",
    "start_lesson",
    "start_test",
    "CostLedger",
    "Intent",
    "LessonAt",
    "Level",
    "RuleAskIn",
    "RuleGames",
    "RuleMessageOut",
    "RulSettings",
    "SourceKind",
    "ask_rules",
    "basic_query",
    "get_rul_settings",
    "blocked_site",
    "clean_url",
    "gone_links",
    "list_games",
    "list_sources",
    "site_of",
    "parse",
    "set_ledger",
    "topics_in",
]
