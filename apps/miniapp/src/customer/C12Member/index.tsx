import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, toast, track } from '@/adapters'
import { useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { mbr, type MemberPanel, type Product, type WalletSettings } from '@/services/mbr'
import { benefitText, pctText } from '@/services/memberText'
import { yuan } from '@/services/money'
import { txn, type Order } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'

/**
 * C-12 会员中心（S5b spec §4.3）：会员产品与购买、储值充值档位、学生资格状态。
 * 下单后跳 C-07 支付；付清后由后端开通会员卡 / 储值入账。
 */
export default function C12Member() {
  usePageView('C-12')
  const { t } = useT()
  const { session } = useSession()
  const [products, setProducts] = useState<Product[]>()
  const [settings, setSettings] = useState<WalletSettings>()
  const [me, setMe] = useState<MemberPanel>()
  const [busy, setBusy] = useState('')

  const load = async () => {
    try {
      const [p, s, m] = await Promise.all([mbr.products(), mbr.walletSettings(), mbr.me()])
      setProducts(p)
      setSettings(s)
      setMe(m)
      track.track('membership_view', { products: p.length })
      if (s.tiers?.length) track.track('topup_view', { tiers: s.tiers.length })
    } catch (e) {
      toast(errorText(e))
    }
  }
  useDidShow(() => {
    if (session) load()
  })
  useEffect(() => {
    if (session) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  const go = async (key: string, fn: () => Promise<Order>) => {
    setBusy(key)
    try {
      const order = await fn()
      if (order.status === 'PAID') {
        toast(t('已开通'))
        await load()
      } else nav.to(`${ROUTES.customer.C07Pay}?code=${order.pay_code}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy('')
    }
  }

  const buy = async (p: Product) => {
    if (!(await confirm(t('购买{{name}}', { name: p.name }), `${yuan(p.price_fen)}\n${benefitText(p.benefit)}`))) return
    await go(p.id, () => txn.membershipOrder(p.id))
  }

  if (!products || !settings || !me) return <View className='page muted'>{t('加载中…')}</View>
  const student = me.student
  const tiers = settings.tiers ?? []
  const discount = settings.pay_discount_pct ?? 100
  return (
    <View className='page'>

      <View className='card'>
        <View className='row'>
          <Text className='card__title'>{t('储值余额 {{amount}}', { amount: yuan(me.wallet.total_fen) })}</Text>
          <Text className='muted' onClick={() => nav.to(ROUTES.customer.C11Me)}>
            {t('我的会员卡 ›')}
          </Text>
        </View>
        {discount < 100 && (
          <View className='muted'>
            <Text>{t('用储值支付时长费享 {{pct}}', { pct: pctText(discount) })}</Text>
          </View>
        )}
        {tiers.length === 0 && (
          <View className='muted'>
            <Text>{t('暂未开放充值')}</Text>
          </View>
        )}
        <View className='actions'>
          {tiers.map((tier) => (
            <Button
              key={tier.amount_fen}
              size='mini'
              loading={busy === `t${tier.amount_fen}` || undefined}
              onClick={() => go(`t${tier.amount_fen}`, () => txn.topupOrder(tier.amount_fen))}
            >
              {tier.bonus_fen
                ? t('充 {{amount}} 送 {{bonus}}', { amount: yuan(tier.amount_fen), bonus: yuan(tier.bonus_fen) })
                : t('充 {{amount}}', { amount: yuan(tier.amount_fen) })}
            </Button>
          ))}
        </View>
      </View>

      {products.length === 0 && <View className='card muted'>{t('暂无会员产品')}</View>}
      {products.map((p) => {
        const locked = p.benefit.requires_student && !student.valid
        return (
          <View key={p.id} className='card'>
            <View className='row'>
              <Text className='card__title'>{p.name}</Text>
              <Text className='card__title'>{yuan(p.price_fen)}</Text>
            </View>
            <View className='muted'>
              <Text>{benefitText(p.benefit)}</Text>
            </View>
            {p.description && (
              <View>
                <Text>{p.description}</Text>
              </View>
            )}
            <View>
              {locked ? (
                <Text className='error'>{t('需要先到店请店员核验学生证')}</Text>
              ) : (
                <Button type='primary' size='mini' loading={busy === p.id || undefined} onClick={() => buy(p)}>
                  {t('购买')}
                </Button>
              )}
            </View>
          </View>
        )
      })}

      <View className='card'>
        <View className='card__title'>
          <Text>{t('学生资格')}</Text>
        </View>
        <Text className='muted'>
          {student.valid
            ? t('已核验，有效至 {{date}}', { date: student.valid_to })
            : student.valid_to
              ? t('已于 {{date}} 过期，请到店重新核验', { date: student.valid_to })
              : t('未核验。到店出示学生证，店员核验后即可购买学生卡。')}
        </Text>
      </View>
    </View>
  )
}
