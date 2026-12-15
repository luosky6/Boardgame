import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  Button,
  Input,
  InputNumber,
  MessagePlugin,
  Popconfirm,
  Radio,
  Select,
  Space,
  Typography,
} from "tdesign-react";
import { api, errorText, unwrap, ApiError } from "../../api";
import { N_, tt, useT } from "../../i18n";
import {
  byLayer,
  Cell,
  elementStyle,
  type FloorLevel,
  type LayoutElement,
} from "../../components/FloorMap";
import "./layout-editor.css";

type Kind =
  | "TABLE"
  | "SHELF"
  | "WALL"
  | "DOOR"
  | "LABEL"
  | "ROOM"
  | "STAIRS"
  | "PLANT"
  | "DESK"
  | "WINDOW";
type El = LayoutElement & {
  key: number;
  kind: Kind;
  floor: string;
  rotation: number;
};

const CELL = 18;
const KIND_TEXT: Record<Kind, string> = {
  TABLE: N_("桌位"),
  SHELF: N_("货架"),
  WALL: N_("墙"),
  DOOR: N_("门"),
  LABEL: N_("文字"),
  ROOM: N_("区域"),
  STAIRS: N_("楼梯"),
  PLANT: N_("绿植"),
  DESK: N_("前台"),
  WINDOW: N_("窗"),
};
const DEFAULT_SIZE: Record<Kind, [number, number]> = {
  TABLE: [4, 3],
  SHELF: [6, 1],
  WALL: [8, 1],
  DOOR: [3, 1],
  LABEL: [4, 1],
  ROOM: [12, 8],
  STAIRS: [4, 5],
  PLANT: [2, 2],
  DESK: [6, 2],
  WINDOW: [8, 1],
};
const DEFAULT_LABEL: Partial<Record<Kind, string>> = {
  DOOR: N_("门"),
  LABEL: N_("文字"),
  ROOM: N_("包厢"),
  STAIRS: N_("楼梯"),
  DESK: N_("前台"),
};
/** 可以写文字的元素（桌位、货架显示自己的编号） */
const LABELED: Kind[] = [
  "WALL",
  "DOOR",
  "LABEL",
  "ROOM",
  "STAIRS",
  "DESK",
  "WINDOW",
];
const ROTATIONS = Array.from({ length: 24 }, (_, i) => i * 15);
const MAX_FLOORS = 5;

let seq = 0;
const clamp = (v: number, lo: number, hi: number) =>
  Math.max(lo, Math.min(hi, v));

/**
 * M-04 地图编辑器（S10b，STR-05；S14b 楼层、区域、楼梯、绿植、前台、窗、桌形、旋转）：
 * 每层一张网格画布（40 × 24 格），拖动移动并吸附到格；右侧改位置、大小、文字、形状、旋转。
 * S14e：三栏（左元素库、中间画布可缩放、右属性），保存按钮放在顶部。
 * 保存是整张图替换（楼层和元素一起），版本不一致时提示刷新。顾客首页（C-01）和 M-01 都用这张图。
 */
