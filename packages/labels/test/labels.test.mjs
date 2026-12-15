import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import * as L from '../src/index.ts'

// 后端导出的 OpenAPI（make api 生成）：有枚举的组，键必须和后端枚举完全一致
const schemas = JSON.parse(readFileSync(new URL('../../api-client/openapi.json', import.meta.url))).components.schemas

function enumOf(schema, prop) {
  const p = schemas[schema]?.properties?.[prop]
  assert.ok(p, `OpenAPI 里没有 ${schema}.${prop}`)
  const found = [p, ...(p.anyOf ?? [])].find((c) => c.enum)
  assert.ok(found, `${schema}.${prop} 不是枚举`)
  return found.enum
}

const BY_ENUM = [
  ['RENTAL_STATUS', 'RentalOut', 'status'],
  ['COMPONENT_CONDITION', 'RentalOut', 'condition'],
  ['COMPONENT_CONDITION', 'InspectionOut', 'result'],
  ['INSPECT_REASON', 'InspectionOut', 'reason'],
  ['RSV_STATUS', 'ReservationOut', 'status'],
  ['PARTY_STATUS', 'PartyOut', 'status'],
  ['PARTY_EXPERIENCE', 'PartyOut', 'experience'],
  ['TICKET_TYPE', 'ServiceTicketOut', 'type'],
  ['TICKET_STATUS', 'ServiceTicketOut', 'status'],
  ['EXCEPTION_TYPE', 'ExceptionOut', 'type'],
  ['CHECKLIST_KIND', 'ChecklistTemplateOut', 'kind'],
  ['UNMET_KIND', 'UnmetIn', 'kind'],
  ['ARRIVAL', 'TitleDetail', 'arrival_status'],
  ['MEMBER_STAGE', 'ProfileRow', 'stage'],
  ['MEMBER_SEGMENT', 'ProfileRow', 'segment'],
  ['MEMBER_FILTER', 'AutomationRuleOut', 'member_filter']
]

for (const [name, schema, prop] of BY_ENUM) {
  test(`${name} 覆盖 ${schema}.${prop} 的全部取值，且没有多余的`, () => {
    assert.deepEqual(Object.keys(L[name]).sort(), [...enumOf(schema, prop)].sort())
  })
}

test('线下收款和对账的渠道都有中文名', () => {
  for (const c of [...enumOf('OfflinePaymentIn', 'channel'), ...enumOf('ReconIn', 'channel')]) {
    assert.ok(L.PAY_CHANNEL[c], c)
  }
})

test('订单状态、来源与后端常量一致（backend/app/txn/models.py）', () => {
  const src = readFileSync(new URL('../../../backend/app/txn/models.py', import.meta.url), 'utf8')
  const tuple = (name) => {
    const body = src.match(new RegExp(`^${name} = \\(([^)]*)\\)`, 'm'))[1]
    return body
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
      .map((ident) => src.match(new RegExp(`^${ident} = "([A-Z_]+)"`, 'm'))[1])
  }
  assert.deepEqual(Object.keys(L.ORDER_STATUS).sort(), tuple('ORDER_STATUSES').sort())
  assert.deepEqual(Object.keys(L.ORDER_SOURCE).sort(), tuple('ORDER_SOURCES').sort())
  assert.deepEqual(Object.keys(L.PAY_CHANNEL).sort(), tuple('CHANNELS').sort())
})

test('label：已登记的取中文，没登记的原样，空值为空串', () => {
  assert.equal(L.label(L.ORDER_STATUS, 'OUTSTANDING'), '欠款')
  assert.equal(L.label(L.ORDER_STATUS, 'NEW_STATE'), 'NEW_STATE')
  assert.equal(L.label(L.ORDER_STATUS, null), '')
})
