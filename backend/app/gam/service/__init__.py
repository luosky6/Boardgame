"""GAM 对外公开的接口。其他模块只能从这里导入（docs/architecture/modules.md）。"""

from app.gam.service.catalog import (
    available_counts,
    create_edition,
    create_relation,
    create_term,
    create_title,
    delete_relation,
    get_title,
    list_terms,
    search_titles,
    update_edition,
    update_term,
    update_title,
)
from app.gam.service.copies import (
    change_status,
    create_copies,
    get_copy,
    issue_tag,
    list_copies,
    resolve_asset_tag,
    revoke_tag,
    update_copy,
)
from app.gam.service.importer import preview, run_import, template
from app.gam.service.placements import (
    list_placements,
    my_placements,
    place,
    reshelve,
    to_reshelve_count,
)
from app.gam.service.upkeep import add_record, set_manifest, update_record

__all__ = [
    "add_record",
    "list_placements",
    "my_placements",
    "place",
    "reshelve",
    "set_manifest",
    "to_reshelve_count",
    "update_record",
    "available_counts",
    "change_status",
    "create_copies",
    "create_edition",
    "create_relation",
    "create_term",
    "create_title",
    "delete_relation",
    "get_copy",
    "get_title",
    "issue_tag",
    "list_copies",
    "list_terms",
    "preview",
    "resolve_asset_tag",
    "revoke_tag",
    "run_import",
    "search_titles",
    "template",
    "update_copy",
    "update_edition",
    "update_term",
    "update_title",
]
