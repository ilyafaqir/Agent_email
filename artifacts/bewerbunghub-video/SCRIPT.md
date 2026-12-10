# BewerbungHub — script (16:9, 30.0 s)

Treatment
- Promise: un seul poste de travail pour gérer et envoyer les candidatures de tous ses clients vers les Arbeitgeber.
- Identity: « bureau de poste éditorial » — papier crème #F2ECDF, encre bleu nuit #15203B, vermillon tampon #E4482D, ocre #E2AE3B. Display: Instrument Serif (italique); support: Space Grotesk; data: JetBrains Mono.
- Hero: l'enveloppe/le tampon postal vermillon (calque persistant qui voyage entre les plans) + l'interface rendue comme artwork.
- Motion: piles d'enveloppes en cascade, tampon qui « frappe » (scale 1.4→1 + rotation), compteurs mono, wipes horizontaux d'encre.
- Arc: chaos (piles) → ordre (clients, docs, modèles) → envoi (campagne) → bilan + logo.
- Payoff: le tampon devient le logo BewerbungHub, fond encre plein (inversion de couleur).

## Shots (cuts on measured onsets: 4.15 / 9.35 / 14.5 / 19.7 / 24.85)
1. 0–4.15 Hook. 12 enveloppes tombent en cascade (stagger 60 ms), titre géant « 12 clients. 1 bureau. » mot à mot; à 2.1 s le tampon vermillon frappe « BEWERBUNG ». Sortie: wipe encre gauche→droite + tampon se déplace en haut à droite.
2. 4.15–9.35 Clients & SMTP. Trois fiches clients glissent en éventail (Amira Benali, Lukas Ferreira, Sofiane Moreau), chacune avec son adresse Gmail; mot de passe d'application se transforme en chaîne chiffrée Fernet (gAAAAAB…) + cadenas qui se ferme. Titre: « Chaque client, sa boîte. Chiffrée. »
3. 9.35–14.5 Documents & listes. Gauche: pile PDF (CV, Lettre de motivation, Diplômes, Certificats) qui se déploie. Droite: fichier .txt bruité → lignes extraites par regex, doublons barrés, compteur « 248 trouvées · 17 doublons · 231 valides ».
4. 14.5–19.7 Modèles multilingues. Carte email; onglets DE/FR/EN basculent (DE→FR→EN tous les ~1.5 s), variables {{entreprise}} {{poste}} {{nom}} surlignées ocre puis remplacées par valeurs.
5. 19.7–24.85 Campagne. Stepper 5 étapes s'allume étape par étape; barre de progression, compteur envoyés 0→142, délai 45 s, puis badge PAUSE → REPRISE. Enveloppes partent à droite.
6. 24.85–30 Bilan + logo. KPI (1 284 candidatures envoyées, 23 réponses Arbeitgeber, 97,6 % délivrés) puis fond encre, tampon devient logo « BewerbungHub », tagline « Candidatures multi-clients, envoyées avec méthode. »

Transitions: chaque cut = wipe d'encre/papier + le tampon persistant (VideoTemplate, une position par scène) traverse le cut.

## Audio spec
- Runtime: 30 s
- Music: électronique minimale, arpège type marimba, 116 BPM, lift vers 19 s, fin résolue, sans voix.
- Onsets mesurés utilisés pour les cuts: 4.15, 9.35, 14.5, 19.7, 24.85.
- Playback file: bg_music.mp3 (pas de VO/SFX — non demandés)
