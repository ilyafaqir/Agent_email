import { motion } from 'framer-motion';
import { SceneShell, Words, Envelope, C } from './ui';

const ENV = Array.from({ length: 12 }, (_, i) => ({ x: 52 + (i % 4) * 10.5 + (i % 2) * 2, y: 10 + Math.floor(i / 4) * 13 + (i % 3) * 2, r: ((i * 37) % 24) - 12 }));
const NAMES = ['Siemens AG', 'Bosch GmbH', 'Zalando SE', 'DHL Group', 'SAP SE', 'Otto GmbH', 'Henkel', 'BASF', 'Allianz', 'Lidl', 'Adidas', 'Continental'];

export function HookScene() {
  return (
    <SceneShell>
      {ENV.map((e, i) => (
        <motion.div key={i} className="absolute" style={{ left: `${e.x}vw`, top: `${e.y}vw` }}
          initial={{ y: '-60vw', rotate: e.r * 3, opacity: 0 }} animate={{ y: 0, rotate: e.r, opacity: 1 }}
          transition={{ delay: 0.15 + i * 0.06, type: 'spring', stiffness: 120, damping: 14 }}>
          <Envelope w={11} />
          <div className="mono absolute" style={{ left: '1vw', bottom: '1.2vw', fontSize: '0.75vw', color: C.soft }}>{NAMES[i]}</div>
        </motion.div>
      ))}
      <div className="absolute" style={{ left: '5vw', top: '13vw', width: '50vw' }}>
        <motion.div className="mono" style={{ fontSize: '1.2vw', color: C.red, letterSpacing: '0.25em' }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.3 }}>
          BEWERBUNGEN · CANDIDATURES
        </motion.div>
        <Words text="12 clients." delay={0.5} style={{ fontSize: '9.5vw', color: C.ink, marginTop: '1.5vw' }} />
        <Words text="Un seul bureau." delay={1.0} italicIdx={[2]} style={{ fontSize: '9.5vw', color: C.ink }} />
        <motion.p style={{ fontSize: '1.6vw', color: C.soft, marginTop: '2vw', maxWidth: '38vw', lineHeight: 1.35 }} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.9, duration: 0.6 }}>
          Profils, documents, listes d'Arbeitgeber et envois — réunis dans BewerbungHub.
        </motion.p>
      </div>
    </SceneShell>
  );
}
