import { dictLabel } from '@boardgame/labels'
import { Button, Text, Textarea, View } from "@tarojs/components";
import { useDidShow } from "@tarojs/taro";
import { useCallback, useState } from "react";
import { confirm, toast, track } from "@/adapters";
import "@/components/GameBlocks/index.scss";
import { tt, useT } from "@/i18n";
import { useSession } from "@/hooks/useSession";
import { errorText } from "@/services/api";
import { yuan } from "@/services/money";
import { useRealtime } from "@/services/notices";
import { ops, type Handover, type HandoverSummary } from "@/services/ops";
import { clockText, dayText } from "@/services/timer";
import { usePageView } from "@/hooks/usePageView";
import "./index.scss";

function Summary({
  s,
  title,
  detail,
}: {
  s: HandoverSummary;
  title?: string;
  detail?: boolean;
}) {
  const { t } = useT();
  return (
    <View className='list'>
      <View className='list__head'>
        <Text>{title ?? t('系统汇总')}</Text>
      </View>
      <View className='stats' style={{ paddingBottom: "12px" }}>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('未完成工单')}</Text>
          <Text className='stats__v'>{s.tickets.length}</Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('打开的异常')}</Text>
          <Text className='stats__v'>{s.exceptions.length}</Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('没勾的检查项')}</Text>
          <Text className='stats__v'>{s.checklist.length}</Text>
        </View>
      </View>
      {detail &&
        s.tickets.map((tk) => (
          <View key={tk.id} className='kv'>
            <Text className='kv__k'>
              {t('工单')} · {tk.table_code ? `${tk.table_code} ` : ""}
              {dictLabel('ops.ticket_type', tk.type)}
            </Text>
            <Text className='kv__v'>
              {dictLabel('ops.ticket_status', tk.status)}
              {tk.assignee_name ? ` · ${tk.assignee_name}` : ""}
            </Text>
          </View>
        ))}
      {detail &&
        s.exceptions.map((e) => (
          <View key={e.id} className='kv'>
            <Text className='kv__k'>
              {t('异常')} · {e.table_code ? `${e.table_code} ` : ""}
              {dictLabel('ops.exception_type', e.type)}
            </Text>
            <Text className='kv__v'>
              {e.amount_fen != null ? yuan(e.amount_fen) : ""}
            </Text>
          </View>
        ))}
      {detail &&
        s.checklist.map((c, i) => (
          <View key={i} className='kv'>
            <Text className='kv__k'>{t('检查 · {{name}}', { name: c.template_name })}</Text>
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
  const { t } = useT();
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
  const [openId, setOpenId] = useState<string>();
  const history = list.filter((h) => h.status !== "PENDING");

  return (
    <View className={`page s12 ${pending ? "" : "page--with-bar"}`}>
      {pending ? (
        <>
          <View className='card card--bar-warn'>
            <View className='row'>
              <Text className='list__title'>
                {t('{{name}} 交班，等待接班', { name: tt(pending.from_name) })}
              </Text>
              <Text className='muted'>{clockText(pending.created_at)}</Text>
            </View>
            {pending.note && (
              <Text className='muted'>{t('交班备注：{{text}}', { text: pending.note })}</Text>
            )}
            <View className='row row--end'>
              {pending.mine ? (
                <Button
                  size='mini'
                  disabled={busy || undefined}
                  onClick={() =>
                    run(() => ops.cancelHandover(pending.id), t('已撤回'))
                  }
                >
                  {t('撤回交班')}
                </Button>
              ) : (
                <Button
                  size='mini'
                  type='primary'
                  disabled={busy || undefined}
                  onClick={async () => {
                    if (
                      await confirm(
                        t('确认接班'),
                        t('接班后 {{name}} 手上处理中的工单会转给你。', { name: tt(pending.from_name) }),
                      )
                    )
                      run(() => ops.acknowledge(pending.id), t('已接班'));
                  }}
                >
                  {t('确认接班')}
                </Button>
              )}
            </View>
          </View>
          <Summary s={pending.summary} title={t('交班时的汇总')} detail />
        </>
      ) : (
        <>
          {preview && <Summary s={preview} />}
          <Textarea
            className='s12__note'
            placeholder={t('交班备注 · 最多 200 字，不要写个人资料')}
            placeholderClass='s12__ph'
            maxlength={200}
            value={note}
            onInput={(e) => setNote(e.detail.value)}
          />
          <View className='note'>
            {t('交班后，你手上处理中的工单会转给接班人。全店同时只有一条待接班。不排班、不打卡。')}
          </View>
          <View className='bottom-bar'>
            <Button
              type='primary'
              style={{ flex: 1 }}
              disabled={busy || undefined}
              onClick={() => (
                track.track("staff_action", { action: "handover" }),
                run(() => ops.handOver(note.trim()), t('已交班，等待接班'))
              )}
            >
              {t('我要交班')}
            </Button>
          </View>
        </>
      )}
      <View className='group'>
        <Text>{t('最近 7 天')}</Text>
      </View>
      <View className='list'>
        {history.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>{t('还没有交接记录')}</Text>
          </View>
        )}
        {history.map((h) => (
          // 定稿口径：一行状态 + 转交工单数；点开再看异常、检查项和备注
          <View key={h.id} className='list__row' onClick={() => setOpenId(openId === h.id ? undefined : h.id)}>
            <View className='list__main'>
              <Text className='list__title'>
                {dayText(h.created_at).replace("-", "/")} {clockText(h.created_at)} {tt(h.from_name)}{" "}
                → {h.status === "ACKNOWLEDGED" ? tt(h.to_name) : t('（已撤回）')}
              </Text>
              <Text className='muted'>
                {h.status === "ACKNOWLEDGED" ? t('已接班') : t('已撤回')} · {t('转交工单 {{count}} 个', { count: h.summary.tickets.length })}
              </Text>
              {openId === h.id && (
                <Text className='muted'>
                  {t('异常 {{n}} · 检查项 {{m}}', { n: h.summary.exceptions.length, m: h.summary.checklist.length })}
                  {h.note ? ` · ${t('备注：{{text}}', { text: h.note })}` : ""}
                </Text>
              )}
            </View>
            <Text className='muted'>{openId === h.id ? t('收起') : '›'}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}
