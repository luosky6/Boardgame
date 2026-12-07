import { Button, Input, Text, View } from "@tarojs/components";
import { useDidShow } from "@tarojs/taro";
import { useCallback, useState } from "react";
import { confirm, nav, toast, track } from "@/adapters";
import "@/components/GameBlocks/index.scss";
import { useSession } from "@/hooks/useSession";
import { ROUTES } from "@/routes";
import { errorText } from "@/services/api";
import { yuan } from "@/services/money";
import { useRealtime } from "@/services/notices";
import {
  EXCEPTION_TEXT,
  TICKET_STATUS,
  TICKET_TEXT,
  ops,
  type Handover,
  type HandoverSummary,
} from "@/services/ops";
import { clockText, dayText } from "@/services/timer";
import { usePageView } from "@/hooks/usePageView";
import MessageBell from '@/components/MessageBell'

function Summary({
  s,
  title,
  detail,
}: {
  s: HandoverSummary;
  title?: string;
  detail?: boolean;
}) {
  return (
    <View className='list'>
      <View className='list__head'>
        <Text>{title ?? "系统汇总"}</Text>
      </View>
      <View className='stats' style={{ paddingBottom: "12px" }}>
        <View className='stats__cell'>
          <Text className='stats__k'>未完成工单</Text>
          <Text className='stats__v'>{s.tickets.length}</Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>打开的异常</Text>
          <Text className='stats__v'>{s.exceptions.length}</Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>没勾的检查项</Text>
          <Text className='stats__v'>{s.checklist.length}</Text>
        </View>
      </View>
      {detail &&
        s.tickets.map((t) => (
          <View key={t.id} className='kv'>
            <Text className='kv__k'>
              工单 · {t.table_code ? `${t.table_code} ` : ""}
              {TICKET_TEXT[t.type]}
            </Text>
            <Text className='kv__v'>
              {TICKET_STATUS[t.status]}
              {t.assignee_name ? ` · ${t.assignee_name}` : ""}
            </Text>
          </View>
        ))}
      {detail &&
        s.exceptions.map((e) => (
          <View key={e.id} className='kv'>
            <Text className='kv__k'>
              异常 · {e.table_code ? `${e.table_code} ` : ""}
              {EXCEPTION_TEXT[e.type]}
            </Text>
            <Text className='kv__v'>
              {e.amount_fen != null ? yuan(e.amount_fen) : ""}
            </Text>
          </View>
        ))}
      {detail &&
        s.checklist.map((c, i) => (
          <View key={i} className='kv'>
            <Text className='kv__k'>检查 · {c.template_name}</Text>
            <Text className='kv__v'>{c.text}</Text>
          </View>
        ))}
    </View>
  );
}

/**
 * S-12 交接班（S8b spec §4）：不排班、不打卡。交班人看系统汇总、写备注后交班；
 * 另一位店员确认接班，交班人手上处理中的工单转给接班人。全店同时只有一条待接班。
 */
export default function S12Handover() {
  usePageView("S-12");
  useSession({ staff: true });
  const [list, setList] = useState<Handover[]>([]);
  const [preview, setPreview] = useState<HandoverSummary>();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [l, p] = await Promise.all([
        ops.handovers(),
        ops.handoverPreview(),
      ]);
      setList(l);
      setPreview(p);
    } catch (e) {
      toast(errorText(e));
    }
  }, []);
  useDidShow(load);
  useRealtime(["handover", "tickets", "exceptions"], load);

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await fn();
      toast(done);
      setNote("");
      await load();
    } catch (e) {
      toast(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const pending = list.find((h) => h.status === "PENDING");
  const history = list.filter((h) => h.status !== "PENDING");

  return (
    <View className={`page ${pending ? "" : "page--with-bar"}`}>
      <MessageBell />
      <Text className='page__title'>交接班</Text>
      {pending ? (
        <>
          <View className='card card--bar-warn'>
            <View className='row'>
              <Text className='list__title'>
                {pending.from_name} 交班，等待接班
              </Text>
              <Text className='muted'>{clockText(pending.created_at)}</Text>
            </View>
            {pending.note && (
              <Text className='muted'>交班备注：{pending.note}</Text>
            )}
            <View className='row row--end'>
              {pending.mine ? (
                <Button
                  size='mini'
                  disabled={busy || undefined}
                  onClick={() =>
                    run(() => ops.cancelHandover(pending.id), "已撤回")
                  }
                >
                  撤回交班
                </Button>
              ) : (
                <Button
                  size='mini'
                  type='primary'
                  disabled={busy || undefined}
                  onClick={async () => {
                    if (
                      await confirm(
                        "确认接班",
                        `接班后 ${pending.from_name} 手上处理中的工单会转给你。`,
                      )
                    )
                      run(() => ops.acknowledge(pending.id), "已接班");
                  }}
                >
                  确认接班
                </Button>
              )}
            </View>
          </View>
          <Summary s={pending.summary} title='交班时的汇总' detail />
        </>
      ) : (
        <>
          {preview && <Summary s={preview} />}
          <View className='card'>
            <Input
              className='field'
              placeholder='交班备注（最多 200 字，不要写个人资料）'
              maxlength={200}
              value={note}
              onInput={(e) => setNote(e.detail.value)}
            />
          </View>
          <View className='note'>
            交班后，你手上处理中的工单会转给接班人。全店同时只有一条待接班。不排班、不打卡。
          </View>
          <View className='bottom-bar'>
            <Button
              type='primary'
              style={{ flex: 1 }}
              disabled={busy || undefined}
              onClick={() => (
                track.track("staff_action", { action: "handover" }),
                run(() => ops.handOver(note.trim()), "已交班，等待接班")
              )}
            >
              交班
            </Button>
          </View>
        </>
      )}
      <View className='group'>
        <Text>最近 7 天</Text>
      </View>
      <View className='list'>
        {history.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>还没有交接记录</Text>
          </View>
        )}
        {history.map((h) => (
          <View key={h.id} className='list__row'>
            <View className='list__main'>
              <Text className='list__title'>
                {dayText(h.created_at)} {clockText(h.created_at)} {h.from_name}{" "}
                → {h.status === "ACKNOWLEDGED" ? h.to_name : "（已撤回）"}
              </Text>
              <Text className='muted'>
                交班时：工单 {h.summary.tickets.length} · 异常{" "}
                {h.summary.exceptions.length} · 检查项{" "}
                {h.summary.checklist.length}
                {h.note ? ` · 备注：${h.note}` : ""}
              </Text>
            </View>
          </View>
        ))}
      </View>
      <Text
        className='btn btn--ghost'
        onClick={() => nav.backOr(ROUTES.staff.S09More)}
      >
        返回
      </Text>
    </View>
  );
}
