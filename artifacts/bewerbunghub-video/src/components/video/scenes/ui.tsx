import { motion } from 'framer-motion';
import type { ReactNode } from 'react';

export const C = { paper: '#F2ECDF', ink: '#15203B', red: '#E4482D', ochre: '#E2AE3B', muted: '#E7DFCE', soft: '#4A5470', green: '#2F7A5B' };

export function SceneShell({ children, bg = C.paper }: { children: ReactNode; bg?: string }) {
  return (
    <motion.div
      className="absolute inset-0 paper-grain overflow-hidden"
      style={{ background: bg }}
      initial={{ clipPath: 'inset(0 0 0 100%)' }}
      animate={{ clipPath: 'inset(0 0 0 0%)' }}
      exit={{ opacity: 0, x: '-6vw', transition: { duration: 0.45, ease: [0.7, 0, 0.84, 0] } }}
      transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
    >
      {children}
    </motion.div>
  );
}

export function Kicker({ n, label, delay = 0.2 }: { n: string; label: string; delay?: number }) {
  return (
    <motion.div className="mono absolute flex items-center gap-[1vw]" style={{ left: '5vw', top: '4.5vw', fontSize: '1.1vw', color: C.soft, letterSpacing: '0.2em' }}
      initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay, duration: 0.5 }}>
      <span style={{ color: C.red }}>{n}</span><span style={{ width: '3vw', height: 1, background: C.soft }} />{label}
    </motion.div>
  );
}

export function Words({ text, delay = 0, step = 0.09, style, italicIdx = [] as number[] }: { text: string; delay?: number; step?: number; style?: React.CSSProperties; italicIdx?: number[] }) {
  return (
    <div className="serif" style={{ lineHeight: 0.95, ...style }}>
      {text.split(' ').map((w, i) => (
        <span key={i} className="inline-block overflow-hidden align-bottom" style={{ marginRight: '0.22em', paddingBottom: '0.08em' }}>
          <motion.span className="inline-block" style={{ fontStyle: italicIdx.includes(i) ? 'italic' : 'normal', color: italicIdx.includes(i) ? C.red : undefined }}
            initial={{ y: '110%' }} animate={{ y: 0 }} transition={{ delay: delay + i * step, duration: 0.7, ease: [0.16, 1, 0.3, 1] }}>{w}</motion.span>
        </span>
      ))}
    </div>
  );
}

export function Envelope({ w = 14, color = C.paper, stroke = C.ink }: { w?: number; color?: string; stroke?: string }) {
  return (
    <svg viewBox="0 0 140 90" style={{ width: `${w}vw`, display: 'block' }}>
      <rect x="2" y="2" width="136" height="86" rx="4" fill={color} stroke={stroke} strokeWidth="2.5" />
      <path d="M4 6 L70 52 L136 6" fill="none" stroke={stroke} strokeWidth="2.5" />
      <rect x="108" y="10" width="22" height="26" fill="none" stroke={C.red} strokeWidth="2" strokeDasharray="3 2" />
    </svg>
  );
}
