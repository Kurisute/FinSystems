"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  FolderCog,
  FolderPlus,
  Pencil,
  Plus,
  Search,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import { apiFetch, GroupColorId, WatchlistGroup, WatchlistItem } from "@/lib/api";

export const GROUP_COLOR_OPTIONS: Array<{
  id: GroupColorId;
  label: string;
  dotCls: string;
  pillCls: string;
  activeTabCls: string;
}> = [
  {
    id: "indigo",
    label: "靛蓝",
    dotCls: "bg-indigo-400",
    pillCls: "border-indigo-500/35 bg-indigo-500/15 text-indigo-300",
    activeTabCls: "border-indigo-500 bg-indigo-600 text-white",
  },
  {
    id: "rose",
    label: "绯红",
    dotCls: "bg-rose-400",
    pillCls: "border-rose-500/35 bg-rose-500/15 text-rose-300",
    activeTabCls: "border-rose-500 bg-rose-600 text-white",
  },
  {
    id: "emerald",
    label: "翠绿",
    dotCls: "bg-emerald-400",
    pillCls: "border-emerald-500/35 bg-emerald-500/15 text-emerald-300",
    activeTabCls: "border-emerald-500 bg-emerald-600 text-white",
  },
  {
    id: "amber",
    label: "琥珀",
    dotCls: "bg-amber-400",
    pillCls: "border-amber-500/35 bg-amber-500/15 text-amber-300",
    activeTabCls: "border-amber-500 bg-amber-600 text-white",
  },
  {
    id: "sky",
    label: "天青",
    dotCls: "bg-sky-400",
    pillCls: "border-sky-500/35 bg-sky-500/15 text-sky-300",
    activeTabCls: "border-sky-500 bg-sky-600 text-white",
  },
  {
    id: "purple",
    label: "紫晶",
    dotCls: "bg-purple-400",
    pillCls: "border-purple-500/35 bg-purple-500/15 text-purple-300",
    activeTabCls: "border-purple-500 bg-purple-600 text-white",
  },
];

export function getGroupColorMeta(color?: string) {
  return GROUP_COLOR_OPTIONS.find((c) => c.id === color) || GROUP_COLOR_OPTIONS[0];
}

export function getItemGroups(item?: WatchlistItem | null): string[] {
  if (!item) return [];
  if (Array.isArray(item.groups) && item.groups.length > 0) {
    return item.groups;
  }
  return [item.group_name || "默认自选"];
}

/**
 * Floating 1-click popover attached to any stock card or quote header
 * to check/uncheck multiple custom groups, move exclusively, or create a new group on the spot.
 */
