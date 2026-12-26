import { ART_BACK, lessonBlocks, lessonParts, type LessonLine, type LessonScene } from '@boardgame/labels'

/** 图片素材：名称 → data URL */
export type Art = Record<string, string>
const NONE: Art = {}

const rich = (text: string, art: Art) => lessonParts(text).map((p, i) => (p.icon && art[p.text] ? [<img key={i} className='kb-icon' src={art[p.text]} alt='' />, p.text] : p.text))

function Piece({ it, grid, art }: { it: LessonScene['items'][number]; grid?: boolean; art: Art }) {
  const pic = art[it.down ? ART_BACK : it.text]
  return (
    <span className={`kb-piece ${grid ? `kb-cell--${it.tone}` : ''} ${it.hot ? 'kb-piece--hot' : ''} ${it.down ? 'kb-piece--down' : ''}`}>
      {pic && <img src={pic} alt={it.text} />}
      {it.down ? `[${it.text}]` : it.text}
      {it.badge && <i>{art[it.badge] ? <img src={art[it.badge]} alt={it.badge} /> : it.badge}</i>}
    </span>
  )
}

/** 大图：按坐标把东西摆上去，圈照画，不拉近镜头 */
function BoardPic({ board, art }: { board: NonNullable<LessonScene['board']>; art: Art }) {
  return (
    <div className='kb-board'>
      {art[board.base] ? <img className='kb-board__base' src={art[board.base]} alt={board.base} /> : <div className='kb-board__none'>{board.base}</div>}
      {board.spots.map((p, i) => {
        const pic = art[p.down ? ART_BACK : p.text]
        const at = { left: `${p.x}%`, top: `${p.y}%` }
        return pic ? (
          <img key={i} className={`kb-board__spot ${p.hot ? 'kb-board__spot--hot' : ''}`} style={{ ...at, width: `${p.size}%` }} src={pic} alt={p.text} title={p.text} />
        ) : (
          <span key={i} className='kb-board__spot kb-board__tag' style={at}>
            {p.text}
          </span>
        )
      })}
      {board.rings.map((c, i) => (
        <i key={i} className='kb-board__ring' style={{ left: `${c.x}%`, top: `${c.y}%`, width: `${c.size}%` }} />
      ))}
    </div>
  )
}

/** 动画的一个画面。后台不播放，按顺序全部列出，方便核对 */
function Frame({ x, art }: { x: LessonScene; art: Art }) {
  return (
    <div className='kb-frame'>
      {x.board ? (
        <BoardPic board={x.board} art={art} />
      ) : x.zones ? (
        x.zones.flat().map((z) => (
          <div key={z.name} className='kb-frame__zone'>
            <small>{z.name}</small>
            <div className='kb-frame__row'>{z.items.length ? z.items.map((it, i) => <Piece key={i} it={it} art={art} />) : '—'}</div>
          </div>
        ))
      ) : (
        <div className={x.out ? 'kb-frame__row kb-frame__row--out' : 'kb-frame__row'}>
          {x.items.map((it, i) => (
            <Piece key={i} it={it} grid={x.kind === 'grid'} art={art} />
          ))}
        </div>
      )}
      {x.result && <b>{rich(x.result, art)}</b>}
      {x.caption && <span>{rich(x.caption, art)}</span>}
    </div>
  )
}

const words = (x: LessonLine, art: Art) => (
  <>
    {x.name && <b>{rich(x.name, art)}　</b>}
    {rich(x.text, art)}
  </>
)

/** 讲解正文，和小程序用同一套排版规则（S31） */
export default function LessonText({ text, art = NONE }: { text: string; art?: Art }) {
  return (
    <div className='kb-lesson'>
      {lessonBlocks(text).map((b, i) => {
        if (b.type === 'scene')
          return (
            <div key={i} className='kb-frames'>
              {b.frames.map((x, n) => (
                <Frame key={n} x={x} art={art} />
              ))}
            </div>
          )
        if (b.type === 'steps' || b.type === 'points') {
          const rows = b.items.map((x, n) => <li key={n}>{words(x, art)}</li>)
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
              {rich(b.text, art)}
            </div>
          )
        if (b.type === 'table')
          return (
            <table key={i}>
              <tbody>
                {b.rows.map((r, n) => (
                  <tr key={n}>{r.map((c, k) => (n ? <td key={k}>{rich(c, art)}</td> : <th key={k}>{rich(c, art)}</th>))}</tr>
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
        return <div key={i}>{rich(b.text, art)}</div>
      })}
    </div>
  )
}
