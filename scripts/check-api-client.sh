#!/usr/bin/env bash
# S1-AC-08：后端接口改了但没有重新生成 api-client 时失败；S28c：字典默认值同理。
set -euo pipefail
cd "$(dirname "$0")/.."
make api >/dev/null
if ! git diff --exit-code -- packages/api-client/openapi.json packages/api-client/src/schema.d.ts packages/labels/src/defaults.gen.ts; then
  echo "packages/api-client 或 packages/labels/src/defaults.gen.ts 不是最新的：请执行 make api 并提交生成结果" >&2
  exit 1
fi
echo "api-client 是最新的"
