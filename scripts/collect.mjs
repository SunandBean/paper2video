#!/usr/bin/env node
// Put every finished job video (and every finished short) into the videos folder (see scripts/p2v_paths.py). Safe to re-run.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { jobsDir, publish, listRefs, mp4Path } from './lib.mjs';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const JOBS = jobsDir(ROOT);
if (!fs.existsSync(JOBS)) { console.log(`no jobs yet (${JOBS})`); process.exit(0); }
for (const job of listRefs(JOBS)) {
  const mp4 = mp4Path(JOBS, job);
  if (fs.existsSync(mp4)) console.log(publish(ROOT, job, mp4));
}
