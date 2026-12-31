import { useMemo } from "react";
import { RichText } from "../RichText";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

type TableMode = "table" | "matrix" | "compare";
type ColAlign = "left" | "center" | "right";

interface HighlightCell {
  row: number;
  col: number;
  color?: string;
}

type TableState = SimulationParams & {
  mode: TableMode;
  title: string;
  caption: string;
  headers: string[];
  rows: string[][];
  align: ColAlign[];
  rich: boolean;
  highlightRow: number | null;
  highlightCol: number | null;
  highlightCells: HighlightCell[];
};

const DEFAULTS: TableState = {
  mode: "table",
  title: "",
  caption: "",
  headers: [],
  rows: [],
  align: [],
  rich: true,
  highlightRow: null,
  highlightCol: null,
  highlightCells: [],
};

const MAX_ROWS = 40;
const MAX_COLS = 16;

function normalizeMode(value: unknown, fallback: TableMode): TableMode {
  return value === "table" || value === "matrix" || value === "compare" ? value : fallback;
}

function normalizeStringArray(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, MAX_COLS).map((item) => (item === null || item === undefined ? "" : String(item)).slice(0, 200));
}

function normalizeRows(value: unknown): string[][] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, MAX_ROWS).flatMap((row) => {
    if (!Array.isArray(row)) return [];
    return [row.slice(0, MAX_COLS).map((cell) => (cell === null || cell === undefined ? "" : String(cell)).slice(0, 300))];
  });
}

function normalizeHighlightCells(value: unknown): HighlightCell[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 48).flatMap((item) => {
    if (!item || typeof item !== "object") return [];
    const candidate = item as Record<string, unknown>;
    if (typeof candidate.row !== "number" || typeof candidate.col !== "number") return [];
    if (!Number.isFinite(candidate.row) || !Number.isFinite(candidate.col)) return [];
    const color = typeof candidate.color === "string" && /^#[0-9a-fA-F]{3,8}$/.test(candidate.color)
      ? candidate.color
      : undefined;
    return [{
      row: Math.max(0, Math.round(candidate.row)),
      col: Math.max(0, Math.round(candidate.col)),
      color,
    }];
  });
}

function normalizeIndex(value: unknown, current: number | null, max: number): number | null {
  if (value === null) return null;
  if (typeof value !== "number" || !Number.isFinite(value)) return current;
  if (max < 0) return null;
  return Math.round(finiteParam(value, current ?? 0, 0, max));
}

function normalizeAlign(value: unknown): ColAlign[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, MAX_COLS).map((item) => (item === "center" || item === "right" ? item : "left"));
}

function applyTable(current: TableState, values: SimulationParams): TableState {
  const headers = normalizeStringArray(values.headers) ?? current.headers;
  const rows = normalizeRows(values.rows) ?? current.rows;
  const maxRow = rows.length - 1;
  const maxCol = Math.max(headers.length, ...rows.map((r) => r.length), 0) - 1;
  return {
    mode: normalizeMode(values.mode, current.mode),
    title: typeof values.title === "string" ? values.title.trim().slice(0, 120) : current.title,
    caption: typeof values.caption === "string" ? values.caption.trim().slice(0, 500) : current.caption,
    headers,
    rows,
    align: normalizeAlign(values.align) ?? current.align,
    rich: typeof values.rich === "boolean" ? values.rich : current.rich,
    highlightRow: normalizeIndex(values.highlightRow, current.highlightRow, maxRow),
    highlightCol: normalizeIndex(values.highlightCol, current.highlightCol, maxCol),
    highlightCells: normalizeHighlightCells(values.highlightCells) ?? current.highlightCells,
  };
}

interface DataTableWidgetProps {
  dark: boolean;
  initialState?: SimulationParams;
  externalState?: SimulationParams;
  onStateChange?: (state: SimulationParams) => void;
}

