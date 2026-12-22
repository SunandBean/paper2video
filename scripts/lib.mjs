import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { normalizeFormat, isPortrait, safeRect, feedCropRect } from '../engine/format.mjs';

// Paths. Mirrors scripts/p2v_paths.py; ./p2v exports the resolved values as P2V_* env vars.
const HOME = process.env.HOME || '';
const expand = p => path.resolve(p.replace(/^~(?=\/|$)/, HOME));
const real = p => { try { return fs.realpathSync(p); } catch { return path.resolve(p); } };
// True when the module at `metaUrl` is the script node was started with. Node resolves symlinks for import.meta.url
// but not for process.argv[1], so a skill folder that is a symlink (~/.claude/skills/paper2video -> a clone) needs
// both sides resolved: a plain comparison is false there, and the command would exit 0 without doing anything.
export const isMain = (metaUrl, argv1 = process.argv[1]) => !!argv1 && real(fileURLToPath(metaUrl)) === real(path.resolve(argv1));
const under = (p, base) => { p = real(p); base = real(base); return p === base || p.startsWith(base + path.sep); };
function pluginId(root) {
  const cache = real(path.join(HOME, '.claude', 'plugins', 'cache')), r = real(root);
  if (!r.startsWith(cache + path.sep)) return null;
  const parts = r.slice(cache.length + 1).split(path.sep);
  return parts.length < 2 ? null : `${parts[1]}@${parts[0]}`.replace(/[^A-Za-z0-9_-]/g, '-');
}
export const toolsDir = root => process.env.P2V_TOOLS ? expand(process.env.P2V_TOOLS)
  : pluginId(root) ? path.join(HOME, '.claude', 'plugins', 'data', pluginId(root)) : path.join(root, '.tools');
export const workDir = root => process.env.P2V_HOME ? expand(process.env.P2V_HOME)
  : under(root, path.join(HOME, '.claude')) ? path.join(HOME, 'paper2video') : root;
// The channel's own mark for shorts (brand.json and a logo file): the user's, kept out of the repository.
export const brandDir = root => process.env.P2V_BRAND ? expand(process.env.P2V_BRAND) : path.join(workDir(root), 'brand');
export const jobsDir = root => process.env.P2V_JOBS ? expand(process.env.P2V_JOBS) : path.join(workDir(root), 'jobs');
export const videosDir = root => process.env.P2V_OUT ? expand(process.env.P2V_OUT) : path.join(workDir(root), 'videos');
// Job references. A job is "<id>" (jobs/<id>/). A short of that job is the nested folder "<id>/shorts/<slug>"
// (jobs/<id>/shorts/<slug>/): it has its own script.json, scenes.js and build/, so tts, render, mux, frames and clean
// treat it like any job. The id rule is the one p2v always had; a slug is lowercase letters, digits and dashes.
const JOB_ID = '[A-Za-z0-9_][A-Za-z0-9_.-]*', SLUG = '[a-z0-9][a-z0-9-]{0,39}';
export const SLUG_RE = new RegExp(`^${SLUG}$`);
export const JOB_REF_RE = new RegExp(`^(${JOB_ID})(?:/shorts/(${SLUG}))?$`);
export function parseRef(ref) { const m = JOB_REF_RE.exec(String(ref ?? '')); return m ? { ref: m[0], id: m[1], slug: m[2] || null } : null; }
export const shortRef = (id, slug) => `${id}/shorts/${slug}`;
// Revision of a short: script.json "short": { "rev": 2 } (an integer >= 2), else 0. A revised short writes its MP4
// under a new name ("-r2"), so the MP4 of the earlier revision (maybe already uploaded) is never overwritten.
export function shortRev(shortDir) {
  let rev; try { rev = JSON.parse(fs.readFileSync(path.join(shortDir, 'script.json'), 'utf8'))?.short?.rev; } catch { /* no script yet */ }
  return Number.isInteger(rev) && rev >= 2 ? rev : 0;
}
const revSuffix = (jobs, r) => { const rev = r && r.slug && jobs ? shortRev(path.join(jobs, r.ref)) : 0; return rev ? `-r${rev}` : ''; };
// File name stem of a job's MP4 in its build folder: "<id>", or "<id>_<slug>" for a short ("<id>_<slug>-r<rev>" for a
// revised one, which needs the jobs folder to read the short's script.json).
// P2V_VARIANT (set by `p2v short` for its second render): the same short with the end card of another platform
// ("reels"); its files carry the variant's name and never replace the first render's.
export const variantSuffix = () => (/^[a-z]{2,12}$/.test(process.env.P2V_VARIANT || '') ? `_${process.env.P2V_VARIANT}` : '');
export function outBase(ref, jobs = null) { const r = parseRef(ref); return r && r.slug ? `${r.id}_${r.slug}${revSuffix(jobs, r)}${variantSuffix()}` : String(ref); }
export const mp4Path = (jobs, ref) => path.join(jobs, ref, 'build', `${outBase(ref, jobs)}.mp4`);
// Every job folder under `jobs`, each followed by its shorts: ["2610.30340", "2610.30340/shorts/half-the-memory", ...].
export function listRefs(jobs) {
  const dirs = d => { try { return fs.readdirSync(d, { withFileTypes: true }).filter(e => e.isDirectory() && !e.name.startsWith('.')).map(e => e.name).sort(); } catch { return []; } };
  return dirs(jobs).flatMap(id => [id, ...dirs(path.join(jobs, id, 'shorts')).filter(s => SLUG_RE.test(s)).map(s => shortRef(id, s))]);
}

