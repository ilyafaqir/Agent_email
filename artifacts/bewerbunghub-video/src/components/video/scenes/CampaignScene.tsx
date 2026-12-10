import { useState } from 'react';
import { motion } from 'framer-motion';
import { useSceneTimer } from '@/lib/video';
import { SceneShell, Kicker, Words, Envelope, C } from './ui';

const STEPS = ['Client', 'Liste', 'Modèle', 'Documents', 'Lancement'];

export function CampaignScene() {
  const [step, setStep] = useState(0);
  const [sent, setSent] = useState(0);
  const [state, setState] = useState<'EN COURS' | 'PAUSE' | 'REPRISE'>('EN COURS');
  useSceneTimer([
    ...STEPS.map((_, i) => ({ time: 300 + i * 260, callback: () => setStep(i + 1) })),
    ...Array.from({ length: 14 }, (_, i) => ({ time: 1800 + i * 110, callback: () => setSent(Math.round(((i + 1) / 14) * 96)) })),
    { time: 3400, callback: () => setState('PAUSE') },
    { time: 4000, callback: () => setState('REPRISE') },
    ...Array.from({ length: 6 }, (_, i) => ({ time: 4100 + i * 120, callback: () => setSent(96 + Math.round(((i + 1) / 6) * 46)) })),
  ]);
  const pct = (sent / 231) * 100;
  return (
    <SceneShell bg={C.ink}>
      <Kicker n="04" label="CAMPAGNE · 5 ÉTAPES" />
      <div className="absolute" style={{ left: '5vw', top: '9vw', color: C.paper }}>
        <Words text="On lance." delay={0.1} italicIdx={[1]} style={{ fontSize: '7vw' }} />
      </div>
      <div className="absolute flex" style={{ left: '5vw', right: '5vw', top: '20vw', gap: '1vw' }}>
        {STEPS.map((s, i) => (
          <div key={s} className="flex-1" style={{ color: C.paper }}>
            <motion.div style={{ height: '0.5vw', background: C.red, transformOrigin: 'left' }} initial={{ scaleX: 0 }} animate={{ scaleX: step > i ? 1 : 0 }} transition={{ duration: 0.3 }} />
            <div className="mono" style={{ fontSize: '1vw', marginTop: '0.8vw', opacity: step > i ? 1 : 0.35 }}>0{i + 1}</div>
            <div style={{ fontSize: '1.6vw', opacity: step > i ? 1 : 0.35 }}>{s}</div>
          </div>
        ))}
      </div>
      <div className="absolute mono" style={{ left: '5vw', top: '30vw', width: '50vw', color: C.paper }}>
        <div className="flex items-end gap-[2vw]">
          <div style={{ fontSize: '7vw', lineHeight: 1, color: C.ochre }}>{sent}</div>
          <div style={{ fontSize: '1.3vw', paddingBottom: '1vw', opacity: 0.7 }}>/ 231 envoyés · délai 45 s · max 150/jour</div>
        </div>
        <div style={{ marginTop: '1.4vw', height: '0.8vw', background: '#ffffff1a', borderRadius: '1vw', overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${pct}%`, background: C.ochre, transition: 'width .12s linear' }} />
        </div>
      </div>
      <motion.div key={state} className="absolute mono" style={{ right: '5vw', top: '9vw', fontSize: '1.4vw', padding: '0.9vw 1.6vw', border: `2px solid ${state === 'PAUSE' ? C.red : C.ochre}`, color: state === 'PAUSE' ? C.red : C.ochre, borderRadius: '3vw' }}
        initial={{ scale: 1.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: 'spring', stiffness: 300, damping: 15 }}>
        ● {state}
      </motion.div>
      {Array.from({ length: 5 }, (_, i) => (
        <motion.div key={i} className="absolute" style={{ left: '62vw', top: `${29 + (i % 3) * 4}vw` }}
          initial={{ x: 0, opacity: 0 }} animate={{ x: ['0vw', '40vw'], opacity: [0, 1, 0] }} transition={{ delay: 1.8 + i * 0.55, duration: 1.4, ease: 'easeIn' }}>
          <Envelope w={7} color={C.paper} />
        </motion.div>
      ))}
    </SceneShell>
  );
}
