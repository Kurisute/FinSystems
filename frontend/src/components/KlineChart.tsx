"use client";

import React, { useEffect, useRef } from "react";
import { ColorType, createChart, IChartApi, SeriesMarker, Time } from "lightweight-charts";
import { KlineBar, MacroMarker } from "@/lib/api";
import { useSettings } from "@/lib/settings-context";

interface KlineChartProps {
  bars: KlineBar[];
  macroMarkers?: MacroMarker[];
  showMacroMarkers?: boolean;
  targetBuyPrice?: number | null;
  intrinsicValue?: number | null;
}

function calcSMA(bars: KlineBar[], period: number): Array<{ time: Time; value: number }> {
  const out: Array<{ time: Time; value: number }> = [];
  let sum = 0;
  for (let i = 0; i < bars.length; i++) {
    sum += bars[i].close;
    if (i >= period) sum -= bars[i - period].close;
    if (i >= period - 1) {
      out.push({
        time: bars[i].trade_date as Time,
        value: Number((sum / period).toFixed(3)),
      });
    }
  }
  return out;
}

export default function KlineChart({
  bars,
  macroMarkers = [],
  showMacroMarkers = true,
  targetBuyPrice,
  intrinsicValue,
}: KlineChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const { resolvedTheme, settings } = useSettings();
  const isLight = resolvedTheme === "light";
  const isIntlColor = settings.ui.up_down_color === "intl";

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const upHex = isIntlColor ? "#10b981" : "#ef4444";
    const downHex = isIntlColor ? "#ef4444" : "#10b981";
    const upVolRgba = isIntlColor ? "rgba(16, 185, 129, 0.45)" : "rgba(239, 68, 68, 0.48)";
    const downVolRgba = isIntlColor ? "rgba(239, 68, 68, 0.45)" : "rgba(16, 185, 129, 0.48)";

    const initWidth = Math.max(280, el.clientWidth);
    const initHeight = Math.max(320, el.clientHeight);

    const chart = createChart(el, {
      width: initWidth,
      height: initHeight,
      layout: {
        background: { type: ColorType.Solid, color: isLight ? "#ffffff" : "#0b1120" },
        textColor: isLight ? "#475569" : "#94a3b8",
        fontSize: 12,
      },
      grid: {
        vertLines: { color: isLight ? "rgba(226, 232, 240, 0.85)" : "rgba(30, 41, 59, 0.55)" },
        horzLines: { color: isLight ? "rgba(226, 232, 240, 0.85)" : "rgba(30, 41, 59, 0.55)" },
      },
      rightPriceScale: {
        borderColor: isLight ? "#cbd5e1" : "#1e293b",
        scaleMargins: { top: 0.08, bottom: 0.24 },
      },
      timeScale: {
        borderColor: isLight ? "#cbd5e1" : "#1e293b",
        timeVisible: false,
      },
      crosshair: {
        mode: 0,
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: upHex,
      downColor: downHex,
      borderUpColor: upHex,
      borderDownColor: downHex,
      wickUpColor: upHex,
      wickDownColor: downHex,
    });

    const ma5Series = chart.addLineSeries({
      color: "#f59e0b",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    const ma20Series = chart.addLineSeries({
      color: "#0284c7",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    const ma60Series = chart.addLineSeries({
      color: "#9333ea",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const volSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "vol",
    });
    chart.priceScale("vol").applyOptions({
      scaleMargins: { top: 0.78, bottom: 0 },
    });

    if (bars.length > 0) {
      candleSeries.setData(
        bars.map((b) => ({
          time: b.trade_date as Time,
          open: b.open,
          high: b.high,
          low: b.low,
          close: b.close,
        }))
      );
      ma5Series.setData(calcSMA(bars, 5));
      ma20Series.setData(calcSMA(bars, 20));
      ma60Series.setData(calcSMA(bars, 60));

      volSeries.setData(
        bars.map((b) => ({
          time: b.trade_date as Time,
          value: b.volume,
          color: b.close >= b.open ? upVolRgba : downVolRgba,
        }))
      );

      if (showMacroMarkers && macroMarkers.length > 0) {
        const sortedMarkers: SeriesMarker<Time>[] = [...macroMarkers]
          .sort((a, b) => a.trade_date.localeCompare(b.trade_date))
          .map((m) => ({
            time: m.trade_date as Time,
            position: "aboveBar",
            color: m.region === "US" ? "#3b82f6" : "#d97706",
            shape: "arrowDown",
            text: `${m.region === "US" ? "美" : "中"}:${m.category === "FOMC" ? "FOMC" : m.category === "RATE_DECISION" ? "LPR" : "通胀"}`,
          }));
        candleSeries.setMarkers(sortedMarkers);
      }

      if (intrinsicValue && intrinsicValue > 0) {
        candleSeries.createPriceLine({
          price: intrinsicValue,
          color: "#6366f1",
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: "DCF内在价值",
        });
      }

      if (targetBuyPrice && targetBuyPrice > 0) {
        candleSeries.createPriceLine({
          price: targetBuyPrice,
          color: "#10b981",
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: "安全边际买点",
        });
      }

      chart.timeScale().fitContent();
    }

    let rafId = 0;
    const ro = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const { width, height } = entry.contentRect;
      if (width <= 0 || height <= 0) return;
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => {
        chart.applyOptions({
          width: Math.floor(width),
          height: Math.max(280, Math.floor(height)),
        });
      });
    });
    ro.observe(el);

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      chart.remove();
    };
  }, [bars, macroMarkers, showMacroMarkers, targetBuyPrice, intrinsicValue, isLight, isIntlColor]);

  return (
    <div className="flex h-full min-h-[360px] w-full flex-1 flex-col rounded-xl border border-slate-800 bg-[#0b1120] p-2">
      <div className="mb-1.5 flex shrink-0 flex-wrap items-center gap-4 px-2 text-xs text-slate-400">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-amber-500" /> MA5
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-sky-500" /> MA20
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-purple-500" /> MA60
        </span>
        {intrinsicValue ? (
          <span className="text-indigo-400">--- DCF内在价值: {intrinsicValue.toFixed(2)}</span>
        ) : null}
        {targetBuyPrice ? (
          <span className="text-emerald-400">--- 安全边际买点: {targetBuyPrice.toFixed(2)}</span>
        ) : null}
      </div>
      <div ref={containerRef} className="min-h-[320px] w-full flex-1 overflow-hidden" />
    </div>
  );
}
