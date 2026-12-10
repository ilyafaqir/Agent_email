import { useState } from 'react';
import { motion } from 'framer-motion';
import { useSceneTimer } from '@/lib/video';
import { SceneShell, Kicker, Words, C } from './ui';

const DOCS = ['Lebenslauf_CV.pdf', 'Anschreiben.pdf', 'Diplome.pdf', 'Zertifikate.pdf'];
const LINES = [
  { t: 'karriere@siemens.com', s: 'ok' }, { t: 'jobs@bosch.de', s: 'ok' }, { t: 'karriere@siemens.com', s: 'dup' },
  { t: 'bewerbung@zalando.de', s: 'ok' }, { t: 'hr@dhl..com', s: 'bad' }, { t: 'personal@otto.de', s: 'ok' }, { t: 'jobs@bosch.de', s: 'dup' },
];

export function DocsScene() {
  const [phase, setPhase] = useState(0);
  const [count, setCount] = useState(0);
  useSceneTimer([
    { time: 1700, callback: () => setPhase(1) },
    { time: 2600, callback: () => setPhase(2) },
    ...Array.from({ length: 12 }, (_, i) => ({ time: 2700 + i * 90, callback: () => setCount(Math.round(((i + 1) / 12) * 231)) })),
  ]);
  return (
    <SceneShell>
      <Kicker n="02" label="DOCUMENTS PDF · LISTES TXT" />
      <div className="absolute" style={{ left: '5vw', top: '9vw' }}>
        <Words text="Le dossier," delay={0.2} style={{ fontSize: '4.6vw', color: C.ink }} />
        <Words text="puis les adresses." delay={0.45} italicIdx={[2]} style={{ fontSize: '4.6vw', color: C.ink }} />
      </div>
      {DOCS.map((d, i) => (
        <motion.div key={d} className="absolute" style={{ left: '6vw', top: '22vw', width: '15vw', height: '19vw', background: '#FBF7EE', border: `1.5px solid ${C.ink}`, borderRadius: '0.5vw', padding: '1.2vw', transformOrigin: 'bottom left' }}
          initial={{ y: '30vw', rotate: 0 }} animate={{ y: 0, x: `${i * 8.5}vw`, rotate: -6 + i * 4 }} transition={{ delay: 0.5 + i * 0.12, type: 'spring', stiffness: 100, damping: 15 }}>
          <div className="mono" style={{ fontSize: '0.8vw', background: C.red, color: C.paper, display: 'inline-block', padding: '0.2vw 0.5vw' }}>PDF</div>
          {[80, 60, 90, 50, 70, 40].map((w, k) => <div key={k} style={{ height: '0.5vw', width: `${w}%`, background: C.muted, marginTop: '1vw' }} />)}
          <div className="mono absolute" style={{ bottom: '1vw', fontSize: '0.85vw', color: C.ink }}>{d}</div>
        </motion.div>
      ))}
      <motion.div className="absolute mono" style={{ right: '5vw', top: '7vw', width: '38vw', height: '36vw', background: C.ink, color: C.paper, borderRadius: '0.8vw', padding: '1.8vw', fontSize: '1.2vw' }}
        initial={{ x: '50vw' }} animate={{ x: 0 }} transition={{ delay: 0.8, type: 'spring', stiffness: 90, damping: 17 }}>
        <div style={{ opacity: 0.55, marginBottom: '1.2vw' }}>arbeitgeber_berlin.txt → regex</div>
        {LINES.map((l, i) => (
          <motion.div key={i} className="flex justify-between" style={{ padding: '0.45vw 0', borderBottom: '1px solid #ffffff15' }}
            initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 1.0 + i * 0.1 }}>
            <span style={{ textDecoration: phase >= 1 && l.s !== 'ok' ? 'line-through' : 'none', opacity: phase >= 1 && l.s !== 'ok' ? 0.4 : 1, transition: 'opacity .3s' }}>{l.t}</span>
            {phase >= 1 && <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} style={{ color: l.s === 'ok' ? C.ochre : C.red }}>{l.s === 'ok' ? 'valide' : l.s === 'dup' ? 'doublon' : 'invalide'}</motion.span>}
          </motion.div>
        ))}
        <motion.div className="flex gap-[2vw]" style={{ marginTop: '1.6vw' }} animate={{ opacity: phase >= 2 ? 1 : 0 }}>
          <div><div style={{ fontSize: '2.8vw', color: C.ochre }}>{count}</div><div style={{ fontSize: '0.85vw', opacity: 0.6 }}>VALIDES</div></div>
          <div><div style={{ fontSize: '2.8vw', color: C.red }}>17</div><div style={{ fontSize: '0.85vw', opacity: 0.6 }}>DOUBLONS</div></div>
          <div><div style={{ fontSize: '2.8vw' }}>248</div><div style={{ fontSize: '0.85vw', opacity: 0.6 }}>TROUVÉES</div></div>
        </motion.div>
      </motion.div>
    </SceneShell>
  );
}
