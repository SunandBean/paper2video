// Frame format of a job. script.json may carry "format": { "w": 1080, "h": 1920, "fps": 30 };
// without it a job is landscape 1920x1080 at 30 fps, as every job was before this file existed.
// No imports: the player (engine/core.js, in the browser) and the Node scripts (scripts/lib.mjs) both load it,
// so the frame size, the frame rate and the safe area are defined in exactly one place.
export const DEFAULT_FORMAT = Object.freeze({ w: 1920, h: 1080, fps: 30 });

export function normalizeFormat(raw) {
  if (raw === undefined || raw === null) return { ...DEFAULT_FORMAT };
  if (typeof raw !== 'object' || Array.isArray(raw)) throw new Error('script.json "format" must be an object like { "w": 1080, "h": 1920, "fps": 30 }');
  const f = { ...DEFAULT_FORMAT, ...raw };
  for (const k of ['w', 'h']) {
    // H.264 with yuv420p needs even sizes
    if (!Number.isInteger(f[k]) || f[k] < 16 || f[k] > 4096 || f[k] % 2) throw new Error(`script.json format.${k} must be an even whole number from 16 to 4096 (got ${JSON.stringify(f[k])})`);
  }
  if (!Number.isInteger(f.fps) || f.fps < 1 || f.fps > 60) throw new Error(`script.json format.fps must be a whole number from 1 to 60 (got ${JSON.stringify(f.fps)})`);
  return { w: f.w, h: f.h, fps: f.fps };
}

export const isPortrait = f => f.h > f.w;

// Part of the frame that text and key graphics stay inside. It is centred on the frame.
// Portrait: on a 1080x1920 frame, YouTube Shorts and Instagram Reels draw over the top 288 px (search, tabs), the
// bottom 420 px (title, caption, audio) and a column of buttons at the right edge (like, comment, share: about the
// last 120 px, from the middle of the screen down). The safe area keeps 120 px on both sides, 840x1212 at (120, 288),
// so everything a short shows is centred the way shorts are made: a layout pushed to the left to clear the buttons
// (48 px left, 192 px right, the margins of Google's vertical ad spec) looks off-centre on a phone, and was replaced
// after the user compared it with real shorts. Other portrait sizes scale these margins. A job cannot change them.
// The top margin is the one Google publishes for vertical video ads. Its bottom margin for ads is 672 px
// (35% of the frame), which leaves a normal post with a third of the screen it cannot write on; on a normal post the
// title, caption and audio rows take about 300-450 px. 420 px (22%) is used here, the user's choice after looking
// at renders with 480 px (the channel row of Shorts and Reels starts at about 76% of the height, so the last caption
// line may come close to it). The platforms publish no
// figure for normal posts: check a new layout on a phone.
// Landscape: the whole frame.
export function safeRect(f) {
  if (!isPortrait(f)) return { x: 0, y: 0, w: f.w, h: f.h };
  const sx = f.w / 1080, sy = f.h / 1920;
  const x = Math.round(120 * sx), y = Math.round(288 * sy);
  return { x, y, w: f.w - 2 * x, h: f.h - y - Math.round(420 * sy) };
}

// The centred 4:5 crop Instagram uses for a Reel's tile in the feed and on the profile grid.
// For 1080x1920 it is y 285..1635, so the safe area above already lies inside it.
export function feedCropRect(f) {
  const h = Math.min(f.h, Math.round(f.w * 5 / 4));
  return { x: 0, y: Math.round((f.h - h) / 2), w: f.w, h };
}