export function DataTableWidget({ dark, initialState, externalState, onStateChange }: DataTableWidgetProps) {
  const report = (state: TableState) => {
    onStateChange?.({
      ...state,
      rowCount: state.rows.length,
      colCount: Math.max(state.headers.length, ...state.rows.map((r) => r.length), 0),
    });
  };
  const [state, update] = useSimulationParams(DEFAULTS, applyTable, initialState, externalState, report);

  const cellHighlightMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of state.highlightCells) {
      map.set(`${item.row}:${item.col}`, item.color || "");
    }
    return map;
  }, [state.highlightCells]);

  const colCount = Math.max(state.headers.length, ...state.rows.map((r) => r.length), 0);

  if (state.rows.length === 0 && state.headers.length === 0) {
    return (
      <p className={`p-4 text-sm ${dark ? "text-slate-300" : "text-slate-600"}`}>
        Chưa có dữ liệu bảng. Truyền <code>headers</code> và <code>rows</code> để hiển thị.
      </p>
    );
  }

  const borderCls = dark ? "border-slate-700" : "border-slate-200";
  const headerBg = dark ? "bg-slate-900 text-slate-100" : "bg-slate-100 text-slate-900";
  const rowHighlightBg = dark ? "bg-blue-500/20" : "bg-blue-50";
  const colHighlightBg = dark ? "bg-amber-500/15" : "bg-amber-50";

  return (
    <div
      className={`h-full w-full flex flex-col p-3 gap-2 text-xs overflow-hidden ${
        dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"
      }`}
    >
      {state.title && <div className="font-semibold text-sm shrink-0 truncate">{state.title}</div>}

      <div className="flex-1 min-h-0 overflow-auto flex items-start">
        {state.mode === "matrix" ? (
          <div className="flex items-stretch gap-1 mx-auto my-auto">
            <div className={`w-2.5 border-l-2 border-t-2 border-b-2 rounded-l ${dark ? "border-slate-300" : "border-slate-700"}`} />
            <table className="border-collapse font-mono text-sm">
              <tbody>
                {state.rows.map((row, rIdx) => (
                  <tr key={rIdx}>
                    {Array.from({ length: colCount }).map((_, cIdx) => {
                      const key = `${rIdx}:${cIdx}`;
                      const hasCellHl = cellHighlightMap.has(key);
                      const customColor = cellHighlightMap.get(key);
                      const isRowHl = state.highlightRow === rIdx;
                      const isColHl = state.highlightCol === cIdx;
                      return (
                        <td
                          key={cIdx}
                          onClick={() => update((prev) => applyTable(prev, {
                            highlightRow: prev.highlightRow === rIdx ? null : rIdx,
                            highlightCol: prev.highlightCol === cIdx ? null : cIdx,
                          }))}
                          style={customColor ? { backgroundColor: `${customColor}28`, borderColor: customColor } : undefined}
                          className={`px-3 py-2 text-center cursor-pointer transition-colors border border-transparent rounded ${
                            hasCellHl && !customColor
                              ? dark ? "bg-emerald-500/25 font-semibold" : "bg-emerald-100 font-semibold"
                              : isRowHl && isColHl
                              ? dark ? "bg-blue-500/30 font-semibold" : "bg-blue-100 font-semibold"
                              : isRowHl
                              ? rowHighlightBg
                              : isColHl
                              ? colHighlightBg
                              : ""
                          }`}
                        >
                          {state.rich ? <RichText compact text={row[cIdx] ?? ""} /> : (row[cIdx] ?? "")}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <div className={`w-2.5 border-r-2 border-t-2 border-b-2 rounded-r ${dark ? "border-slate-300" : "border-slate-700"}`} />
          </div>
        ) : (
          <table className={`w-full border-collapse border ${borderCls}`}>
            {state.headers.length > 0 && (
              <thead className={headerBg}>
                <tr>
                  {Array.from({ length: colCount }).map((_, cIdx) => {
                    const isColHl = state.highlightCol === cIdx;
                    return (
                      <th
                        key={cIdx}
                        onClick={() => update((prev) => applyTable(prev, {
                          highlightCol: prev.highlightCol === cIdx ? null : cIdx,
                        }))}
                        className={`px-2.5 py-2 border ${borderCls} font-semibold cursor-pointer select-none ${
                          state.align[cIdx] === "center" ? "text-center" : state.align[cIdx] === "right" ? "text-right" : "text-left"
                        } ${
                          isColHl ? (dark ? "bg-amber-500/25" : "bg-amber-100") : ""
                        }`}
                      >
                        {state.rich ? <RichText compact text={state.headers[cIdx] ?? ""} /> : (state.headers[cIdx] ?? "")}
                      </th>
                    );
                  })}
                </tr>
              </thead>
            )}
            <tbody>
              {state.rows.map((row, rIdx) => {
                const isRowHl = state.highlightRow === rIdx;
                return (
                  <tr
                    key={rIdx}
                    onClick={() => update((prev) => applyTable(prev, {
                      highlightRow: prev.highlightRow === rIdx ? null : rIdx,
                    }))}
                    className={`cursor-pointer transition-colors ${
                      isRowHl
                        ? rowHighlightBg
                        : rIdx % 2 === 1 && state.mode === "compare"
                        ? dark ? "bg-slate-900/50" : "bg-slate-50/80"
                        : ""
                    }`}
                  >
                    {Array.from({ length: colCount }).map((_, cIdx) => {
                      const key = `${rIdx}:${cIdx}`;
                      const hasCellHl = cellHighlightMap.has(key);
                      const customColor = cellHighlightMap.get(key);
                      const isColHl = state.highlightCol === cIdx;
                      return (
                        <td
                          key={cIdx}
                          style={customColor ? { backgroundColor: `${customColor}24` } : undefined}
                          className={`px-2.5 py-2 border ${borderCls} align-top whitespace-pre-wrap ${
                            state.mode === "compare" && cIdx === 0 ? "font-semibold" : ""
                          } ${
                            hasCellHl && !customColor
                              ? dark ? "bg-emerald-500/25 font-semibold" : "bg-emerald-100 font-semibold"
                              : isColHl && !isRowHl
                              ? colHighlightBg
                              : ""
                          }`}
                        >
                          {state.rich ? <RichText compact text={row[cIdx] ?? ""} /> : (row[cIdx] ?? "")}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {state.caption && (
        <p className="text-[11px] opacity-75 shrink-0 leading-snug">{state.caption}</p>
      )}
    </div>
  );
}