export function StockGroupPopover({
  symbol,
  stockName,
  currentGroups,
  isInWatchlist,
  allGroups,
  onChanged,
  align = "right",
  compact = false,
}: {
  symbol: string;
  stockName?: string;
  currentGroups: string[];
  isInWatchlist: boolean;
  allGroups: WatchlistGroup[];
  onChanged: () => Promise<void>;
  align?: "left" | "right";
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [newGroupName, setNewGroupName] = useState("");
  const [busy, setBusy] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [open]);

  const applyGroups = async (nextGroups: string[]) => {
    setBusy(true);
    try {
      const finalGroups = nextGroups.length > 0 ? nextGroups : ["默认自选"];
      if (!isInWatchlist) {
        await apiFetch("/api/market/watchlist", {
          method: "POST",
          body: JSON.stringify({
            symbol,
            name: stockName,
            group_name: finalGroups[0],
            groups: finalGroups,
          }),
        });
      } else {
        await apiFetch(`/api/market/watchlist/${encodeURIComponent(symbol)}/groups`, {
          method: "PUT",
          body: JSON.stringify({ groups: finalGroups }),
        });
      }
      await onChanged();
    } catch (err) {
      alert(err instanceof Error ? err.message : "更新分组失败");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleGroup = async (gName: string) => {
    const exists = currentGroups.includes(gName);
    const next = exists
      ? currentGroups.filter((g) => g !== gName)
      : [...currentGroups, gName];
    await applyGroups(next);
  };

  const handleCreateAndAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    const g = newGroupName.trim();
    if (!g) return;
    setNewGroupName("");
    const next = currentGroups.includes(g) ? currentGroups : [...currentGroups, g];
    await applyGroups(next);
  };

  const primaryGroup = currentGroups[0] || "默认自选";
  const primaryGroupObj = allGroups.find((g) => g.name === primaryGroup);
  const colorMeta = getGroupColorMeta(primaryGroupObj?.color);

  return (
    <div
      ref={wrapRef}
      className="relative inline-flex"
      onClick={(e) => e.stopPropagation()}
    >
      {compact ? (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900/90 px-1.5 py-0.5 text-[10px] text-slate-300 transition hover:border-indigo-500/60 hover:text-indigo-300"
          title="点击调整所属自定义分类（支持归入多个分组）"
        >
          <span className={`h-1.5 w-1.5 rounded-full ${colorMeta.dotCls}`} />
          <span className="max-w-[68px] truncate">{primaryGroup}</span>
          {currentGroups.length > 1 && (
            <span className="font-mono text-[9px] text-indigo-400">
              +{currentGroups.length - 1}
            </span>
          )}
        </button>
      ) : (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs transition hover:brightness-110 ${
            isInWatchlist
              ? colorMeta.pillCls
              : "border-slate-700 bg-slate-800/80 text-slate-300 hover:border-indigo-500/50"
          }`}
          title="修改该股票所属自定义分组"
        >
          <Tag className="h-3 w-3" />
          <span>{isInWatchlist ? currentGroups.join(" · ") : "加入自选分类"}</span>
        </button>
      )}

      {open && (
        <div
          className={`absolute top-full z-50 mt-1.5 w-60 rounded-xl border border-slate-700/95 bg-slate-900 p-2.5 shadow-2xl shadow-black/50 ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          <div className="mb-1.5 flex items-center justify-between border-b border-slate-800 pb-1.5 text-[11px]">
            <span className="font-semibold text-white">
              设置分类 · {stockName || symbol}
            </span>
            <span className="text-[10px] text-slate-400">可多选</span>
          </div>

          <div className="max-h-48 space-y-1 overflow-y-auto pr-0.5">
            {allGroups.map((grp) => {
              const checked = isInWatchlist && currentGroups.includes(grp.name);
              const cm = getGroupColorMeta(grp.color);
              return (
                <div
                  key={grp.name}
                  className="group/row flex items-center justify-between rounded-lg px-2 py-1.5 text-xs hover:bg-slate-800/80"
                >
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleToggleGroup(grp.name)}
                    className="flex flex-1 items-center gap-2 text-left"
                  >
                    <span
                      className={`flex h-3.5 w-3.5 items-center justify-center rounded border ${
                        checked
                          ? "border-indigo-500 bg-indigo-600 text-white"
                          : "border-slate-600 bg-slate-950"
                      }`}
                    >
                      {checked && <Check className="keep-white h-2.5 w-2.5" />}
                    </span>
                    <span className={`h-2 w-2 rounded-full ${cm.dotCls}`} />
                    <span className="truncate text-slate-100">{grp.name}</span>
                  </button>

                  {!(checked && currentGroups.length === 1) && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => applyGroups([grp.name])}
                      className="hidden rounded bg-slate-700/80 px-1.5 py-0.5 text-[10px] text-slate-200 hover:bg-indigo-600 hover:text-white group-hover/row:inline-block"
                      title="仅归入此分组（移出其他组）"
                    >
                      仅此组
                    </button>
                  )}
                </div>
              );
            })}
          </div>

          <form
            onSubmit={handleCreateAndAssign}
            className="mt-2 flex items-center gap-1.5 border-t border-slate-800 pt-2"
          >
            <input
              type="text"
              value={newGroupName}
              onChange={(e) => setNewGroupName(e.target.value)}
              placeholder="新建分组并归入..."
              className="min-w-0 flex-1 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy || !newGroupName.trim()}
              className="keep-white shrink-0 rounded-md bg-indigo-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-indigo-500 disabled:opacity-40"
            >
              添加
            </button>
          </form>
        </div>
      )}
    </div>
  );
}

