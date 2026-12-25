import { Worker, isMainThread, workerData } from 'node:worker_threads';
import { once } from 'node:events';
import assert from 'node:assert/strict';

// The editor binds its language at import time. Isolate each DOM and module cache,
// and report failures from both languages even if the first worker throws.
export async function runLocales(url, exercise) {
  if (!isMainThread) return exercise(workerData);
  for (const lang of ['en', 'ko']) {
    try {
      const [code] = await once(new Worker(new URL(url), {workerData:lang}), 'exit');
      assert.equal(code, 0, lang);
    } catch (error) {
      console.error(lang, error);
      process.exitCode = 1;
    }
  }
}
