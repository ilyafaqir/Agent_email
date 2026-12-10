import { useState } from 'react';
import { motion } from 'framer-motion';
import { useSceneTimer } from '@/lib/video';
import { SceneShell, Kicker, C } from './ui';

const KPI = [
  { v: '1 284', l: 'candidatures envoyées' },
  { v: '23', l: 'réponses Arbeitgeber' },
  { v: '97,6 %', l: 'emails délivrés' },
  { v: '12', l: 'clients actifs' },
];

export function OutroScene() {
  const [logo, setLogo] = useState(false);
  useSceneTimer([{ time: 2200, callback: () => setLogo(true) }]);
  return (
    <SceneShell>
      <Kicker n="05" label="HISTORIQUE · TABLEAU DE BORD" />
      <div className="absolute grid grid-cols-4" style={{ left: '5vw', right: '5vw', top: '16vw', gap: '1.5vw' }}>
        {KPI.map((k, i) => (
          <motion.div key={k.l} style={{ borderTop: `3px solid ${i === 1 ? C.red : C.ink}`, paddingTop: '1.2vw' }}
            initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ delay: 0.2 + i * 0.12, duration: 0.6, ease: [0.16, 1, 0.3, 1] }}>
            <div className="serif" style={{ fontSize: '6vw', color: i === 1 ? C.red : C.ink, lineHeight: 1 }}>{k.v}</div>
            <div className="mono" style={{ fontSize: '1.1vw', color: C.soft, marginTop: '0.6vw' }}>{k.l}</div>
          </motion.div>
        ))}
      </div>
      <motion.div className="absolute inset-0 flex flex-col items-center justify-center" style={{ background: C.ink }}
        initial={{ clipPath: 'circle(0% at 80% 20%)' }} animate={{ clipPath: logo ? 'circle(150% at 80% 20%)' : 'circle(0% at 80% 20%)' }} transition={{ duration: 0.9, ease: [0.7, 0, 0.2, 1] }}>
        <motion.div className="serif" style={{ fontSize: '10vw', color: C.paper, lineHeight: 1 }} initial={{ opacity: 0, y: 30 }} animate={{ opacity: logo ? 1 : 0, y: logo ? 0 : 30 }} transition={{ delay: 0.45, duration: 0.7 }}>
          Bewerbung<span style={{ fontStyle: 'italic', color: C.red }}>Hub</span>
        </motion.div>
        <motion.div className="mono" style={{ fontSize: '1.4vw', color: C.ochre, marginTop: '2vw', letterSpacing: '0.15em' }} initial={{ opacity: 0 }} animate={{ opacity: logo ? 1 : 0 }} transition={{ delay: 0.9 }}>
          CANDIDATURES MULTI-CLIENTS, ENVOYÉES AVEC MÉTHODE.
        </motion.div>
      </motion.div>
    </SceneShell>
  );
}
