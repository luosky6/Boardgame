"""自定义 import-linter 合约：模块边界（CLAUDE.md 硬性规则 1，ADR 0002）。

规则：
1. 业务模块 = app 下除 core 以外的子包（自动发现，新增模块无需改配置）。
2. 一个业务模块只能导入其他业务模块的 `service` 包（及其子模块）。
3. app.core 不能导入 app 下 core 以外的任何东西。
app.main、app.registry 等组装入口（app 下的单个 .py 文件）不受限制。
"""

from importlinter.application import output
from importlinter.domain.contract import Contract, ContractCheck


def _top(module: str) -> str | None:
    parts = module.split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 and parts[0] == "app" else None


class ModuleBoundaryContract(Contract):
    def check(self, graph, verbose):  # type: ignore[no-untyped-def]
        packages = {
            m for m in graph.find_children("app") if graph.find_children(m) or m.endswith(".core")
        }
        business = packages - {"app.core"}
        violations: list[tuple[str, str, str]] = []

        def details(importer: str, imported: str) -> str:
            lines = graph.get_import_details(importer=importer, imported=imported)
            return ", ".join(f"line {d['line_number']}" for d in lines) or "?"

        for module in sorted(graph.modules):
            owner = _top(module)
            if owner is None:
                continue
            for imported in graph.find_modules_directly_imported_by(module):
                target = _top(imported)
                if target is None or target == owner:
                    continue
                if owner == "app.core":
                    violations.append((module, imported, "app.core 不能导入业务模块或组装入口"))
                    continue
                if owner in business and target in business:
                    service = f"{target}.service"
                    if imported != service and not imported.startswith(service + "."):
                        violations.append(
                            (module, imported, f"只能导入 {service}（{details(module, imported)}）")
                        )
        return ContractCheck(kept=not violations, metadata={"violations": violations})

    def render_broken_contract(self, check):  # type: ignore[no-untyped-def]
        for importer, imported, why in check.metadata["violations"]:
            output.print_error(f"{importer} -> {imported}：{why}")
