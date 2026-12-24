"""批量导入的列名：标准列（中文，库里和规则都按它）及其中文 / 英文 / 日文别名。

匹配时把表头统一成「NFKC、小写、去掉空格 / 下划线 / 连字符 / 点」再比，所以
`Players Min`、`players_min`、`playersmin` 是同一列；同一文件里各列语言可以混用。
每种语言的第一个别名是该语言的标准名（模板和"缺少列"提示用它）。
"""

import unicodedata

LANGS = ("zh", "en", "ja")

# 标准列 -> {语言: [别名...]}；顺序即模板列顺序
ALIASES: dict[str, dict[str, list[str]]] = {
    "作品名": {
        "zh": ["作品名", "作品名称", "游戏名"],
        "en": ["title", "title name", "game", "game name", "name"],
        "ja": ["タイトル名", "タイトル", "ゲーム名"],
    },
    "所属基础作品": {
        "zh": ["所属基础作品", "基础作品"],
        "en": ["base game", "base title", "parent game", "base"],
        "ja": ["基本ゲーム", "所属する基本ゲーム", "基本タイトル"],
    },
    "作品编号": {
        "zh": ["作品编号"],
        "en": ["title code", "game code", "title id"],
        "ja": ["タイトルコード", "タイトル番号"],
    },
    "版本名": {
        "zh": ["版本名", "版本名称"],
        "en": ["edition", "edition name"],
        "ja": ["版名", "版", "エディション名", "エディション"],
    },
    "语言": {
        "zh": ["语言"],
        "en": ["language", "lang"],
        "ja": ["言語"],
    },
    "出版社": {
        "zh": ["出版社"],
        "en": ["publisher"],
        "ja": ["出版社", "パブリッシャー"],
    },
    "版本编号": {
        "zh": ["版本编号"],
        "en": ["edition code", "edition id"],
        "ja": ["版コード", "版番号"],
    },
    "库存编号": {
        "zh": ["库存编号"],
        "en": ["copy code", "copy id", "asset code"],
        "ja": ["在庫コード", "在庫番号"],
    },
    "盒序号": {
        "zh": ["盒序号"],
        "en": ["box no", "box number", "box", "copy no", "copy number"],
        "ja": ["箱番号", "箱の番号"],
    },
    "人数下限": {
        "zh": ["人数下限", "最少人数"],
        "en": ["min players", "players min", "minimum players", "min"],
        "ja": ["最少人数", "人数下限"],
    },
    "人数上限": {
        "zh": ["人数上限", "最多人数"],
        "en": ["max players", "players max", "maximum players", "max"],
        "ja": ["最大人数", "人数上限"],
    },
    "最佳人数": {
        "zh": ["最佳人数", "推荐人数"],
        "en": ["best players", "best with", "recommended players"],
        "ja": ["ベスト人数", "おすすめ人数"],
    },
    "不支持人数": {
        "zh": ["不支持人数"],
        "en": ["unsupported players"],
        "ja": ["対応しない人数"],
    },
    "时长": {
        "zh": ["时长"],
        "en": ["duration", "play time", "playing time", "duration min", "minutes"],
        "ja": ["プレイ時間", "所要時間", "時間"],
    },
    "难度": {
        "zh": ["难度"],
        "en": ["difficulty", "weight", "complexity"],
        "ja": ["難易度"],
    },
    "机制": {
        "zh": ["机制"],
        "en": ["mechanics", "mechanic"],
        "ja": ["メカニクス"],
    },
    "推荐标签": {
        "zh": ["推荐标签", "标签"],
        "en": ["recommended tags", "tags", "staff tags", "tag"],
        "ja": ["おすすめタグ", "推奨タグ", "タグ"],
    },
    "归属货架层": {
        "zh": ["归属货架层"],
        "en": ["shelf level", "home shelf level", "shelf", "shelf code"],
        "ja": ["所属の棚段", "棚段", "棚"],
    },
    "备注": {
        "zh": ["备注"],
        "en": ["note", "notes", "remark", "remarks"],
        "ja": ["備考", "メモ"],
    },
    "别名": {
        "zh": ["别名"],
        "en": ["aliases", "alias", "alt names"],
        "ja": ["別名"],
    },
    "封面图链接": {
        "zh": ["封面图链接", "封面链接"],
        "en": ["cover url", "cover image url", "cover image link", "cover link", "cover"],
        "ja": ["カバー画像URL", "カバー画像リンク", "カバーURL"],
    },
    "规则简介": {
        "zh": ["规则简介"],
        "en": ["rules summary", "rules", "rule summary", "summary"],
        "ja": ["ルール紹介", "ルール概要", "ルール"],
    },
}

COLUMNS = list(ALIASES)


def norm(header: str) -> str:
    s = unicodedata.normalize("NFKC", header).lower()
    for ch in " \t　_-.":
        s = s.replace(ch, "")
    return s


def display_name(std: str, lang: str) -> str:
    """某语言下的标准名：模板表头、缺列提示用。"""
    return ALIASES[std][lang][0]


# 规范化后的表头 -> (标准列, 别名语言)；同一个别名不能指向两列
_LOOKUP: dict[str, tuple[str, str]] = {}
for _std, _by_lang in ALIASES.items():
    for _lang in LANGS:
        for _alias in _by_lang[_lang]:
            _key = norm(_alias)
            _hit = _LOOKUP.get(_key)
            assert _hit is None or _hit[0] == _std, f"导入列别名冲突：{_alias}"
            _LOOKUP.setdefault(_key, (_std, _lang))


def lookup(header: str) -> tuple[str, str] | None:
    return _LOOKUP.get(norm(header))


def langs_of(header: str) -> list[str]:
    """表头文字在哪些语言的别名里出现（如「出版社」中日文相同，两种都算）。"""
    key = norm(header)
    return [
        lang
        for lang in LANGS
        if any(norm(a) == key for by_lang in ALIASES.values() for a in by_lang[lang])
    ]