// Node packages (three, ffmpeg-static, playwright) live in <tools>/node_modules.
export const toolsRequire = root => createRequire(path.join(toolsDir(root), 'package.json'));

// ffmpeg: $FFMPEG, then PATH, then the ffmpeg-static npm package.
export function resolveFfmpeg(root) {
  if (process.env.FFMPEG) return process.env.FFMPEG;
  const r = spawnSync('ffmpeg', ['-version']);
  if (r.status === 0) return 'ffmpeg';
  try {
    const p = toolsRequire(root)('ffmpeg-static');
    if (p && fs.existsSync(p)) return p;
  } catch { /* fallthrough */ }
  throw new Error('ffmpeg not found. Run ./p2v setup, install ffmpeg (brew install ffmpeg), or set FFMPEG=/path/to/ffmpeg');
}

export function run(bin, args) {
  const r = spawnSync(bin, args, { stdio: ['ignore', 'pipe', 'pipe'] });
  if (r.status !== 0) throw new Error(`${path.basename(bin)} failed: ${r.stderr.toString().slice(-800)}`);
  return r.stdout.toString();
}


// Frame format of a job folder (engine/format.mjs): script.json "format", or landscape 1920x1080 at 30 fps without it.
// A folder with no readable script.json counts as landscape; a "format" that is present but wrong throws.
export function formatOf(jobDir) {
  let script = {};
  try { script = JSON.parse(fs.readFileSync(path.join(jobDir, 'script.json'), 'utf8')) || {}; } catch { /* no script yet */ }
  return normalizeFormat(script.format);
}
export const jobFormat = (root, job) => formatOf(path.join(jobsDir(root), job));

// --keep-frames / P2V_KEEP_FRAMES=1 (0, false, no or empty mean "do not keep").
export const keepFrames = () => !/^(|0|false|no)$/i.test(process.env.P2V_KEEP_FRAMES || '');

// Duration of a PCM WAV from its header (fmt byte rate, data chunk size).
export function wavSeconds(file) {
  const b = fs.readFileSync(file); let i = 12, rate = 0;
  while (i + 8 <= b.length) {
    const id = b.toString('ascii', i, i + 4), size = b.readUInt32LE(i + 4);
    if (id === 'fmt ') rate = b.readUInt32LE(i + 16);
    if (id === 'data') return rate ? size / rate : 0;
    i += 8 + size + (size & 1);
  }
  return 0;
}

