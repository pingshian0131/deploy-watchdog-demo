const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
export const money = (cents) => `$${(cents / 100).toFixed(2)}`;

export function layout(title, body) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${esc(title)} · Snowfall Supply Co.</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <header>
    <a id="brand" href="/">Snowfall Supply Co.</a>
    <nav><a href="/products">Products</a> <a href="/pricing">Pricing</a> <a href="/contact">Contact</a></nav>
  </header>
  <main>${body}</main>
  <footer>Version: <span id="version">${esc((process.env.GIT_SHA || 'dev').slice(0, 7))}</span></footer>
</body>
</html>`;
}

export const productCard = (p) => `
  <article class="card">
    <h3>${esc(p.name)}</h3>
    <p>${esc(p.description)}</p>
    <p class="price">${money(p.price_cents)}</p>
  </article>`;
