import { ACCENTS, type Accent } from '@boardgame/design-tokens'
import { useAccent } from '../accent'
import { api, unwrap } from '../api'
import { N_, useT } from '../i18n'
import { useWrite } from '../pages/common'

const NAMES: Record<Accent, string> = {
  indigo: N_('靛蓝'),
  blue: N_('湖蓝'),
  cyan: N_('青色'),
  violet: N_('紫色'),
  magenta: N_('玫红'),
  graphite: N_('石墨')
}

/** 门店页里的强调色设置（S25）：点一下即保存，三端共用。 */
export function AccentField() {
  const { t } = useT()
  const current = useAccent()
  const save = useWrite((accent: Accent) => unwrap(api.PUT('/api/v1/str/store/accent', { body: { accent } })), [['store']], t('强调色已更新'))
  return (
    <div className='accent-field'>
      <div className='logo-field__title'>{t('强调色')}</div>
      <div className='logo-field__hint'>{t('用于按钮、选中项和链接，后台与小程序共用。桌位状态、成功和提醒的颜色保持不变。')}</div>
      <div className='accent-field__list' role='radiogroup' aria-label={t('强调色')}>
        {(Object.keys(ACCENTS) as Accent[]).map((a) => (
          <button
            key={a}
            type='button'
            role='radio'
            aria-checked={a === current}
            disabled={save.isPending}
            className={`accent-field__item${a === current ? ' accent-field__item--on' : ''}`}
            onClick={() => a !== current && save.mutate(a)}
          >
            <span className='accent-field__dot' style={{ background: ACCENTS[a].brand }} />
            {t(NAMES[a])}
          </button>
        ))}
      </div>
    </div>
  )
}