/**
 * Full 2-column Group Management Modal:
 * Left: Create, color-tag, inline rename, reorder (up/down), delete custom groups.
 * Right: Batch shuttle checklist to assign/unassign any watchlist stock to the selected group in 1 click.
 */
export function GroupManagerModal({
  open,
  initialFocusGroup,
  groups,
  watchlist,
  onClose,
  onChanged,
  onSelectActiveGroup,
}: {
  open: boolean;
  initialFocusGroup?: string;
  groups: WatchlistGroup[];
  watchlist: WatchlistItem[];
  onClose: () => void;
  onChanged: () => Promise<void>;
  onSelectActiveGroup: (groupName: string) => void;
}) {
  const [selectedGroup, setSelectedGroup] = useState<string>("");
  const [newName, setNewName] = useState("");
  const [newColor, setNewColor] = useState<GroupColorId>("indigo");

  const [editingGroup, setEditingGroup] = useState<string | null>(null);
  const [renameText, setRenameText] = useState("");
  const [filterStockText, setFilterStockText] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (
      initialFocusGroup &&
      initialFocusGroup !== "__ALL__" &&
      initialFocusGroup !== "__BUY_ZONE__" &&
      groups.some((g) => g.name === initialFocusGroup)
    ) {
      setSelectedGroup(initialFocusGroup);
    } else if (groups.length > 0 && !groups.some((g) => g.name === selectedGroup)) {
      setSelectedGroup(groups[0].name);
    }
  }, [open, initialFocusGroup, groups, selectedGroup]);

  const activeGroupObj = groups.find((g) => g.name === selectedGroup) || groups[0];

  const filteredWatchlist = useMemo(() => {
    const q = filterStockText.trim().toLowerCase();
    if (!q) return watchlist;
    return watchlist.filter(
      (it) =>
        it.symbol.toLowerCase().includes(q) ||
        it.name.toLowerCase().includes(q)
    );
  }, [watchlist, filterStockText]);

  if (!open) return null;

  const handleCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newName.trim();
    if (!clean) return;
    setBusy(true);
    try {
      await apiFetch("/api/market/groups", {
        method: "POST",
        body: JSON.stringify({ name: clean, color: newColor }),
      });
      setNewName("");
      await onChanged();
      setSelectedGroup(clean);
    } catch (err) {
      alert(err instanceof Error ? err.message : "创建分组失败");
    } finally {
      setBusy(false);
    }
  };

  const handleRenameSubmit = async (oldName: string) => {
    const clean = renameText.trim();
    setEditingGroup(null);
    if (!clean || clean === oldName) return;
    setBusy(true);
    try {
      await apiFetch(`/api/market/groups/${encodeURIComponent(oldName)}`, {
        method: "PUT",
        body: JSON.stringify({ new_name: clean }),
      });
      await onChanged();
      setSelectedGroup(clean);
      onSelectActiveGroup(clean);
    } catch (err) {
      alert(err instanceof Error ? err.message : "重命名失败");
    } finally {
      setBusy(false);
    }
  };

  const handleChangeGroupColor = async (grpName: string, color: GroupColorId) => {
    setBusy(true);
    try {
      await apiFetch(`/api/market/groups/${encodeURIComponent(grpName)}`, {
        method: "PUT",
        body: JSON.stringify({ color }),
      });
      await onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleReorder = async (index: number, delta: -1 | 1) => {
    const targetIdx = index + delta;
    if (targetIdx < 0 || targetIdx >= groups.length) return;
    const names = groups.map((g) => g.name);
    const [moved] = names.splice(index, 1);
    names.splice(targetIdx, 0, moved);
    setBusy(true);
    try {
      await apiFetch("/api/market/groups/reorder", {
        method: "PUT",
        body: JSON.stringify({ names }),
      });
      await onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteGroup = async (grpName: string) => {
    setBusy(true);
    try {
      await apiFetch(`/api/market/groups/${encodeURIComponent(grpName)}`, {
        method: "DELETE",
      });
      await onChanged();
      onSelectActiveGroup("__ALL__");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleMember = async (item: WatchlistItem, targetGrp: string) => {
    const cur = getItemGroups(item);
    const isMember = cur.includes(targetGrp);
    const next = isMember ? cur.filter((g) => g !== targetGrp) : [...cur, targetGrp];
    setBusy(true);
    try {
      await apiFetch(`/api/market/watchlist/${encodeURIComponent(item.symbol)}/groups`, {
        method: "PUT",
        body: JSON.stringify({ groups: next.length > 0 ? next : ["默认自选"] }),
      });
      await onChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleBatchMembers = async (targetGrp: string, symbols: string[]) => {
    setBusy(true);
    try {
      await apiFetch(`/api/market/groups/${encodeURIComponent(targetGrp)}`, {
        method: "PUT",
        body: JSON.stringify({ member_symbols: symbols }),
      });
      await onChanged();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[85vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-700/90 bg-slate-900 shadow-2xl"
      >
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
              <FolderCog className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-white">
                自定义股票分类与成分股批量管理
              </h3>
              <p className="text-[11px] text-slate-400">
                支持一只股票同时归属多个自定义分类（如“港股科技”+“核心重仓”），删除分类不会丢失自选股与估值锚点
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Modal Body: 2 Columns */}
        <div className="grid min-h-0 flex-1 grid-cols-1 divide-y divide-slate-800 md:grid-cols-12 md:divide-x md:divide-y-0">
          {/* Left Column: Create, Reorder, Rename, Recolor, Delete Groups */}
          <div className="flex min-h-0 flex-col p-4 md:col-span-5">
            <form onSubmit={handleCreateGroup} className="mb-3 space-y-2">
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="输入新分类名称 (如 核心持仓、半导体)..."
                  className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busy || !newName.trim()}
                  className="keep-white inline-flex shrink-0 items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
                >
                  <FolderPlus className="h-3.5 w-3.5" />
                  新建
                </button>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-slate-400">
                <span>标签配色:</span>
                {GROUP_COLOR_OPTIONS.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setNewColor(c.id)}
                    className={`flex h-4 w-4 items-center justify-center rounded-full ${c.dotCls} ${
                      newColor === c.id ? "ring-2 ring-white ring-offset-1 ring-offset-slate-900" : "opacity-65 hover:opacity-100"
                    }`}
                    title={c.label}
                  />
                ))}
              </div>
            </form>

            <div className="mb-1.5 text-[11px] font-medium text-slate-400">
              当前全部分类（点击右侧可批量勾选股票）
            </div>

            <div className="min-h-[220px] flex-1 space-y-1.5 overflow-y-auto pr-1">
              {groups.map((grp, idx) => {
                const isActive = activeGroupObj?.name === grp.name;
                const isEditing = editingGroup === grp.name;
                const cm = getGroupColorMeta(grp.color);

                return (
                  <div
                    key={grp.name}
                    onClick={() => setSelectedGroup(grp.name)}
                    className={`cursor-pointer rounded-xl border p-2.5 text-xs transition ${
                      isActive
                        ? "border-indigo-500 bg-indigo-950/30"
                        : "border-slate-800 bg-slate-950/50 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex min-w-0 flex-1 items-center gap-2">
                        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${cm.dotCls}`} />
                        {isEditing ? (
                          <input
                            type="text"
                            autoFocus
                            value={renameText}
                            onChange={(e) => setRenameText(e.target.value)}
                            onBlur={() => handleRenameSubmit(grp.name)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") handleRenameSubmit(grp.name);
                              if (e.key === "Escape") setEditingGroup(null);
                            }}
                            onClick={(e) => e.stopPropagation()}
                            className="w-full rounded border border-indigo-500 bg-slate-950 px-1.5 py-0.5 text-xs text-white focus:outline-none"
                          />
                        ) : (
                          <span className="truncate font-semibold text-white">{grp.name}</span>
                        )}
                        <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          {grp.stock_count}
                        </span>
                      </div>

                      <div
                        className="flex shrink-0 items-center gap-0.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          disabled={idx === 0 || busy}
                          onClick={() => handleReorder(idx, -1)}
                          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-25"
                          title="上移顺序"
                        >
                          <ArrowUp className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          disabled={idx === groups.length - 1 || busy}
                          onClick={() => handleReorder(idx, 1)}
                          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-25"
                          title="下移顺序"
                        >
                          <ArrowDown className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingGroup(grp.name);
                            setRenameText(grp.name);
                          }}
                          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-indigo-300"
                          title="重命名分类"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        {!(grp.name === "默认自选" && groups.length === 1) && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleDeleteGroup(grp.name)}
                            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-red-400"
                            title="删除分类（保留自选股）"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    </div>

                    {isActive && (
                      <div
                        className="mt-2 flex items-center justify-between border-t border-slate-800/80 pt-2 text-[11px]"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="text-slate-400">配色:</span>
                          {GROUP_COLOR_OPTIONS.map((c) => (
                            <button
                              key={c.id}
                              type="button"
                              onClick={() => handleChangeGroupColor(grp.name, c.id)}
                              className={`h-3.5 w-3.5 rounded-full ${c.dotCls} ${
                                grp.color === c.id ? "ring-2 ring-white" : "opacity-55 hover:opacity-100"
                              }`}
                            />
                          ))}
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            onSelectActiveGroup(grp.name);
                            onClose();
                          }}
                          className="font-medium text-indigo-400 hover:underline"
                        >
                          切换看盘至此组 →
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right Column: Batch Stock Shuttle for Selected Group */}
          <div className="flex min-h-0 flex-col p-4 md:col-span-7">
            {activeGroupObj ? (
              <>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs">
                    <span className="text-slate-400">点击股票快速移入/移出：</span>
                    <strong className="ml-1 text-white">「{activeGroupObj.name}」</strong>
                    <span className="ml-1.5 font-mono text-[11px] text-indigo-300">
                      (已选 {activeGroupObj.stock_count} / {watchlist.length})
                    </span>
                  </div>

                  <div className="flex items-center gap-2 text-[11px]">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        handleBatchMembers(
                          activeGroupObj.name,
                          watchlist.map((w) => w.symbol)
                        )
                      }
                      className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-slate-300 hover:text-white"
                    >
                      全选归入
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleBatchMembers(activeGroupObj.name, [])}
                      className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-slate-300 hover:text-white"
                    >
                      清空本组
                    </button>
                  </div>
                </div>

                <div className="relative mb-2.5">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                  <input
                    type="text"
                    value={filterStockText}
                    onChange={(e) => setFilterStockText(e.target.value)}
                    placeholder="在已有自选池中筛选代码或名称..."
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-3 text-xs text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
                  />
                </div>

                <div className="grid min-h-[240px] flex-1 grid-cols-1 content-start gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
                  {filteredWatchlist.map((item) => {
                    const itemGroups = getItemGroups(item);
                    const inGroup = itemGroups.includes(activeGroupObj.name);
                    return (
                      <button
                        key={item.symbol}
                        type="button"
                        disabled={busy}
                        onClick={() => handleToggleMember(item, activeGroupObj.name)}
                        className={`flex items-center justify-between rounded-xl border px-3 py-2 text-left text-xs transition ${
                          inGroup
                            ? "border-indigo-500/70 bg-indigo-950/30"
                            : "border-slate-800 bg-slate-950/40 hover:border-slate-700"
                        }`}
                      >
                        <div className="min-w-0 pr-2">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate font-semibold text-white">{item.name}</span>
                            <span className="font-mono text-[11px] text-slate-400">
                              {item.symbol}
                            </span>
                          </div>
                          <div className="mt-0.5 truncate text-[10px] text-slate-400">
                            当前所属: {itemGroups.join("、")}
                          </div>
                        </div>
                        <span
                          className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                            inGroup
                              ? "border-indigo-500 bg-indigo-600 text-white"
                              : "border-slate-700 bg-slate-900 text-slate-500"
                          }`}
                        >
                          {inGroup ? (
                            <Check className="keep-white h-3.5 w-3.5" />
                          ) : (
                            <Plus className="h-3 w-3" />
                          )}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </>
            ) : (
              <div className="py-12 text-center text-xs text-slate-400">
                请先在左侧新建一个自定义分类
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
