'use strict';
const canonical = value => value === null || typeof value !== 'object' ? JSON.stringify(value)
  : Array.isArray(value) ? `[${value.map(canonical).join(',')}]`
    : `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(',')}}`;
async function validatePack(pack) {
  if (pack?.contract !== 'hapa.context-pack/v1' || !Array.isArray(pack.entries) || pack.entries.length > 5000) throw Error('Unsupported pack contract');
  const input = structuredClone(pack);
  delete input.pack_hash; delete input.budget.actual_bytes;
  const hash = 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(canonical(input)))))
    .map(byte => byte.toString(16).padStart(2, '0')).join('');
  const bytes = new TextEncoder().encode(canonical(pack)).length;
  if (hash !== pack.pack_hash || bytes !== pack.budget.actual_bytes || bytes > pack.budget.max_bytes) throw Error('Hash or whole-envelope byte budget mismatch');
  return hash;
}
// Same verifier is testable without browser/DOM; no data fetch or hidden storage.
if (typeof module !== 'undefined') module.exports = {canonical, validatePack};
if (typeof document !== 'undefined') {
  const el = id => document.getElementById(id);
  async function inspect(text) {
    el('status').textContent = 'Checking contract, hash and byte budget…'; el('status').dataset.state = 'channeling';
    el('overview').hidden = true; el('records').replaceChildren(); el('evidence').textContent = ''; el('detail-title').textContent = 'Select a record';
    try {
      if (new TextEncoder().encode(text).length > 210000) throw Error('File exceeds 210 KB inspection limit');
      const pack = JSON.parse(text); const hash = await validatePack(pack);
      el('status').textContent = `Snapshot hash verified · ${pack.status} · NOT reauthorized against current owner state`; el('status').dataset.state = 'selected';
      const {entries, ...envelope} = pack;
      el('manifest').textContent = JSON.stringify(envelope, null, 2); el('overview').hidden = false;
      for (const entry of entries) {
        const button = document.createElement('button'); button.className = 'hapa-card'; button.dataset.cardType = 'resource'; button.dataset.granularity = 'mini'; button.setAttribute('aria-pressed', 'false');
        button.textContent = entry.title; const label = document.createElement('small'); label.textContent = `${entry.kind} · ${entry.epistemic} · ${entry.id}`; button.append(label);
        button.addEventListener('click', () => {
          el('records').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
          el('detail-title').textContent = entry.title;
          el('evidence').textContent = entry.body + '\n\n— Evidence / qualifiers / exact revision —\n' + JSON.stringify({...entry, body: undefined}, null, 2);
          el('detail').scrollTop = 0; el('detail').focus({preventScroll: true});
          el('detail').scrollIntoView({block: 'nearest', behavior: 'instant'});
        });
        el('records').append(button);
      }
      if (!entries.length) el('records').textContent = 'No records in this authorized snapshot. See omissions and scope above.';
    } catch (error) {
      el('status').textContent = `Refused: ${error.message}`; el('status').dataset.state = 'blocked';
    }
  }
  el('inspect').addEventListener('click', () => inspect(el('payload').value));
  el('file').addEventListener('change', async event => {
    const file = event.target.files[0]; if (!file) return;
    if (file.size > 210000) { el('status').textContent = 'Refused: file exceeds 210 KB.'; return; }
    await inspect(await file.text());
  });
}
