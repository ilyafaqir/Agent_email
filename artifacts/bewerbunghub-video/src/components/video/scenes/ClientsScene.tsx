import { useState } from 'react';
import { motion } from 'framer-motion';
import { useSceneTimer } from '@/lib/video';
import { SceneShell, Words, Kicker, C } from './ui';

const CLIENTS = [
  { n: 'Amira Benali', m: 'amira.benali.jobs@gmail.com', r: 'Pflegefachkraft', k: 'gAAAAABm4xQ9vT2k…' },
  { n: 'Lukas Ferreira', m: 'l.ferreira.bewerbung@gmail.com', r: 'Elektroniker', k: 'gAAAAABm4xR7pLz0…' },
  { n: 'Sofiane Moreau', m: 'sofiane.moreau.de@gmail.com', r: 'Koch / Cuisinier', k: 'gAAAAABm4xS2cWq8…' },
];

export function ClientsScene() {
  const [enc, setEnc] = useState(false);
  useSceneTimer([{ time: 2300, callback: () => setEnc(true) }]);
  return (
    <SceneShell>
      <Kicker n="01" label="PROFILS CLIENTS · SMTP GMAIL" />
      <div className="absolute" style={{ left: '5vw', top: '12vw', width: '36vw' }}>
        <Words text="Chaque client, sa boîte." delay={0.3} italicIdx={[3]} style={{ fontSize: '6vw', color: C.ink }} />
        <Words text="Chiffrée." delay={0.9} style={{ fontSize: '6vw', color: C.red, fontStyle: 'italic' }} />
        <motion.p style={{ fontSize: '1.45vw', color: C.soft, marginTop: '2.2vw', lineHeight: 1.4 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.6 }}>
          Mot de passe d'application Gmail chiffré avec Fernet. STARTTLS, port 587. Rien en clair.
        </motion.p>
      </div>
      {CLIENTS.map((c, i) => (
        <motion.div key={c.n} className="absolute" style={{ left: `${46 + i * 3}vw`, top: `${9 + i * 10.5}vw`, width: '42vw', background: i === 1 ? C.ink : '#FBF7EE', color: i === 1 ? C.paper : C.ink, borderRadius: '0.8vw', padding: '1.6vw 2vw', boxShadow: '0 1.2vw 2.4vw -1vw rgba(21,32,59,.35)', border: `1px solid ${C.ink}22` }}
          initial={{ x: '60vw', rotate: 6 }} animate={{ x: 0, rotate: i === 1 ? -1.5 : 1 }} transition={{ delay: 0.4 + i * 0.18, type: 'spring', stiffness: 90, damping: 16 }}>
          <div className="flex items-center gap-[1.2vw]">
            <div className="serif flex items-center justify-center" style={{ width: '4vw', height: '4vw', borderRadius: '50%', background: i === 1 ? C.ochre : C.muted, color: C.ink, fontSize: '1.8vw' }}>{c.n.split(' ').map((s) => s[0]).join('')}</div>
            <div className="flex-1">
              <div style={{ fontSize: '1.7vw', fontWeight: 600 }}>{c.n}</div>
              <div className="mono" style={{ fontSize: '0.95vw', opacity: 0.7 }}>{c.m} · {c.r}</div>
            </div>
            <motion.svg viewBox="0 0 24 24" style={{ width: '2.4vw' }} fill="none" stroke={C.red} strokeWidth="2">
              <rect x="4" y="11" width="16" height="10" rx="2" fill={C.red} />
              <motion.path d="M8 11V7a4 4 0 0 1 8 0" animate={{ y: enc ? 0 : -3 }} transition={{ delay: i * 0.12, type: 'spring', stiffness: 400, damping: 12 }} />
            </motion.svg>
          </div>
          <div className="mono" style={{ marginTop: '1vw', fontSize: '1.05vw', padding: '0.6vw 0.9vw', borderRadius: '0.4vw', background: i === 1 ? '#ffffff14' : C.muted }}>
            <span style={{ opacity: 0.6 }}>app_password = </span>
            <motion.span key={enc ? 'e' : 'p'} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: enc ? i * 0.12 : 0 }} style={{ color: enc ? C.red : undefined }}>
              {enc ? c.k : 'abcd efgh ijkl mnop'}
            </motion.span>
          </div>
        </motion.div>
      ))}
    </SceneShell>
  );
}
