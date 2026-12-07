'use client';

import { useEffect, useState } from 'react';
import type { RuntimeStage, RuntimeStatus } from '@/lib/runtime-status';

const clockTime = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Shanghai',
});
const STAGES: Record<RuntimeStage, string> = {
  preparing: '正在准备', writing: '正在出题', answering: '模型作答中', judging: '盲评中',
};

function duration(ms: number) {
  const seconds = Math.floor(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} 小时 ${minutes % 60} 分` : minutes ? `${minutes} 分 ${seconds % 60} 秒` : `${seconds} 秒`;
}

export function RuntimePanel({ initial, fake }: { initial: RuntimeStatus; fake: boolean }) {
  const [status, setStatus] = useState(initial);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = async () => {
      try {
        const reply = await fetch('/api/status', { signal: controller.signal, cache: 'no-store' });
        if (!reply.ok) throw new Error('status unavailable');
        const next: RuntimeStatus = await reply.json();
        setStatus(next);
        setUnavailable(false);
      } catch {
        if (!controller.signal.aborted) setUnavailable(true);
      }
    };
    const handle = setInterval(refresh, 12_000);
    return () => {
      clearInterval(handle);
      controller.abort();
    };
  }, []);
  const stage = status.active ? STAGES[status.active.stage] : status.paused ? '已暂停' : '等待下一轮';
  return (
    <div className="runtime-panel" aria-label="实时运行状态">
      <div className="runtime-state">
        <strong>{stage}</strong>
        {unavailable ? <span>状态刷新失败</span> : <span>{fake ? '假模型模式' : '每 12 秒刷新'}</span>}
      </div>
      <dl className="runtime-data">
        <div><dt>今日模型费用估算</dt><dd>{status.cost === null ? '—' : `¥${status.cost.toFixed(3)}`}</dd>
          <small>{status.pricedCalls}/{status.totalCalls} 次属于有刊例价的型号</small></div>
        <div><dt>今日工作时长</dt><dd>{duration(status.workMs + status.inFlightMs)}</dd>
          <small>{status.active ? '含本轮运行时间' : status.last ? `上次结束 ${clockTime.format(status.last)}` : '暂无运行记录'}</small></div>
      </dl>
      <div className="runtime-models">
        <span>当前模型</span>
        {status.active?.models.length ? <ul>{status.active.models.map((model) => <li key={model}>{model}</li>)}</ul> : <span>—</span>}
      </div>
    </div>
  );
}
