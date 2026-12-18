import express from 'express';
import { pool, migrate } from './db.js';
import { layout, productCard, esc, money } from './views.js';

const app = express();
app.disable('x-powered-by');
app.use(express.urlencoded({ extended: false, limit: '10kb' }));
app.use(express.static(new URL('../public', import.meta.url).pathname));

const version = {
  sha: process.env.GIT_SHA || 'dev',
  built_at: process.env.BUILD_TIME || 'unknown',
  // Process start time: changes when the container restarts (e.g. after a crash), unlike built_at.
  started_at: new Date().toISOString(),
};

app.get('/version.json', (_req, res) => {
  res.set('Cache-Control', 'no-store').json(version);
});

// Liveness that also proves the database answers.
app.get('/healthz', async (_req, res) => {
  try {
    await pool.query('SELECT 1');
    res.type('text').send('ok\n');
  } catch {
    res.status(503).type('text').send('database unavailable\n');
  }
});

app.get('/', async (_req, res, next) => {
  try {
    const { rows } = await pool.query(
      'SELECT name, description, price_cents FROM products WHERE featured ORDER BY id');
    res.send(layout('Home', `
      <h2>Gear for long, snowy winters</h2>
      <p>A demo storefront used to show OpenClaw verifying deploys and triaging vulnerabilities.</p>
      <section class="grid" id="featured">${rows.map(productCard).join('')}</section>
      <a id="cta" class="button" href="/pricing">See pricing</a>`));
  } catch (err) { next(err); }
});

app.get('/products', async (req, res, next) => {
  try {
    const q = typeof req.query.q === 'string' ? req.query.q.slice(0, 100) : '';
    const { rows } = q
      ? await pool.query(
          'SELECT name, description, price_cents FROM products WHERE name ILIKE $1 OR description ILIKE $1 ORDER BY name',
          [`%${q}%`])
      : await pool.query('SELECT name, description, price_cents FROM products ORDER BY name');
    res.send(layout('Products', `
      <h2>Products</h2>
      <form method="get" action="/products"><input name="q" value="${esc(q)}" placeholder="Search gear"> <button>Search</button></form>
      <section class="grid" id="product-list">${rows.length ? rows.map(productCard).join('') : '<p>No matching products.</p>'}</section>`));
  } catch (err) { next(err); }
});

app.get('/pricing', async (_req, res, next) => {
  try {
    const { rows } = await pool.query('SELECT name, price_cents, perks FROM plans ORDER BY sort_order');
    res.send(layout('Pricing', `
      <h2>Pricing</h2>
      <table id="price-table">
        <tr><th>Plan</th><th>Price</th><th>Perks</th></tr>
        ${rows.map((p) => `<tr><td>${esc(p.name)}</td><td>${money(p.price_cents)} / mo</td><td>${p.perks.split('|').map(esc).join('<br>')}</td></tr>`).join('')}
      </table>`));
  } catch (err) { next(err); }
});

const contactForm = (msg = '') => layout('Contact', `
  <h2>Contact us</h2>
  ${msg}
  <form method="post" action="/contact" id="contact-form">
    <label>Name <input name="name" required maxlength="100"></label>
    <label>Email <input name="email" type="email" required maxlength="200"></label>
    <label>Message <textarea name="body" required maxlength="2000"></textarea></label>
    <button>Send</button>
  </form>`);

app.get('/contact', (req, res) => {
  // Pre-fill the subject when a product page links here with ?topic=...
  const topic = String(req.query.topic || '').trim().slice(0, 60).replace(/[<>&"]/g, '');
  res.send(contactForm(topic ? `<p class="note">About: ${topic}</p>` : ''));
});

// JSON API. Parses untrusted JSON from the network (JSON.parse via express.json),
// which is the attack surface of CVE-2026-143945 on Node.js 26 < 26.15.1.
// It stores the feedback and returns only an id: parsed input is never echoed back.
app.post('/api/feedback', express.json({ limit: '10kb' }), async (req, res, next) => {
  try {
    const rating = Number(req.body?.rating);
    const comment = typeof req.body?.comment === 'string' ? req.body.comment.slice(0, 1000) : '';
    if (!Number.isInteger(rating) || rating < 1 || rating > 5) {
      return res.status(400).json({ ok: false, error: 'rating must be an integer from 1 to 5' });
    }
    const { rows } = await pool.query(
      'INSERT INTO feedback (rating, comment) VALUES ($1, $2) RETURNING id', [rating, comment]);
    res.status(201).json({ ok: true, id: rows[0].id });
  } catch (err) { next(err); }
});

app.post('/contact', async (req, res, next) => {
  try {
    const name = String(req.body.name || '').trim().slice(0, 100);
    const email = String(req.body.email || '').trim().slice(0, 200);
    const body = String(req.body.body || '').trim().slice(0, 2000);
    if (!name || !/^[^@\s]+@[^@\s]+$/.test(email) || !body) {
      return res.status(400).send(contactForm('<p class="error">Please fill in every field with a valid email.</p>'));
    }
    await pool.query('INSERT INTO messages (name, email, body) VALUES ($1, $2, $3)', [name, email, body]);
    res.send(contactForm('<p class="ok">Thanks, we got your message.</p>'));
  } catch (err) { next(err); }
});

app.use((_req, res) => res.status(404).send(layout('Not found', '<h2>Not found</h2>')));
app.use((err, _req, res, _next) => {
  if (err.type === 'entity.parse.failed' || err.type === 'entity.too.large') {
    return res.status(err.status || 400).json({ ok: false, error: 'invalid JSON body' });
  }
  console.error(err);
  res.status(500).send(layout('Error', '<h2>Something went wrong</h2>'));
});

const port = Number(process.env.PORT || 3000);
await migrate();
const server = app.listen(port, () => console.log(`listening on :${port} (${version.sha.slice(0, 7)}, node ${process.version})`));

for (const sig of ['SIGTERM', 'SIGINT']) {
  process.on(sig, () => server.close(() => pool.end().then(() => process.exit(0))));
}
