import React, { useEffect, useRef, useState } from 'react';
import { api } from '../lib/api';

interface Props {
  filePath: string;
  label?: string;
}

export const AudioPlayer: React.FC<Props> = ({ filePath, label }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [exportMsg, setExportMsg] = useState('');
  const src = api.streamUrl(filePath);

  useEffect(() => {
    let cancelled = false;
    const drawWaveform = async () => {
      try {
        const resp = await fetch(src);
        const buf = await resp.arrayBuffer();
        const ctx = new AudioContext();
        const decoded = await ctx.decodeAudioData(buf);
        const data = decoded.getChannelData(0);
        if (cancelled || !canvasRef.current) return;
        const canvas = canvasRef.current;
        const c = canvas.getContext('2d');
        if (!c) return;
        const { width, height } = canvas;
        c.clearRect(0, 0, width, height);
        c.fillStyle = '#38bdf8';
        const step = Math.max(1, Math.floor(data.length / width));
        for (let i = 0; i < width; i++) {
          let min = 1.0;
          let max = -1.0;
          for (let j = 0; j < step; j++) {
            const v = data[i * step + j] || 0;
            if (v < min) min = v;
            if (v > max) max = v;
          }
          const y = ((1 + min) * height) / 2;
          const h = Math.max(1, ((max - min) * height) / 2);
          c.fillRect(i, y, 1, h);
        }
        await ctx.close();
      } catch {
        // Waveform preview optional if browser cannot decode format
      }
    };
    if (filePath) drawWaveform();
    return () => {
      cancelled = true;
    };
  }, [filePath, src]);

  const handleExport = async (fmt: 'wav' | 'mp3' | 'flac') => {
    try {
      setExportMsg(`Exporting ${fmt.toUpperCase()}...`);
      const res = await api.exportAudio(filePath, fmt);
      setExportMsg(`Saved: ${res.output_path}`);
    } catch (e: any) {
      setExportMsg(`Export error: ${e.message}`);
    }
  };

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
      {label && <div className="text-sm font-semibold text-slate-200">{label}</div>}
      <canvas ref={canvasRef} width={640} height={64} className="w-full h-16 rounded bg-slate-950" />
      <audio controls src={src} className="w-full" />
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-slate-400">Export:</span>
        {(['wav', 'mp3', 'flac'] as const).map((fmt) => (
          <button
            key={fmt}
            onClick={() => handleExport(fmt)}
            className="px-2.5 py-1 rounded bg-slate-800 hover:bg-indigo-600 text-slate-200 transition"
          >
            {fmt.toUpperCase()}
          </button>
        ))}
        <a
          href={src}
          download
          className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white transition"
        >
          Download Original
        </a>
        {exportMsg && <span className="text-sky-400 ml-2 truncate max-w-md">{exportMsg}</span>}
      </div>
    </div>
  );
};
