/* Minimal QR Code encoder (ISO/IEC 18004): byte mode, error-correction level M, versions 1-10.
   No libraries: the permit / visitor QR is drawn by the browser as an SVG, so nothing leaves the page.
   Public API:  QR.svg(text, {scale, margin}) -> <svg> element     QR.matrix(text) -> array of rows of 0/1 */
"use strict";
const QR = (() => {
  // version -> [ec codewords per block, [[blocks, data codewords per block], ...]]   (level M)
  const BLOCKS = {
    1: [10, [[1, 16]]], 2: [16, [[1, 28]]], 3: [26, [[1, 44]]], 4: [18, [[2, 32]]], 5: [24, [[2, 43]]],
    6: [16, [[4, 27]]], 7: [18, [[4, 31]]], 8: [22, [[2, 38], [2, 39]]], 9: [22, [[3, 36], [2, 37]]],
    10: [26, [[4, 43], [1, 44]]],
  };
  const ALIGN = { 1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50] };

  // ---- Galois field GF(256), polynomial 0x11D
  const EXP = new Array(512), LOG = new Array(256);
  for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11d; }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  const gmul = (a, b) => (a && b ? EXP[LOG[a] + LOG[b]] : 0);

  function rsGenerator(n) {
    let g = [1];
    for (let i = 0; i < n; i++) {
      const next = new Array(g.length + 1).fill(0);
      g.forEach((c, j) => { next[j] ^= c; next[j + 1] ^= gmul(c, EXP[i]); });
      g = next;
    }
    return g;
  }
  function rsRemainder(data, n) {
    const gen = rsGenerator(n), res = new Array(n).fill(0);
    for (const b of data) {
      const f = b ^ res.shift();
      res.push(0);
      if (f) for (let i = 0; i < n; i++) res[i] ^= gmul(gen[i + 1], f);
    }
    return res;
  }

  const dataCapacity = (v) => BLOCKS[v][1].reduce((s, [n, k]) => s + n * k, 0);

  function utf8(text) { return Array.from(new TextEncoder().encode(text)); }

  function codewords(bytes, version) {
    const cap = dataCapacity(version), bits = [];
    const put = (val, len) => { for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1); };
    put(0b0100, 4);
    put(bytes.length, version < 10 ? 8 : 16);
    bytes.forEach((b) => put(b, 8));
    put(0, Math.min(4, cap * 8 - bits.length));
    while (bits.length % 8) bits.push(0);
    const out = [];
    for (let i = 0; i < bits.length; i += 8) out.push(parseInt(bits.slice(i, i + 8).join(""), 2));
    for (let pad = 0xec; out.length < cap; pad ^= 0xec ^ 0x11) out.push(pad);
    return out;
  }

  function interleave(data, version) {
    const [ecLen, groups] = BLOCKS[version], blocks = [];
    let pos = 0;
    for (const [count, k] of groups) for (let i = 0; i < count; i++) { blocks.push(data.slice(pos, pos + k)); pos += k; }
    const ecs = blocks.map((b) => rsRemainder(b, ecLen)), out = [];
    const maxK = Math.max(...blocks.map((b) => b.length));
    for (let i = 0; i < maxK; i++) blocks.forEach((b) => { if (i < b.length) out.push(b[i]); });
    for (let i = 0; i < ecLen; i++) ecs.forEach((e) => out.push(e[i]));
    return out;
  }

  function formatBits(mask) {                 // level M = 00, then 3 mask bits, BCH(15,5)
    const data = (0b00 << 3) | mask;
    let rem = data << 10;
    for (let i = 14; i >= 10; i--) if ((rem >>> i) & 1) rem ^= 0x537 << (i - 10);
    return ((data << 10) | rem) ^ 0x5412;
  }
  function versionBits(version) {             // BCH(18,6)
    let rem = version << 12;
    for (let i = 17; i >= 12; i--) if ((rem >>> i) & 1) rem ^= 0x1f25 << (i - 12);
    return (version << 12) | rem;
  }

  function build(codes, version, mask) {
    const n = version * 4 + 17;
    const m = Array.from({ length: n }, () => new Array(n).fill(0));
    const fn = Array.from({ length: n }, () => new Array(n).fill(false));   // function-pattern modules
    const set = (r, c, val) => { if (r >= 0 && r < n && c >= 0 && c < n) { m[r][c] = val ? 1 : 0; fn[r][c] = true; } };

    const finder = (r0, c0) => {
      for (let dr = -1; dr <= 7; dr++) for (let dc = -1; dc <= 7; dc++) {
        const on = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6 &&
          (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
        set(r0 + dr, c0 + dc, on);
      }
    };
    finder(0, 0); finder(0, n - 7); finder(n - 7, 0);
    for (let i = 8; i < n - 8; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
    const centers = ALIGN[version];
    for (const r of centers) for (const c of centers) {
      if ((r === 6 && c === 6) || (r === 6 && c === n - 7) || (r === n - 7 && c === 6)) continue;
      for (let dr = -2; dr <= 2; dr++) for (let dc = -2; dc <= 2; dc++)
        set(r + dr, c + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1);
    }
    // reserve format + version areas
    for (let i = 0; i < 9; i++) { fn[8][i] = true; fn[i][8] = true; }
    for (let i = 0; i < 8; i++) { fn[8][n - 1 - i] = true; fn[n - 1 - i][8] = true; }
    set(n - 8, 8, 1);                                                        // the always-dark module
    if (version >= 7) {
      const vb = versionBits(version);
      for (let i = 0; i < 18; i++) {
        const bit = (vb >>> i) & 1, a = Math.floor(i / 3), b = (i % 3) + n - 11;
        set(a, b, bit); set(b, a, bit);
      }
    }

    // place data, zig-zag from the bottom right, skipping column 6
    const bits = [];
    codes.forEach((cw) => { for (let i = 7; i >= 0; i--) bits.push((cw >>> i) & 1); });
    let k = 0, up = true;
    for (let col = n - 1; col > 0; col -= 2) {
      if (col === 6) col = 5;
      for (let i = 0; i < n; i++) {
        const r = up ? n - 1 - i : i;
        for (const c of [col, col - 1]) {
          if (fn[r][c]) continue;
          let bit = k < bits.length ? bits[k] : 0; k++;
          if (maskFn(mask, r, c)) bit ^= 1;
          m[r][c] = bit;
        }
      }
      up = !up;
    }
    // format information (both copies)
    const fb = formatBits(mask);
    const f = (i) => (fb >>> i) & 1;
    for (let i = 0; i <= 5; i++) m[i][8] = f(i);
    m[7][8] = f(6); m[8][8] = f(7); m[8][7] = f(8);
    for (let i = 9; i < 15; i++) m[8][14 - i] = f(i);
    for (let i = 0; i < 8; i++) m[8][n - 1 - i] = f(i);
    for (let i = 8; i < 15; i++) m[n - 15 + i][8] = f(i);
    m[n - 8][8] = 1;
    return m;
  }

  function maskFn(mask, r, c) {
    switch (mask) {
      case 0: return (r + c) % 2 === 0;
      case 1: return r % 2 === 0;
      case 2: return c % 3 === 0;
      case 3: return (r + c) % 3 === 0;
      case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
      case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
      case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
      default: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
    }
  }

  function penalty(m) {
    const n = m.length;
    let p = 0;
    const runs = (get) => {
      for (let i = 0; i < n; i++) {
        let run = 1;
        for (let j = 1; j < n; j++) {
          if (get(i, j) === get(i, j - 1)) { run++; if (run === 5) p += 3; else if (run > 5) p += 1; } else run = 1;
        }
      }
    };
    runs((r, c) => m[r][c]); runs((r, c) => m[c][r]);
    for (let r = 0; r < n - 1; r++) for (let c = 0; c < n - 1; c++) {
      const v = m[r][c];
      if (v === m[r][c + 1] && v === m[r + 1][c] && v === m[r + 1][c + 1]) p += 3;
    }
    const pat = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], rev = pat.slice().reverse();
    const hit = (arr, p2) => p2.every((v, i) => arr[i] === v);
    for (let i = 0; i < n; i++) for (let j = 0; j + 11 <= n; j++) {
      const row = m[i].slice(j, j + 11), col = [];
      for (let k = 0; k < 11; k++) col.push(m[j + k][i]);
      if (hit(row, pat) || hit(row, rev)) p += 40;
      if (hit(col, pat) || hit(col, rev)) p += 40;
    }
    let dark = 0;
    m.forEach((row) => row.forEach((v) => { dark += v; }));
    p += Math.floor(Math.abs((dark * 100) / (n * n) - 50) / 5) * 10;
    return p;
  }

  function matrix(text) {
    const bytes = utf8(text);
    let version = 1;
    while (version <= 10 && bytes.length + (version < 10 ? 2 : 3) > dataCapacity(version)) version++;
    if (version > 10) throw new Error("Text is too long for the QR encoder");
    const codes = interleave(codewords(bytes, version), version);
    let best = null, bestScore = Infinity;
    for (let mask = 0; mask < 8; mask++) {
      const m = build(codes, version, mask), score = penalty(m);
      if (score < bestScore) { best = m; bestScore = score; }
    }
    return best;
  }

  function svg(text, opts) {
    const { scale = 6, margin = 4 } = opts || {};
    const m = matrix(text), n = m.length, size = n + margin * 2, NS = "http://www.w3.org/2000/svg";
    let d = "";
    m.forEach((row, r) => { let c = 0; while (c < n) {
      if (row[c]) { let e = c; while (e < n && row[e]) e++; d += `M${c + margin} ${r + margin}h${e - c}v1h${-(e - c)}z`; c = e; } else c++;
    } });
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("viewBox", `0 0 ${size} ${size}`);
    s.setAttribute("width", size * scale); s.setAttribute("height", size * scale);
    s.setAttribute("shape-rendering", "crispEdges"); s.setAttribute("role", "img");
    s.setAttribute("aria-label", "QR code");
    const bg = document.createElementNS(NS, "rect");
    bg.setAttribute("width", size); bg.setAttribute("height", size); bg.setAttribute("fill", "#fff");
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d); path.setAttribute("fill", "#111");
    s.append(bg, path);
    return s;
  }
  return { matrix, svg };
})();