export function LayoutEditor() {
  const { t } = useT();
  const qc = useQueryClient();
  const layout = useQuery({
    queryKey: ["layout"],
    queryFn: () => unwrap(api.GET("/api/v1/str/layout")),
  });
  const { data: tables = [] } = useQuery({
    queryKey: ["tables"],
    queryFn: () => unwrap(api.GET("/api/v1/str/tables")),
  });
  const { data: types = [] } = useQuery({
    queryKey: ["table-types"],
    queryFn: () => unwrap(api.GET("/api/v1/str/table-types")),
  });
  const { data: shelves = [] } = useQuery({
    queryKey: ["shelves"],
    queryFn: () => unwrap(api.GET("/api/v1/str/shelves")),
  });
  const cols = layout.data?.cols ?? 40;
  const rows = layout.data?.rows ?? 24;
  const [els, setEls] = useState<El[]>([]);
  const [floors, setFloors] = useState<FloorLevel[]>([]);
  const [level, setLevel] = useState("1F");
  const [version, setVersion] = useState(0);
  const [selected, setSelected] = useState<number>();
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [zoom, setZoom] = useState(1);
  // 画布铺满舞台：基础格宽 = 舞台能放下整张图的最大整数格宽（不超过 CELL 的两倍），再乘缩放；元素坐标仍以格为单位
  const stageRef = useRef<HTMLDivElement>(null);
  const [stageSize, setStageSize] = useState<{ w: number; h: number }>();
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() =>
      setStageSize({ w: el.clientWidth, h: el.clientHeight }),
    );
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const baseCell = stageSize
    ? clamp(
        Math.floor(Math.min(stageSize.w / cols, stageSize.h / rows)),
        8,
        CELL * 2,
      )
    : CELL;
  const cell = Math.max(4, Math.round(baseCell * zoom));
  const drag = useRef<
    | {
        key: number;
        px: number;
        py: number;
        x: number;
        y: number;
        axis?: "x" | "y";
      }
    | undefined
  >(undefined);

  const load = (data: NonNullable<typeof layout.data>) => {
    setEls(
      data.elements.map((e) => ({
        ...e,
        kind: e.kind as Kind,
        floor: e.floor ?? "1F",
        rotation: e.rotation ?? 0,
        key: ++seq,
      })),
    );
    setFloors(data.floors.map((f) => ({ code: f.code, name: f.name ?? null })));
    setLevel((l) =>
      data.floors.some((f) => f.code === l)
        ? l
        : (data.floors[0]?.code ?? "1F"),
    );
    setVersion(data.version);
    setDirty(false);
  };
  useEffect(() => {
    if (layout.data) load(layout.data);
  }, [layout.data]);

  const cur = els.find((e) => e.key === selected);
  const update = (key: number, patch: Partial<El>) => {
    setEls((list) =>
      list.map((e) => {
        if (e.key !== key) return e;
        const n = { ...e, ...patch };
        n.w = clamp(n.w, 1, cols);
        n.h = clamp(n.h, 1, rows);
        n.x = clamp(n.x, 0, cols - n.w);
        n.y = clamp(n.y, 0, rows - n.h);
        return n;
      }),
    );
    setDirty(true);
  };
  const add = (kind: Kind, ref_id?: string) => {
    const [w, h] = DEFAULT_SIZE[kind];
    const el: El = {
      key: ++seq,
      kind,
      ref_id: ref_id ?? null,
      label: DEFAULT_LABEL[kind] ? t(DEFAULT_LABEL[kind]) : null, // 默认文字存成店长可改的数据，按当前语言写入
      x: 0,
      y: 0,
      w,
      h,
      floor: level,
      rotation: 0,
      shape: kind === "TABLE" ? "RECT" : null,
    };
    setEls((l) => [...l, el]);
    setSelected(el.key);
    setDirty(true);
  };
  const remove = (key: number) => {
    setEls((l) => l.filter((e) => e.key !== key));
    setSelected(undefined);
    setDirty(true);
  };

  // 楼层：加一层（编号自动取下一个 nF）、改名、左右调顺序、删空楼层
  const addFloor = () => {
    let n = floors.length + 1;
    while (floors.some((f) => f.code === `${n}F`)) n++;
    const code = `${n}F`;
    setFloors((f) => [...f, { code, name: null }]);
    setLevel(code);
    setDirty(true);
  };
  const floorIndex = floors.findIndex((f) => f.code === level);
  const moveFloor = (d: -1 | 1) => {
    const j = floorIndex + d;
    if (floorIndex < 0 || j < 0 || j >= floors.length) return;
    const next = [...floors];
    [next[floorIndex], next[j]] = [next[j], next[floorIndex]];
    setFloors(next);
    setDirty(true);
  };
  const renameFloor = (name: string) => {
    setFloors((f) =>
      f.map((x) => (x.code === level ? { ...x, name: name || null } : x)),
    );
    setDirty(true);
  };
  const removeFloor = () => {
    setFloors((f) => f.filter((x) => x.code !== level));
    setLevel(floors.find((f) => f.code !== level)?.code ?? "1F");
    setDirty(true);
  };
  // 顾客端首页地址：环境变量 VITE_CUSTOMER_HOME_URL；没配置时用同源的 /m/（make up 下 Nginx 挂在这里）。开发环境（make dev）在 .env.development 里写 VITE_CUSTOMER_HOME_URL=http://localhost:10086/m/
  const customerHome = (import.meta.env.VITE_CUSTOMER_HOME_URL as string | undefined) || "/m/";
  const onLevel = els.filter((e) => e.floor === level);

  const placed = new Set(els.map((e) => e.ref_id).filter(Boolean));
  const tableName = new Map(tables.map((tb) => [tb.id, tb.short_code]));
  const shelfName = new Map(shelves.map((s) => [s.id, s.name || s.code]));
  const typeName = (refId: string | null | undefined) =>
    types.find((ty) => ty.id === tables.find((x) => x.id === refId)?.table_type_id)?.name;
  const text = (e: El) =>
    (e.kind === "TABLE"
      ? tableName.get(e.ref_id ?? "")
      : e.kind === "SHELF"
        ? shelfName.get(e.ref_id ?? "")
        : e.label) ?? "";

  const onDown = (e: React.PointerEvent, el: El) => {
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = {
      key: el.key,
      px: e.clientX,
      py: e.clientY,
      x: el.x,
      y: el.y,
    };
    setSelected(el.key);
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    let dx = e.clientX - d.px;
    let dy = e.clientY - d.py;
    // 按住 Shift 只沿一个方向：按起拖后位移较大的那个轴锁定，松开 Shift 解除
    if (e.shiftKey) {
      if (!d.axis && (dx !== 0 || dy !== 0))
        d.axis = Math.abs(dx) >= Math.abs(dy) ? "x" : "y";
      if (d.axis === "x") dy = 0;
      if (d.axis === "y") dx = 0;
    } else d.axis = undefined;
    const x = d.x + Math.round(dx / cell);
    const y = d.y + Math.round(dy / cell);
    const el = els.find((i) => i.key === d.key);
    if (el && (el.x !== x || el.y !== y)) update(d.key, { x, y });
  };
  const onUp = () => {
    drag.current = undefined;
  };

  const save = async () => {
    setSaving(true);
    try {
      const out = await unwrap(
        api.PUT("/api/v1/str/layout", {
          body: {
            version,
            floors: floors.map((f) => ({ code: f.code, name: f.name || null })),
            elements: els.map(
              ({
                kind,
                ref_id,
                label,
                x,
                y,
                w,
                h,
                floor,
                shape,
                rotation,
              }) => ({
                kind,
                ref_id: ref_id || null,
                label: label || null,
                x,
                y,
                w,
                h,
                floor,
                shape:
                  kind === "TABLE"
                    ? ((shape as "RECT" | "ROUND" | null) ?? "RECT")
                    : null,
                rotation,
              }),
            ),
          },
        }),
      );
      qc.setQueryData(["layout"], out);
      qc.invalidateQueries({ queryKey: ["floor"] });
      MessagePlugin.success(t("地图已保存"));
    } catch (e) {
      MessagePlugin.error(
        e instanceof ApiError && e.status === 409
          ? t("地图已被别人修改，请点「放弃修改」后重新编辑")
          : errorText(e),
      );
    } finally {
      setSaving(false);
    }
  };

  const palette = (k: Kind, label: string, onClick: () => void, key?: string) => (
    <div key={key ?? k} className="m04-pal" onClick={onClick}>
      <span className="m04-pal__swatch" style={elementStyle(k)} />
      <span>{label}</span>
    </div>
  );
  const freeTables = tables.filter((tb) => !placed.has(tb.id));
  const freeShelves = shelves.filter((s) => !s.parent_id && !placed.has(s.id));

  return (
    <div className="m04">
      <div className="m04-bar">
        <Space align="center" size={4}>
          <span className="m04-floors">
            {floors.map((f) => (
              <span
                key={f.code}
                className={`m04-floors__chip${f.code === level ? " is-on" : ""}`}
                onClick={() => setLevel(f.code)}
              >
                {f.name ? `${f.code} ${tt(f.name)}` : f.code}
              </span>
            ))}
            <span
              className={`m04-floors__add${floors.length >= MAX_FLOORS ? " is-off" : ""}`}
              onClick={() => floors.length < MAX_FLOORS && addFloor()}
            >
              {t('＋ 新增楼层')}
            </span>
          </span>
          <Input
            size="small"
            style={{ width: 96 }}
            maxlength={16}
            placeholder={t('{{level}} 的名称', { level })}
            value={floors[floorIndex]?.name ?? ""}
            onChange={(v) => renameFloor(String(v))}
          />
          <Button
            size="small"
            variant="text"
            disabled={floorIndex <= 0}
            onClick={() => moveFloor(-1)}
          >
            ←
          </Button>
          <Button
            size="small"
            variant="text"
            disabled={floorIndex < 0 || floorIndex >= floors.length - 1}
            onClick={() => moveFloor(1)}
          >
            →
          </Button>
          <Popconfirm content={t('删除 {{level}}？', { level })} onConfirm={removeFloor}>
            <Button
              size="small"
              theme="danger"
              variant="text"
              disabled={floors.length < 2 || onLevel.length > 0}
              title={t('楼层上还有元素时不能删')}
            >
              {t('删除本层')}
            </Button>
          </Popconfirm>
        </Space>
        <Space align="center">
          <Typography.Text theme="secondary">
            {t('{{floors}} 层', { floors: floors.length }) + ' · ' + t('{{els}} 个元素', { els: els.length }) + ' · ' + t('版本 {{version}}', { version })}
            {dirty ? t(' · 未保存') : ""}
          </Typography.Text>
          <Button
            variant="outline"
            onClick={() => window.open(customerHome, "_blank", "noopener")}
          >
            {t('预览顾客首页')}
          </Button>
          <Button
            variant="outline"
            disabled={!dirty}
            onClick={() => layout.refetch().then((r) => r.data && load(r.data))}
          >
            {t('放弃修改')}
          </Button>
          <Button theme="primary" loading={saving} disabled={!dirty} onClick={save}>
            {t('保存地图')}
          </Button>
        </Space>
      </div>

      <div className="m04-body">
        <div className="m04-panel m04-pal-panel">
          <div className="m04-panel__title">{t('桌位（绑定桌位资料）')}</div>
          {freeTables.length === 0 && (
            <Typography.Text theme="secondary">{t('桌位都已摆放')}</Typography.Text>
          )}
          {freeTables.map((tb) =>
            palette(
              "TABLE",
              `${tb.code}${tb.name ? ` ${tb.name}` : ""}`,
              () => add("TABLE", tb.id),
              tb.id,
            ),
          )}
          <div className="m04-panel__title">{t('结构')}</div>
          {(["ROOM", "WALL", "WINDOW", "DOOR", "STAIRS"] as Kind[]).map((k) =>
            palette(k, t(KIND_TEXT[k]), () => add(k)),
          )}
          <div className="m04-panel__title">{t('陈设')}</div>
          {freeShelves.map((sh) =>
            palette("SHELF", `${t('货架')} ${sh.name || sh.code}`, () => add("SHELF", sh.id), sh.id),
          )}
          {(["DESK", "PLANT", "LABEL"] as Kind[]).map((k) =>
            palette(k, t(KIND_TEXT[k]), () => add(k)),
          )}
        </div>

        <div className="m04-stage" ref={stageRef}>
          <div className="m04-stage__scroll">
            <div
              className="m04-canvas"
              style={{
                width: cols * cell,
                height: rows * cell,
                backgroundSize: `${cell}px ${cell}px`,
              }}
              onPointerMove={onMove}
              onPointerUp={onUp}
              onPointerDown={(e) =>
                e.target === e.currentTarget && setSelected(undefined)
              }
            >
              {byLayer(onLevel).map((el) => (
                <Cell
                  key={el.key}
                  el={el}
                  cell={cell}
                  data-testid={`layout-el-${el.kind}`}
                  style={{
                    ...elementStyle(el.kind),
                    cursor: "move",
                    outline:
                      el.key === selected
                        ? "2px dashed var(--color-brand)"
                        : undefined,
                    outlineOffset: 3,
                    opacity: 0.95,
                  }}
                  onPointerDown={(e) => onDown(e, el)}
                >
                  {text(el)}
                </Cell>
              ))}
            </div>
          </div>
          <div className="m04-zoom">
            <span onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.25).toFixed(2)))}>−</span>
            <span>{Math.round(zoom * 100)}%</span>
            <span onClick={() => setZoom((z) => Math.min(1.5, +(z + 0.25).toFixed(2)))}>+</span>
          </div>
          <div className="m04-hint">{t('拖动吸附到网格 · 按住 Shift 只沿一个方向移动')}</div>
        </div>

        <div className="m04-panel m04-inspect">
          <div className="m04-inspect__head">
            <span className="m04-inspect__title">
              {cur
                ? `${cur.kind === "TABLE" ? (typeName(cur.ref_id) ?? t(KIND_TEXT.TABLE)) : t(KIND_TEXT[cur.kind])}${text(cur) ? ` · ${text(cur)}` : ""}`
                : t("未选中")}
            </span>
            {cur && <span className="m04-inspect__pill">{t('已选中')}</span>}
          </div>
          {!cur && (
            <Typography.Text theme="secondary">
              {t('在画布上点一个元素，这里改位置、大小、文字、形状和旋转。')}
            </Typography.Text>
          )}
          {cur && (
            <>
              <div className="m04-fields">
                {(["x", "y", "w", "h"] as const).map((k) => (
                  <label key={k} className="m04-field">
                    <span>{{ x: t("位置 X"), y: t("位置 Y"), w: t("宽"), h: t("深") }[k]}</span>
                    <InputNumber
                      size="small"
                      theme="normal"
                      suffix={t("格")}
                      value={cur[k]}
                      min={k === "w" || k === "h" ? 1 : 0}
                      onChange={(v) => update(cur.key, { [k]: Number(v) })}
                    />
                  </label>
                ))}
              </div>
              {LABELED.includes(cur.kind) && (
                <Input
                  size="small"
                  maxlength={16}
                  placeholder={
                    cur.kind === "ROOM"
                      ? t("区域名称（必填）")
                      : cur.kind === "STAIRS"
                        ? t('去向，如"上二楼"')
                        : t("文字（可空）")
                  }
                  value={cur.label ?? ""}
                  onChange={(v) => update(cur.key, { label: String(v) })}
                />
              )}
              {cur.kind === "TABLE" && (
                <Radio.Group
                  variant="default-filled"
                  size="small"
                  value={cur.shape ?? "RECT"}
                  onChange={(v) => update(cur.key, { shape: String(v) })}
                >
                  <Radio.Button value="RECT">{t('方桌 / 长桌')}</Radio.Button>
                  <Radio.Button value="ROUND">{t('圆桌')}</Radio.Button>
                </Radio.Group>
              )}
              <div className="m04-field m04-field--wide">
                <span>{t('旋转')}</span>
                <div className="m04-seg" role="radiogroup" aria-label={t("旋转")}>
                  {[0, 90, 180, 270].map((d) => (
                    <span
                      key={d}
                      role="radio"
                      aria-checked={cur.rotation === d}
                      className={cur.rotation === d ? "is-on" : ""}
                      onClick={() => update(cur.key, { rotation: d })}
                    >
                      {d}°
                    </span>
                  ))}
                </div>
                <Select
                  size="small"
                  value={cur.rotation}
                  options={ROTATIONS.map((d) => ({ label: `${d}°`, value: d }))}
                  onChange={(v) => update(cur.key, { rotation: Number(v) })}
                />
              </div>
              {floors.length > 1 && (
                <Select
                  size="small"
                  prefixIcon={<span style={{ paddingLeft: 4 }}>{t('楼层')}</span>}
                  value={cur.floor}
                  options={floors.map((f) => ({
                    label: f.name ? `${f.code} ${f.name}` : f.code,
                    value: f.code,
                  }))}
                  onChange={(v) => {
                    update(cur.key, { floor: String(v) });
                    setLevel(String(v));
                  }}
                />
              )}
              {cur.kind === "TABLE" && (
                <div className="m04-note">
                  {t('座位数、桌型从桌位资料读取，在「门店 › 桌位」里改。')}
                </div>
              )}
              <Button
                className="m04-inspect__del"
                theme="danger"
                variant="outline"
                block
                onClick={() => remove(cur.key)}
              >
                {t('删除')}
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