// Container duration in seconds, read from the `Duration:` line `ffmpeg -i` prints (ffmpeg-static ships no ffprobe).
// null when ffmpeg cannot read the file or reports no duration.
export function mediaSeconds(file, ffmpeg) {
  const r = spawnSync(ffmpeg, ['-hide_banner', '-i', file], { encoding: 'utf8' });
  const m = /Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)/.exec(r.stderr || '');
  return m ? Number(m[1]) * 3600 + Number(m[2]) * 60 + parseFloat(m[3]) : null;
}

// What `ffmpeg -i` says about a media file: { seconds, vcodec, width, height, fps, pixfmt, acodec, sampleRate, channels, lines }.
// Fields ffmpeg does not report are null. `lines` are the Duration and Stream lines as printed.
// `p2v preview` looks for things that pop up in one frame and writes them to onscreen.json; a render does not look, it keeps
// the list. It keeps it from any earlier onscreen.json (a preview's, or a render's that kept it), with the time of the
// preview that found them, so a second render in a row does not drop what `p2v check` reads.
export function carryPops(prev) {
  if (!prev || typeof prev !== 'object' || !Array.isArray(prev.pops)) return {};
  const at = prev.mode === 'scan' ? prev.at : prev.pops_at;
  return { pops: prev.pops, ...(at ? { pops_at: at } : {}) };
}

