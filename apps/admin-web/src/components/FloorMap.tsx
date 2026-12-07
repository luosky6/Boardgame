import { useState, type CSSProperties, type ReactNode } from "react";
import { RadioGroup } from "tdesign-react";
import type { Schemas } from "../api";

export type Floor = Schemas["FloorOut"];
export type FloorTable = Schemas["FloorTable"];
export type FloorLevel = Schemas["FloorLevel"];
export type LayoutElement = {
  kind: string;
  ref_id?: string | null;
  label?: string | null;
  x: number;
  y: number;
  w: number;
  h: number;
  floor?: string;
  shape?: string | null;
  rotation?: number;
};

export const FLOOR_STATUS: Record<FloorTable["status"], string> = {
  FREE: "空闲",
  BUSY: "使用中",
  HELD: "已预留",
  OFF: "停用",
};

/** 绘制顺序（S14b）：区域在最底层，然后墙、窗、门，再家具，文字最上 */
const LAYER: Record<string, number> = {
  ROOM: 0,
  WALL: 1,
  WINDOW: 2,
  DOOR: 2,
  SHELF: 3,
  DESK: 3,
  PLANT: 3,
  STAIRS: 3,
  TABLE: 4,
  LABEL: 5,
};
export const byLayer = <T extends LayoutElement>(els: T[]) =>
  [...els].sort((a, b) => (LAYER[a.kind] ?? 3) - (LAYER[b.kind] ?? 3));

/** 地图元素的样式（M-01 显示和 M-04 编辑器共用，颜色只用令牌变量）。桌位按状态着色，状态未知时按空闲画。 */
export function elementStyle(
  kind: string,
  status?: FloorTable["status"],
): CSSProperties {
  switch (kind) {
    case "WALL":
      return {
        background: "var(--color-text-secondary)",
        color: "var(--color-bg-card)",
      };
    case "WINDOW":
      return {
        background: "var(--color-brand-light)",
        border: "1px solid var(--color-brand)",
        color: "var(--color-brand)",
      };
    case "DOOR":
      return {
        background: "var(--color-bg-card)",
        border: "1px dashed var(--color-text-secondary)",
        color: "var(--color-text-secondary)",
      };
    case "LABEL":
      return { color: "var(--color-text-secondary)" };
    case "ROOM":
      return {
        background: "var(--color-neutral-light)",
        border: "1px dashed var(--color-border)",
        color: "var(--color-text-secondary)",
        alignItems: "flex-start",
        justifyContent: "flex-start",
        padding: 4,
      };
    case "SHELF":
      return {
        background: "var(--color-warning-light)",
        border: "1px solid var(--color-table-reserved)",
        color: "var(--color-warning)",
        borderRadius: 4,
      };
    case "DESK":
      return {
        background: "var(--color-text-primary)",
        color: "var(--color-bg-card)",
        borderRadius: 6,
      };
    case "PLANT":
      return {
        background: "var(--color-success-light)",
        border: "1px solid var(--color-success)",
        color: "var(--color-success)",
        borderRadius: "50%",
      };
    case "STAIRS":
      return {
        background:
          "repeating-linear-gradient(0deg, var(--color-neutral-light) 0 6px, var(--color-border) 6px 8px)",
        border: "1px solid var(--color-text-placeholder)",
        color: "var(--color-text-primary)",
        borderRadius: 4,
      };
  }
  const base: CSSProperties = { borderRadius: 6 };
  switch (status) {
    case "BUSY":
      return {
        ...base,
        background: "var(--color-table-occupied)",
        color: "var(--color-bg-card)",
      };
    case "HELD":
      return {
        ...base,
        background: "var(--color-bg-card)",
        border: "2px dashed var(--color-table-reserved)",
        color: "var(--color-warning)",
      };
    case "OFF":
      return {
        ...base,
        background: "var(--color-neutral-light)",
        border: "1px solid var(--color-table-maintenance)",
        color: "var(--color-table-maintenance)",
      };
    default:
      return {
        ...base,
        background: "var(--color-bg-card)",
        border: "2px solid var(--color-table-available)",
        color: "var(--color-success)",
      };
  }
}

export function Cell({
  el,
  cell,
  style,
  children,
  ...rest
}: {
  el: LayoutElement;
  cell: number;
  style?: CSSProperties;
  children?: ReactNode;
} & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      {...rest}
      style={{
        position: "absolute",
        left: el.x * cell,
        top: el.y * cell,
        width: el.w * cell,
        height: el.h * cell,
        boxSizing: "border-box",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        overflow: "hidden",
        fontSize: 12,
        lineHeight: 1.2,
        textAlign: "center",
        userSelect: "none",
        transform: el.rotation ? `rotate(${el.rotation}deg)` : undefined,
        ...style,
        ...(el.kind === "TABLE" && el.shape === "ROUND"
          ? { borderRadius: "50%" }
          : null),
      }}
    >
      {children}
    </div>
  );
}

/** 楼层切换（S14b）：只有一层时不显示 */
export function FloorTabs({
  floors,
  value,
  onChange,
}: {
  floors: FloorLevel[];
  value: string;
  onChange: (code: string) => void;
}) {
  if (floors.length < 2) return null;
  return (
    <RadioGroup
      variant="default-filled"
      size="small"
      value={value}
      onChange={(v) => onChange(String(v))}
      options={floors.map((f) => ({
        label: f.name ? `${f.code} ${f.name}` : f.code,
        value: f.code,
      }))}
    />
  );
}

/** 门店实时地图（M-01，只读）：桌位状态和在桌桌游，不显示人；多层时上方切换楼层。 */
export function FloorMap({
  floor,
  cell = 20,
}: {
  floor: Floor;
  cell?: number;
}) {
  const [level, setLevel] = useState<string>();
  const current =
    level && floor.floors.some((f) => f.code === level)
      ? level
      : (floor.floors[0]?.code ?? "1F");
  const tables = new Map(floor.tables.map((t) => [t.id, t]));
  const elements = (
    floor.elements as unknown as (LayoutElement & { id: string })[]
  ).filter((e) => (e.floor ?? "1F") === current);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <FloorTabs floors={floor.floors} value={current} onChange={setLevel} />
      <div
        style={{
          position: "relative",
          width: floor.cols * cell,
          height: floor.rows * cell,
          background: "var(--color-bg-page)",
          border: "1px solid var(--color-border)",
        }}
      >
        {byLayer(elements).map((e) => {
          const t =
            e.kind === "TABLE" && e.ref_id ? tables.get(e.ref_id) : undefined;
          if (e.kind === "TABLE" && !t) return null;
          return (
            <Cell
              key={e.id}
              el={e}
              cell={cell}
              style={elementStyle(e.kind, t?.status)}
              title={
                t
                  ? `${t.code} ${FLOOR_STATUS[t.status]}${t.games.length ? `：${t.games.join("、")}` : ""}`
                  : undefined
              }
            >
              {t ? (
                <>
                  <b>{t.short_code}</b>
                  <span>
                    {t.status === "BUSY" && t.games[0]
                      ? t.games[0]
                      : FLOOR_STATUS[t.status]}
                  </span>
                </>
              ) : (
                e.label || (e.kind === "SHELF" ? "货架" : "")
              )}
            </Cell>
          );
        })}
      </div>
    </div>
  );
}
