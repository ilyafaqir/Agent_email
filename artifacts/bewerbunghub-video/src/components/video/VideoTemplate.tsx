import { useEffect, useRef } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { VideoCanvas, VideoPausedContext, type VideoAspectRatio, useVideoPlayer } from '@/lib/video';
import { HookScene } from './scenes/HookScene';
import { ClientsScene } from './scenes/ClientsScene';
import { DocsScene } from './scenes/DocsScene';
import { TemplatesScene } from './scenes/TemplatesScene';
import { CampaignScene } from './scenes/CampaignScene';
import { OutroScene } from './scenes/OutroScene';

export const SCENE_DURATIONS = {
  hook: 4150,
  clients: 5200,
  docs: 5150,
  templates: 5200,
  campaign: 5150,
  outro: 5150,
};

const SCENE_COMPONENTS: Record<string, React.ComponentType> = {
  hook: HookScene, clients: ClientsScene, docs: DocsScene, templates: TemplatesScene, campaign: CampaignScene, outro: OutroScene,
};

const VIDEO_ASPECT_RATIO: VideoAspectRatio = '16:9';

const SCENE_START_SEC: Record<string, number> = (() => {
  const out: Record<string, number> = {};
  let ms = 0;
  for (const [k, d] of Object.entries(SCENE_DURATIONS)) { out[k] = ms / 1000; ms += d; }
  return out;
})();

// Persistent postmark stamp: one position per scene index (owner: VideoTemplate).
const STAMP = [
  { x: 36, y: 6, r: -14, s: 1 },
  { x: 88, y: 44, r: 10, s: 0.7 },
  { x: 40, y: 3, r: -8, s: 0.6 },
  { x: 33, y: 40, r: 12, s: 0.75 },
  { x: 86, y: 46, r: -10, s: 0.6 },
  { x: 86, y: 4, r: 0, s: 0.7 },
];

const AUDIO_SEEK_EPSILON_SEC = 0.18;

export default function VideoTemplate({
  durations = SCENE_DURATIONS, loop = true, paused = false, muted = false, onSceneChange,
}: { durations?: Record<string, number>; loop?: boolean; paused?: boolean; muted?: boolean; onSceneChange?: (k: string) => void } = {}) {
  const { currentSceneKey } = useVideoPlayer({ durations, loop, paused });
  useEffect(() => { onSceneChange?.(currentSceneKey); }, [currentSceneKey, onSceneChange]);
  const baseSceneKey = currentSceneKey.replace(/_r[12]$/, '');
  const sceneIndex = Math.max(0, Object.keys(SCENE_DURATIONS).indexOf(baseSceneKey));
  const SceneComponent = SCENE_COMPONENTS[baseSceneKey];
  const st = STAMP[sceneIndex];

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const lastKey = useRef<string | null>(null);
  useEffect(() => {
    const a = audioRef.current;
    if (!a) return;
    a.volume = 0.45;
    if (paused) { a.pause(); return; }
    if (lastKey.current !== currentSceneKey) {
      lastKey.current = currentSceneKey;
      const t = SCENE_START_SEC[baseSceneKey] ?? 0;
      if (Math.abs(a.currentTime - t) > AUDIO_SEEK_EPSILON_SEC) a.currentTime = t;
    }
    a.play().catch(() => {});
  }, [currentSceneKey, baseSceneKey, muted, paused]);

  return (
    <VideoPausedContext.Provider value={paused}>
      <VideoCanvas aspectRatio={VIDEO_ASPECT_RATIO} style={{ backgroundColor: 'var(--color-bg-light)' }}>
        <AnimatePresence mode="sync">
          {SceneComponent && <SceneComponent key={currentSceneKey} />}
        </AnimatePresence>
        <motion.div className="absolute pointer-events-none" style={{ left: 0, top: 0, zIndex: 40 }}
          animate={{ x: `${st.x}vw`, y: `${st.y}vw`, rotate: st.r, scale: st.s, opacity: sceneIndex === 5 ? 0 : 0.92 }}
          transition={{ type: 'spring', stiffness: 70, damping: 16 }}>
          <motion.div key={currentSceneKey} initial={{ scale: 1.5, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ delay: 0.35, type: 'spring', stiffness: 500, damping: 18 }}>
            <svg viewBox="0 0 200 200" style={{ width: '13vw' }}>
              <circle cx="100" cy="100" r="92" fill="none" stroke="#E4482D" strokeWidth="5" />
              <circle cx="100" cy="100" r="76" fill="none" stroke="#E4482D" strokeWidth="2" strokeDasharray="4 5" />
              <text x="100" y="94" textAnchor="middle" fill="#E4482D" style={{ font: '600 22px JetBrains Mono', letterSpacing: 3 }}>BEWERBUNG</text>
              <text x="100" y="124" textAnchor="middle" fill="#E4482D" style={{ font: 'italic 30px Instrument Serif' }}>Hub · {sceneIndex + 1}/6</text>
            </svg>
          </motion.div>
        </motion.div>
        <audio ref={audioRef} src={`${import.meta.env.BASE_URL}audio/bg_music.mp3`} preload="auto" autoPlay muted={muted} />
      </VideoCanvas>
    </VideoPausedContext.Provider>
  );
}