export function mediaInfo(file, ffmpeg) {
  const err = spawnSync(ffmpeg, ['-hide_banner', '-i', file], { encoding: 'utf8' }).stderr || '';
  const v = /Stream #[^\n]*Video: (\w+)[^\n]*?, (\w+)(?:\([^)]*\))?, (\d+)x(\d+)[^\n]*?, ([\d.]+) fps/.exec(err), a = /Stream #[^\n]*Audio: (\w+)[^\n]*?, (\d+) Hz, (\w+)/.exec(err);
  return { seconds: mediaSeconds(file, ffmpeg), vcodec: v ? v[1] : null, pixfmt: v ? v[2] : null, width: v ? Number(v[3]) : null, height: v ? Number(v[4]) : null,
    fps: v ? Number(v[5]) : null, acodec: a ? a[1] : null, sampleRate: a ? Number(a[2]) : null, channels: a ? a[3] : null,
    lines: err.split('\n').filter(l => /Duration:|Stream #/.test(l)).map(l => l.trim()) };
}

// An MP4 may stand in for its JPEG frames only if its length matches the frame count (at the job's fps) within this many seconds.
export const FRAMES_TOLERANCE = 0.2;
// null if the MP4 covers `frames` frames, otherwise why not (used before build/frames is deleted).
export function mp4MismatchReason(file, frames, ffmpeg, fps = 30) {
  if (!fs.existsSync(file) || fs.statSync(file).size === 0) return 'no MP4 or empty MP4';
  const sec = mediaSeconds(file, ffmpeg), want = frames / fps;
  if (sec === null) return 'ffmpeg reports no duration for the MP4';
  if (Math.abs(sec - want) > FRAMES_TOLERANCE) return `MP4 is ${sec.toFixed(2)} s but ${frames} frames are ${want.toFixed(2)} s`;
  return null;
}

// "0,15,30-45" -> sorted unique frame numbers [0, 15, 30, 31, ..., 45]. Throws on anything else.
export function parseFrameSpec(spec) {
  const out = new Set();
  for (const part of String(spec ?? '').split(',').map(s => s.trim()).filter(Boolean)) {
    const m = /^(\d+)(?:-(\d+))?$/.exec(part);
    if (!m) throw new Error(`bad frame spec "${part}" (use e.g. 0,15,30-45)`);
    const a = Number(m[1]), b = m[2] === undefined ? a : Number(m[2]);
    if (b < a) throw new Error(`bad frame range "${part}"`);
    for (let k = a; k <= b; k++) out.add(k);
  }
  if (!out.size) throw new Error('empty frame spec');
  return [...out].sort((x, y) => x - y);
}
// Inverse of parseFrameSpec: [0, 15, 30, 31, 32] -> "0,15,30-32".
export function formatFrameSpec(frames) {
  const s = [...new Set(frames)].sort((x, y) => x - y), parts = [];
  for (let i = 0; i < s.length; i++) {
    let j = i; while (j + 1 < s.length && s[j + 1] === s[j] + 1) j++;
    parts.push(j > i ? `${s[i]}-${s[j]}` : String(s[i])); i = j;
  }
  return parts.join(',');
}

// `publish: false` leaves the MP4 in build/ only (p2v short checks it first, then calls publish itself).
export function mux(root, job, ffmpeg = resolveFfmpeg(root), expected = 0, { publish: link = true } = {}) {
  const b = path.join(jobsDir(root), job, 'build');
  const fmt = jobFormat(root, job), { fps } = fmt, portrait = isPortrait(fmt);
  // ffmpeg's image sequence stops silently at the first gap, so check that every frame arrived.
  const have = new Set(fs.readdirSync(path.join(b, 'frames')).filter(f => /^\d{5}\.jpg$/.test(f)));
  const want = expected || have.size;
  const missing = []; for (let k = 0; k < want && missing.length < 5; k++) if (!have.has(String(k).padStart(5, '0') + '.jpg')) missing.push(k);
  if (missing.length || have.size < want) throw new Error(`frames incomplete: have ${have.size}/${want}, first missing ${missing.join(', ')}`);
  const frames = path.join(b, 'frames', '%05d.jpg');
  const audio = path.join(b, 'narration.wav');
  const output = mp4Path(jobsDir(root), job);
  // The video must cover the whole narration: -shortest below would otherwise cut the audio tail silently.
  if (fs.existsSync(audio)) {
    const sec = wavSeconds(audio), vid = want / fps;
    if (sec > vid + 0.1) throw new Error(`narration (${sec.toFixed(2)} s) is longer than the video (${vid.toFixed(2)} s): timing.json and narration.wav do not match. Re-run tts, then render.`);
  }
  const args = ['-y', '-loglevel', 'error', '-framerate', String(fps), '-i', frames];
  if (fs.existsSync(audio)) args.push('-i', audio);
  // Shorts: the JPEG frames are full-range BT.601. Convert to limited-range BT.709 and tag it, which is what YouTube
  // and Instagram expect from an upload; an untagged full-range stream can come out with shifted contrast after their
  // re-encode. Landscape keeps the encode it always had.
  if (portrait) args.push('-vf', 'scale=in_range=pc:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709',   // setparams: the encoder options below do not override what the frames carry
    '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709');
  args.push('-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p');
  if (fs.existsSync(audio)) args.push('-c:a', 'aac', '-ar', '48000', '-b:a', '160k', '-shortest');
  // Shorts: the narration is mono; YouTube Shorts and Instagram Reels both ask for stereo AAC, so play it on both channels.
  if (fs.existsSync(audio) && portrait) args.push('-ac', '2');
  args.push('-movflags', '+faststart', output);
  run(ffmpeg, args);
  // Contact sheet: 16 frames evenly spaced over the whole video (works for 15 s or 5 min).
  const step = Math.max(1, Math.floor(want / 16));
  // Landscape: 4 x 4 tiles of 480 px. Portrait: 8 x 2 tiles of 360 px (close to a phone's width in points, so text that
  // reads in the sheet at 100% reads on a phone), plus contact_safe.jpg with the safe area drawn on every tile.
  // A portrait sheet starts at frame 0: that is the frame a feed shows, so it has to be on the sheet the user sees last.
  const contact = path.join(b, `contact${variantSuffix()}.jpg`), pick = `select='not(mod(n+${portrait ? 0 : Math.floor(step / 2)}\\,${step}))'`;
  const sheet = (vf, dest) => run(ffmpeg, ['-y', '-loglevel', 'error', '-i', output, '-vf', vf, '-fps_mode', 'vfr', '-frames:v', '1', dest]);
  let contactSafe = null;
  if (portrait) {
    sheet(`${pick},scale=360:-1,tile=8x2`, contact);
    contactSafe = path.join(b, `contact_safe${variantSuffix()}.jpg`);
    sheet(`${pick},${safeOverlay(fmt)},scale=360:-1,tile=8x2`, contactSafe);
  } else sheet(`${pick},scale=480:-1,tile=4x4`, contact);
  const shortcut = link ? publish(root, job, output) : null;
  // The JPEG frames are only the input to this mux (a full render deletes and redraws them first) and are ~99% of
  // a job's disk. Reviews use preview_*.jpg, contact.jpg and onscreen.json, so drop the frames once the MP4 is real.
  // Keep them with `p2v render <id> --keep-frames` or P2V_KEEP_FRAMES=1. Before deleting, measure the MP4: if its
  // length does not match the frame count, keep the frames (they are the only lossless copy) and say so.
  let framesDeleted = false;
  if (!keepFrames()) {
    const why = mp4MismatchReason(output, want, ffmpeg, fps);
    if (why) console.warn(`[warn] ${job}: kept build/frames: ${why} (tolerance ${FRAMES_TOLERANCE} s). Check the video; once it is good, remove the frames with: p2v clean ${job} --yes`);
    else { fs.rmSync(path.join(b, 'frames'), { recursive: true, force: true }); framesDeleted = true; }
  }
  return { output, contact, contactSafe, shortcut, framesDeleted };
}

// ffmpeg filter that marks a portrait frame's safe area: red = covered by platform UI, yellow = the safe area
// (text and key graphics stay inside), cyan = the centred 4:5 crop of the Instagram feed. See engine/format.mjs.
export function safeOverlay(fmt) {
  const s = safeRect(fmt), c = feedCropRect(fmt), box = (x, y, w, h, color, t) => `drawbox=x=${x}:y=${y}:w=${w}:h=${h}:color=${color}:t=${t}`;
  // drawbox blends alpha correctly only on RGB frames (on YUV the red comes out nearly opaque)
  return ['format=rgb24',
    box(0, 0, fmt.w, s.y, 'red@0.28', 'fill'), box(0, s.y + s.h, fmt.w, fmt.h - s.y - s.h, 'red@0.28', 'fill'),
    box(0, s.y, s.x, s.h, 'red@0.28', 'fill'), box(s.x + s.w, s.y, fmt.w - s.x - s.w, s.h, 'red@0.28', 'fill'),
    box(c.x, c.y, c.w, c.h, 'cyan@0.9', 4), box(s.x, s.y, s.w, s.h, 'yellow', 6),
  ].join(',');
}

// Final videos land in one flat folder: videosDir() ($P2V_OUT or <work>/videos/), named "<id>_<Short-Title>[_ko].mp4".
// A short takes its job's name plus the angle: "<id>_<Short-Title>[_ko]_short-<slug>.mp4", and "-r<rev>" after the
// slug once it is revised (shortRev), so an earlier revision keeps its file.
// Hard link when possible (no extra disk), copy otherwise. Re-renders overwrite the same name.
export function videoName(root, job) {
  const r = parseRef(job);
  if (r && r.slug) return videoName(root, r.id).replace(/\.mp4$/, '') + `_short-${r.slug}${revSuffix(jobsDir(root), r)}${variantSuffix()}.mp4`;
  const J = path.join(jobsDir(root), job);
  const read = f => { try { return JSON.parse(fs.readFileSync(path.join(J, f), 'utf8')); } catch { return {}; } };
  const meta = read('paper/meta.json'), script = read('script.json');
  const title = (meta.title || script.title || '').split(':')[0].trim();
  const slug = title.normalize('NFKD').replace(/[^\w\s-]/g, '').trim().split(/\s+/).slice(0, 6).join('-').slice(0, 60);
  const lang = (script.lang || 'en').toLowerCase();
  const suffix = lang !== 'en' && !job.toLowerCase().endsWith('_' + lang) ? '_' + lang : '';   // "_smoke_ko", not "_smoke_ko_ko"
  return `${job}${slug ? '_' + slug : ''}${suffix}.mp4`;
}
export function publish(root, job, output) {
  const dir = videosDir(root); fs.mkdirSync(dir, { recursive: true });
  const dest = path.join(dir, videoName(root, job));
  fs.rmSync(dest, { force: true });
  try { fs.linkSync(output, dest); } catch { fs.copyFileSync(output, dest); }
  return dest;
}
