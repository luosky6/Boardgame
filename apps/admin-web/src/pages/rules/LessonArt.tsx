/** 讲解的图片素材（S31 §4a，RUL-04）：从说明书抠出的图标、牌面、配件，同名的词自动换成图片 */
import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Button, Input, MessagePlugin, Popconfirm, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { Empty, Section } from '../../components/Detail'
import { useT } from '../../i18n'
import type { Art } from './LessonText'
import { useWrite } from '../common'

const MAX = 120_000

export function useArt(id: string) {
  const { data } = useQuery({ queryKey: ['rul-art', id], queryFn: () => unwrap(api.GET('/api/v1/rul/kbs/{kb_id}/art', { params: { path: { kb_id: id } } })) })
  const art: Art = Object.fromEntries((data ?? []).map((x) => [x.name, x.src]))
  return { list: data ?? [], art }
}

const read = (f: File) =>
  new Promise<string>((ok, fail) => {
    const r = new FileReader()
    r.onload = () => ok(String(r.result))
    r.onerror = () => fail(r.error)
    r.readAsDataURL(f)
  })

export default function LessonArt({ id, can }: { id: string; can: boolean }) {
  const { t } = useT()
  const { list } = useArt(id)
  const input = useRef<HTMLInputElement>(null)
  const [name, setName] = useState('')
  const at = { path: { kb_id: id } }
  const key = [['rul-art', id]]
  const put = useWrite((data_url: string) => unwrap(api.PUT('/api/v1/rul/kbs/{kb_id}/art', { params: at, body: { name: name.trim(), data_url } })), key, t('素材已保存'))
  const drop = useWrite((x: string) => unwrap(api.DELETE('/api/v1/rul/kbs/{kb_id}/art', { params: { ...at, query: { name: x } } })), key, t('已删除'))
  const pick = async (f?: File) => {
    if (!f) return
    if (!/^image\/(png|webp)$/.test(f.type) || f.size > MAX) return void MessagePlugin.error(t('只支持 120KB 以内的 PNG、WebP 图片'))
    put.mutate(await read(f), { onSuccess: () => setName('') })
  }
  return (
    <Section title={t('图片素材')}>
      <Typography.Text theme='secondary'>{t('讲解里写到同名的牌、配件或 {名称} 时换成图片。请用抠好的透明底图片，不要整块截图；牌背的名称是“背面”。所有版本的规则库共用。')}</Typography.Text>
      {list.length === 0 && <Empty>{t('还没有图片素材，讲解里显示文字')}</Empty>}
      <div className='kb-arts'>
        {list.map((x) => (
          <div key={x.name} className='kb-art'>
            <img src={x.src} alt={x.name} />
            <span>{x.name}</span>
            {can && (
              <Popconfirm content={t('删除后讲解里显示文字，确定删除？')} onConfirm={() => drop.mutate(x.name)}>
                <Button size='small' variant='text' theme='danger'>
                  {t('删除')}
                </Button>
              </Popconfirm>
            )}
          </div>
        ))}
      </div>
      {can && (
        <div className='kb-row'>
          <Input value={name} maxlength={12} placeholder={t('素材名称，和讲解里写的一样')} onChange={setName} />
          <Button variant='outline' disabled={!name.trim()} loading={put.isPending} onClick={() => input.current?.click()}>
            {t('选择图片')}
          </Button>
          <input
            ref={input}
            type='file'
            hidden
            accept='image/png,image/webp'
            onChange={(e) => {
              void pick(e.target.files?.[0])
              e.target.value = ''
            }}
          />
        </div>
      )}
    </Section>
  )
}
