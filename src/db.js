import { readFile } from 'node:fs/promises';
import pg from 'pg';

export const pool = new pg.Pool({
  connectionString: process.env.DATABASE_URL,
  max: 5,
  idleTimeoutMillis: 30_000,
});

// An idle client dropped by the server (restart, failover) emits 'error' on the pool.
// Without a listener Node treats it as unhandled and the whole app exits.
pool.on('error', (err) => console.error('idle database client error:', err.message));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Wait for Postgres, then apply schema and seed data (both idempotent).
export async function migrate({ attempts = 30 } = {}) {
  for (let i = 1; ; i++) {
    try {
      await pool.query('SELECT 1');
      break;
    } catch (err) {
      if (i >= attempts) throw err;
      console.log(`database not ready (${err.code || err.message}), retry ${i}/${attempts}`);
      await sleep(2000);
    }
  }
  for (const file of ['db/schema.sql', 'db/seed.sql']) {
    await pool.query(await readFile(new URL(`../${file}`, import.meta.url), 'utf8'));
  }
  console.log('migrations applied');
}
