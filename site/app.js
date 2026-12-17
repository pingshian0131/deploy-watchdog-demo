fetch('/version.json', { cache: 'no-store' })
  .then(r => r.json())
  .then(v => { document.getElementById('version').textContent = v.sha.slice(0, 7); });
