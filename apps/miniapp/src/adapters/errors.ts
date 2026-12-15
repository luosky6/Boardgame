import { t } from '@boardgame/i18n'

export class NotImplementedError extends Error {
  constructor(capability: string) {
    super(t('适配层 {{capability}} 的 weapp 实现还没有完成', { capability }))
    this.name = 'NotImplementedError'
  }
}
