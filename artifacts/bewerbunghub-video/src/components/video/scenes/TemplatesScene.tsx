import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { useSceneTimer } from '@/lib/video';
import { SceneShell, Kicker, Words, C } from './ui';

const T = {
  DE: { s: 'Bewerbung als', g: 'Sehr geehrte Damen und Herren,', b: 'mit großem Interesse bewerbe ich mich bei', e: 'Mit freundlichen Grüßen' },
  FR: { s: 'Candidature au poste de', g: 'Madame, Monsieur,', b: "c'est avec un vif intérêt que je postule chez", e: 'Cordialement' },
  EN: { s: 'Application for', g: 'Dear Hiring Team,', b: 'I am writing to apply for a position at', e: 'Kind regards' },
};
type L = keyof typeof T;

function V({ v, val, filled }: { v: string; val: string; filled: boolean }) {
  return (
    <span className="mono" style={{ background: filled ? 'transparent' : C.ochre, color: filled ? C.red : C.ink, padding: '0 0.3vw', borderRadius: '0.2vw', fontSize: '0.85em', transition: 'all .3s' }}>
      {filled ? val : `{{${v}}}`}
    </span>
  );
}

export function TemplatesScene() {
  const [lang, setLang] = useState<L>('DE');
  const [filled, setFilled] = useState(false);
  useSceneTimer([
    { time: 1600, callback: () => setFilled(true) },
    { time: 2600, callback: () => setLang('FR') },
    { time: 3800, callback: () => setLang('EN') },
  ]);
  const t = T[lang];
  return (
    <SceneShell>
      <Kicker n="03" label="MODÈLES D'EMAILS · DE / FR / EN" />
      <div className="absolute" style={{ left: '5vw', top: '13vw', width: '34vw' }}>
        <Words text="Une lettre." delay={0.2} style={{ fontSize: '6.4vw', color: C.ink }} />
        <Words text="Trois langues." delay={0.5} italicIdx={[1]} style={{ fontSize: '6.4vw', color: C.ink }} />
        <motion.p style={{ fontSize: '1.45vw', color: C.soft, marginTop: '2vw', lineHeight: 1.4 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.1 }}>
          Variables dynamiques remplies pour chaque employeur, chaque client.
        </motion.p>
      </div>
      <motion.div className="absolute" style={{ left: '44vw', top: '7vw', width: '50vw', background: '#FBF7EE', border: `1.5px solid ${C.ink}`, borderRadius: '0.8vw', overflow: 'hidden', boxShadow: '1.2vw 1.2vw 0 ' + C.ink }}
        initial={{ y: '45vw', rotate: 4 }} animate={{ y: 0, rotate: -1 }} transition={{ delay: 0.3, type: 'spring', stiffness: 80, damping: 15 }}>
        <div className="flex mono" style={{ borderBottom: `1.5px solid ${C.ink}`, fontSize: '1.1vw' }}>
          {(Object.keys(T) as L[]).map((k) => (
            <div key={k} style={{ padding: '0.9vw 2vw', background: k === lang ? C.ink : 'transparent', color: k === lang ? C.paper : C.ink, transition: 'all .25s' }}>{k}</div>
          ))}
          <div className="flex-1" />
          <div style={{ padding: '0.9vw 1.5vw', opacity: 0.5 }}>À : karriere@siemens.com</div>
        </div>
        <AnimatePresence mode="wait">
          <motion.div key={lang} style={{ padding: '2vw 2.4vw', fontSize: '1.5vw', color: C.ink, lineHeight: 1.7 }}
            initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -16 }} transition={{ duration: 0.28 }}>
            <div style={{ fontWeight: 600, marginBottom: '1vw' }}>{t.s} <V v="poste" val="Elektroniker (m/w/d)" filled={filled} /></div>
            <div>{t.g}</div>
            <div>{t.b} <V v="entreprise" val="Siemens AG" filled={filled} />.</div>
            <div style={{ marginTop: '1.2vw', opacity: 0.4 }}>— — — — — — — — — — — — — —</div>
            <div style={{ marginTop: '1vw' }}>{t.e},<br /><V v="nom" val="Lukas Ferreira" filled={filled} /></div>
            <div className="mono" style={{ marginTop: '1vw', fontSize: '0.95vw', color: C.soft }}>+ Lebenslauf_CV.pdf · Anschreiben.pdf</div>
          </motion.div>
        </AnimatePresence>
      </motion.div>
    </SceneShell>
  );
}
