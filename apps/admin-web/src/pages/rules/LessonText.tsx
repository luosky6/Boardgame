import { lessonBlocks, type LessonLine } from '@boardgame/labels'

const words = (x: LessonLine) => (
  <>
    {x.name && <b>{x.name}　</b>}
    {x.text}
  </>
)

/** 讲解正文，和小程序用同一套排版规则（S31） */
export default function LessonText({ text }: { text: string }) {
  return (
    <div className='kb-lesson'>
      {lessonBlocks(text).map((b, i) => {
        if (b.type === 'steps' || b.type === 'points') {
          const rows = b.items.map((x, n) => <li key={n}>{words(x)}</li>)
          return b.type === 'steps' ? (
            <ol key={i} start={b.start}>
              {rows}
            </ol>
          ) : (
            <ul key={i}>{rows}</ul>
          )
        }
        if (b.type === 'note')
          return (
            <div key={i} className='kb-lesson__note'>
              {b.text}
            </div>
          )
        if (b.type === 'table')
          return (
            <table key={i}>
              <tbody>
                {b.rows.map((r, n) => (
                  <tr key={n}>{r.map((c, k) => (n ? <td key={k}>{c}</td> : <th key={k}>{c}</th>))}</tr>
                ))}
              </tbody>
            </table>
          )
        if (b.type === 'grid')
          return (
            <div key={i} className='kb-lesson__grid'>
              {b.rows.map((r, n) => (
                <div key={n}>
                  {r.map((c, k) => (
                    <span key={k} className={`kb-cell kb-cell--${c.tone}`}>
                      {c.text}
                    </span>
                  ))}
                </div>
              ))}
            </div>
          )
        return <div key={i}>{b.text}</div>
      })}
    </div>
  )
}
