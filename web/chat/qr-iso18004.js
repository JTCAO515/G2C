// Pure ES module ISO/IEC 18004 QR Code encoder (Byte mode, Error Correction Level M, Versions 1–10).
// Supports UTF-8 payloads up to 213 bytes (fits full `https://go2china.space/r/sync?ht=...` handoff URLs).
// Zero external dependencies, zero innerHTML, works identically in browser and Node.js.

// GF(256) arithmetic with QR Code primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11d)
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; i += 1) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i += 1) {
    GF_EXP[i] = GF_EXP[i - 255];
  }
}

export function gfMul(a, b) {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

export function rsGeneratorPoly(degree) {
  let poly = new Uint8Array([1]);
  for (let i = 0; i < degree; i += 1) {
    const next = new Uint8Array(poly.length + 1);
    const root = GF_EXP[i];
    for (let j = 0; j < poly.length; j += 1) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], root);
    }
    poly = next;
  }
  return poly;
}

export function rsComputeRemainder(data, ecCount) {
  const gen = rsGeneratorPoly(ecCount);
  const rem = new Uint8Array(ecCount);
  for (let i = 0; i < data.length; i += 1) {
    const factor = data[i] ^ rem[0];
    for (let j = 0; j < ecCount - 1; j += 1) {
      rem[j] = rem[j + 1] ^ gfMul(gen[j + 1], factor);
    }
    rem[ecCount - 1] = gfMul(gen[ecCount], factor);
  }
  return rem;
}

// ISO/IEC 18004 Table 9 — Versions 1..10 at Error Correction Level M (format EC bits = 0b00)
// [version, totalCodewords, dataCodewords, ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data, alignCoords]
export const QR_M_SPECS = Object.freeze([
  null,
  Object.freeze({ version: 1, totalCW: 26, dataCW: 16, ecPerBlock: 10, g1Blocks: 1, g1Data: 16, g2Blocks: 0, g2Data: 0, align: [] }),
  Object.freeze({ version: 2, totalCW: 44, dataCW: 28, ecPerBlock: 16, g1Blocks: 1, g1Data: 28, g2Blocks: 0, g2Data: 0, align: [6, 18] }),
  Object.freeze({ version: 3, totalCW: 70, dataCW: 44, ecPerBlock: 26, g1Blocks: 1, g1Data: 44, g2Blocks: 0, g2Data: 0, align: [6, 22] }),
  Object.freeze({ version: 4, totalCW: 100, dataCW: 64, ecPerBlock: 18, g1Blocks: 2, g1Data: 32, g2Blocks: 0, g2Data: 0, align: [6, 26] }),
  Object.freeze({ version: 5, totalCW: 134, dataCW: 86, ecPerBlock: 24, g1Blocks: 2, g1Data: 43, g2Blocks: 0, g2Data: 0, align: [6, 30] }),
  Object.freeze({ version: 6, totalCW: 172, dataCW: 108, ecPerBlock: 16, g1Blocks: 4, g1Data: 27, g2Blocks: 0, g2Data: 0, align: [6, 34] }),
  Object.freeze({ version: 7, totalCW: 196, dataCW: 124, ecPerBlock: 18, g1Blocks: 4, g1Data: 31, g2Blocks: 0, g2Data: 0, align: [6, 22, 38] }),
  Object.freeze({ version: 8, totalCW: 242, dataCW: 154, ecPerBlock: 22, g1Blocks: 2, g1Data: 38, g2Blocks: 2, g2Data: 39, align: [6, 24, 42] }),
  Object.freeze({ version: 9, totalCW: 292, dataCW: 182, ecPerBlock: 22, g1Blocks: 3, g1Data: 36, g2Blocks: 2, g2Data: 37, align: [6, 26, 46] }),
  Object.freeze({ version: 10, totalCW: 346, dataCW: 216, ecPerBlock: 26, g1Blocks: 4, g1Data: 43, g2Blocks: 1, g2Data: 44, align: [6, 28, 50] }),
]);

function selectSpec(byteLength) {
  for (let v = 1; v <= 10; v += 1) {
    const spec = QR_M_SPECS[v];
    const countBits = v >= 10 ? 16 : 8;
    const neededBits = 4 + countBits + byteLength * 8;
    if (neededBits <= spec.dataCW * 8) {
      return spec;
    }
  }
  throw new RangeError(`QR payload exceeds Version 10-M capacity (${byteLength} bytes > 213 bytes)`);
}

function encodeDataCodewords(bytes, spec) {
  const bits = [];
  const pushBits = (val, len) => {
    for (let i = len - 1; i >= 0; i -= 1) {
      bits.push((val >>> i) & 1);
    }
  };
  // Byte mode indicator (0100) + character count indicator (8 bits for V1-9, 16 bits for V10)
  pushBits(0b0100, 4);
  pushBits(bytes.length, spec.version >= 10 ? 16 : 8);
  for (let i = 0; i < bytes.length; i += 1) {
    pushBits(bytes[i], 8);
  }
  const capacityBits = spec.dataCW * 8;
  const terminatorLen = Math.min(4, capacityBits - bits.length);
  pushBits(0, terminatorLen);
  while (bits.length % 8 !== 0) {
    bits.push(0);
  }
  const out = new Uint8Array(spec.dataCW);
  const byteCount = bits.length / 8;
  for (let i = 0; i < byteCount; i += 1) {
    let b = 0;
    for (let j = 0; j < 8; j += 1) {
      b = (b << 1) | bits[i * 8 + j];
    }
    out[i] = b;
  }
  const padBytes = [0xec, 0x11];
  for (let i = byteCount, p = 0; i < spec.dataCW; i += 1, p ^= 1) {
    out[i] = padBytes[p];
  }
  return out;
}

function interleaveCodewords(dataCW, spec) {
  const dataBlocks = [];
  const ecBlocks = [];
  let offset = 0;
  for (let b = 0; b < spec.g1Blocks; b += 1) {
    const slice = dataCW.subarray(offset, offset + spec.g1Data);
    dataBlocks.push(slice);
    ecBlocks.push(rsComputeRemainder(slice, spec.ecPerBlock));
    offset += spec.g1Data;
  }
  for (let b = 0; b < spec.g2Blocks; b += 1) {
    const slice = dataCW.subarray(offset, offset + spec.g2Data);
    dataBlocks.push(slice);
    ecBlocks.push(rsComputeRemainder(slice, spec.ecPerBlock));
    offset += spec.g2Data;
  }

  const maxDataLen = Math.max(spec.g1Data, spec.g2Data);
  const result = new Uint8Array(spec.totalCW);
  let pos = 0;
  for (let i = 0; i < maxDataLen; i += 1) {
    for (let b = 0; b < dataBlocks.length; b += 1) {
      if (i < dataBlocks[b].length) {
        result[pos] = dataBlocks[b][i];
        pos += 1;
      }
    }
  }
  for (let i = 0; i < spec.ecPerBlock; i += 1) {
    for (let b = 0; b < ecBlocks.length; b += 1) {
      result[pos] = ecBlocks[b][i];
      pos += 1;
    }
  }
  return result;
}

export function computeFormatInfoBits(maskPattern) {
  // Error Correction Level M = 0b00, mask = 3-bit pattern (0..7)
  const data5 = (0b00 << 3) | (maskPattern & 0x7);
  let rem = data5 << 10;
  for (let bit = 14; bit >= 10; bit -= 1) {
    if ((rem >>> bit) & 1) {
      rem ^= 0x537 << (bit - 10);
    }
  }
  return ((data5 << 10) | rem) ^ 0x5412;
}

export function computeVersionInfoBits(version) {
  if (version < 7) return 0;
  let rem = version << 12;
  for (let bit = 17; bit >= 12; bit -= 1) {
    if ((rem >>> bit) & 1) {
      rem ^= 0x1f25 << (bit - 12);
    }
  }
  return (version << 12) | rem;
}

function createFunctionMatrix(spec) {
  const size = 17 + 4 * spec.version;
  const modules = Array.from({ length: size }, () => Array(size).fill(false));
  const isFunction = Array.from({ length: size }, () => Array(size).fill(false));

  const setFn = (r, c, dark) => {
    if (r < 0 || r >= size || c < 0 || c >= size) return;
    modules[r][c] = dark;
    isFunction[r][c] = true;
  };

  // 1. Finder patterns (7x7) + 1-module white separator
  const placeFinder = (top, left) => {
    for (let dr = -1; dr <= 7; dr += 1) {
      for (let dc = -1; dc <= 7; dc += 1) {
        const r = top + dr;
        const c = left + dc;
        if (r < 0 || r >= size || c < 0 || c >= size) continue;
        const inFinder = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const border = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const core = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        setFn(r, c, inFinder && (border || core));
      }
    }
  };
  placeFinder(0, 0);
  placeFinder(0, size - 7);
  placeFinder(size - 7, 0);

  // 2. Timing patterns (row 6 and col 6)
  for (let i = 8; i < size - 8; i += 1) {
    setFn(6, i, i % 2 === 0);
    setFn(i, 6, i % 2 === 0);
  }

  // 3. Alignment patterns (5x5), skipping centers overlapping finder zones
  for (const rCenter of spec.align) {
    for (const cCenter of spec.align) {
      const overlapsTopLeft = rCenter <= 8 && cCenter <= 8;
      const overlapsTopRight = rCenter <= 8 && cCenter >= size - 8;
      const overlapsBottomLeft = rCenter >= size - 8 && cCenter <= 8;
      if (overlapsTopLeft || overlapsTopRight || overlapsBottomLeft) continue;
      for (let dr = -2; dr <= 2; dr += 1) {
        for (let dc = -2; dc <= 2; dc += 1) {
          const dist = Math.max(Math.abs(dr), Math.abs(dc));
          setFn(rCenter + dr, cCenter + dc, dist === 0 || dist === 2);
        }
      }
    }
  }

  // 4. Reserve format information modules + dark module
  for (let i = 0; i <= 8; i += 1) {
    if (i !== 6) {
      isFunction[8][i] = true;
      isFunction[i][8] = true;
    }
  }
  for (let i = size - 8; i < size; i += 1) {
    isFunction[8][i] = true;
    isFunction[i][8] = true;
  }
  setFn(4 * spec.version + 9, 8, true); // Dark module

  // 5. Version information modules (for version >= 7)
  if (spec.version >= 7) {
    const vBits = computeVersionInfoBits(spec.version);
    for (let i = 0; i < 18; i += 1) {
      const dark = Boolean((vBits >>> i) & 1);
      const a = Math.floor(i / 3);
      const b = size - 11 + (i % 3);
      setFn(b, a, dark);
      setFn(a, b, dark);
    }
  }

  return { size, modules, isFunction };
}

function writeFormatInfo(modules, size, maskPattern) {
  const bits = computeFormatInfoBits(maskPattern);
  // First copy around top-left finder
  const coordsA = [
    [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
    [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8],
  ];
  for (let i = 0; i < 15; i += 1) {
    const dark = Boolean((bits >>> (14 - i)) & 1);
    const [r, c] = coordsA[i];
    modules[r][c] = dark;
  }
  // Second copy around bottom-left and top-right finders
  for (let i = 0; i < 7; i += 1) {
    modules[size - 1 - i][8] = Boolean((bits >>> (14 - i)) & 1);
  }
  for (let i = 0; i < 8; i += 1) {
    modules[8][size - 8 + i] = Boolean((bits >>> (7 - i)) & 1);
  }
}

function placeCodewords(modules, isFunction, size, codewords) {
  let bitIndex = 0;
  const totalBits = codewords.length * 8;
  let upward = true;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5; // Skip vertical timing column
    for (let step = 0; step < size; step += 1) {
      const row = upward ? size - 1 - step : step;
      for (let dx = 0; dx < 2; dx += 1) {
        const col = right - dx;
        if (isFunction[row][col]) continue;
        let dark = false;
        if (bitIndex < totalBits) {
          dark = Boolean((codewords[bitIndex >>> 3] >>> (7 - (bitIndex & 7))) & 1);
          bitIndex += 1;
        }
        modules[row][col] = dark;
      }
    }
    upward = !upward;
  }
}

function maskBit(mask, r, c) {
  switch (mask) {
    case 0: return (r + c) % 2 === 0;
    case 1: return r % 2 === 0;
    case 2: return c % 3 === 0;
    case 3: return (r + c) % 3 === 0;
    case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    case 7: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
    default: return false;
  }
}

function applyMask(baseModules, isFunction, size, mask) {
  const out = Array.from({ length: size }, (_, r) =>
    Array.from({ length: size }, (_, c) =>
      isFunction[r][c] ? baseModules[r][c] : baseModules[r][c] !== maskBit(mask, r, c),
    ),
  );
  writeFormatInfo(out, size, mask);
  return out;
}

function evaluatePenalty(modules, size) {
  let penalty = 0;
  // Rule 1: 5+ consecutive same-color modules in rows/columns
  for (let r = 0; r < size; r += 1) {
    let runColor = modules[r][0];
    let runLen = 1;
    for (let c = 1; c < size; c += 1) {
      if (modules[r][c] === runColor) {
        runLen += 1;
      } else {
        if (runLen >= 5) penalty += 3 + (runLen - 5);
        runColor = modules[r][c];
        runLen = 1;
      }
    }
    if (runLen >= 5) penalty += 3 + (runLen - 5);
  }
  for (let c = 0; c < size; c += 1) {
    let runColor = modules[0][c];
    let runLen = 1;
    for (let r = 1; r < size; r += 1) {
      if (modules[r][c] === runColor) {
        runLen += 1;
      } else {
        if (runLen >= 5) penalty += 3 + (runLen - 5);
        runColor = modules[r][c];
        runLen = 1;
      }
    }
    if (runLen >= 5) penalty += 3 + (runLen - 5);
  }
  // Rule 2: 2x2 same-color blocks
  for (let r = 0; r < size - 1; r += 1) {
    for (let c = 0; c < size - 1; c += 1) {
      const v = modules[r][c];
      if (v === modules[r][c + 1] && v === modules[r + 1][c] && v === modules[r + 1][c + 1]) {
        penalty += 3;
      }
    }
  }
  // Rule 3: Finder-like 1:1:3:1:1 patterns preceded/followed by 4 light modules
  const isPattern = (arr, idx) =>
    arr[idx] && !arr[idx + 1] && arr[idx + 2] && arr[idx + 3] && arr[idx + 4] && !arr[idx + 5] && arr[idx + 6];
  const fourLight = (arr, start) =>
    !arr[start] && !arr[start + 1] && !arr[start + 2] && !arr[start + 3];
  for (let r = 0; r < size; r += 1) {
    const row = modules[r];
    for (let c = 0; c <= size - 11; c += 1) {
      if ((isPattern(row, c) && fourLight(row, c + 7)) || (fourLight(row, c) && isPattern(row, c + 4))) {
        penalty += 40;
      }
    }
  }
  for (let c = 0; c < size; c += 1) {
    const col = Array.from({ length: size }, (_, r) => modules[r][c]);
    for (let r = 0; r <= size - 11; r += 1) {
      if ((isPattern(col, r) && fourLight(col, r + 7)) || (fourLight(col, r) && isPattern(col, r + 4))) {
        penalty += 40;
      }
    }
  }
  // Rule 4: Dark/light balance deviation from 50%
  let darkCount = 0;
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (modules[r][c]) darkCount += 1;
    }
  }
  const pct = (darkCount * 100) / (size * size);
  const k = Math.floor(Math.abs(pct - 50) / 5);
  penalty += k * 10;
  return penalty;
}

/**
 * Encode a UTF-8 string into a standard ISO/IEC 18004 QR Code (Byte mode, ECC Level M).
 * Returns `{ version, size, ecLevel: 'M', mask, modules }` where `modules` is `boolean[size][size]`.
 */
export function encodeQrCodeIso18004(payload) {
  if (typeof payload !== 'string' || !payload.length) {
    throw new TypeError('QR payload must be a non-empty string');
  }
  const bytes = new TextEncoder().encode(payload);
  const spec = selectSpec(bytes.length);
  const dataCW = encodeDataCodewords(bytes, spec);
  const codewords = interleaveCodewords(dataCW, spec);
  const { size, modules: baseModules, isFunction } = createFunctionMatrix(spec);
  placeCodewords(baseModules, isFunction, size, codewords);

  let bestMask = 0;
  let bestModules = null;
  let bestPenalty = Number.POSITIVE_INFINITY;
  for (let mask = 0; mask < 8; mask += 1) {
    const candidate = applyMask(baseModules, isFunction, size, mask);
    const score = evaluatePenalty(candidate, size);
    if (score < bestPenalty) {
      bestPenalty = score;
      bestMask = mask;
      bestModules = candidate;
    }
  }

  return {
    version: spec.version,
    size,
    ecLevel: 'M',
    mask: bestMask,
    modules: bestModules,
  };
}

/**
 * Render an ISO/IEC 18004 QR code into a DOM `<svg>` element with standard 4-module quiet zone.
 * Uses pure `createElementNS` (zero `innerHTML`, zero external QR CDNs).
 */
export function renderQrCodeSvg(doc, payload, { quietZone = 4 } = {}) {
  const ns = 'http://www.w3.org/2000/svg';
  const qr = encodeQrCodeIso18004(payload);
  const total = qr.size + quietZone * 2;
  const svg = doc.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${total} ${total}`);
  svg.setAttribute('class', 'co-qr-svg');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `ISO/IEC 18004 QR code (Version ${qr.version}-M) for Web-to-App sync`);
  svg.setAttribute('data-qr-version', String(qr.version));
  svg.setAttribute('data-qr-size', String(qr.size));
  svg.setAttribute('data-qr-ec', qr.ecLevel);

  const bg = doc.createElementNS(ns, 'rect');
  bg.setAttribute('width', String(total));
  bg.setAttribute('height', String(total));
  bg.setAttribute('fill', '#ffffff');
  svg.append(bg);

  // Compact single <path> for sharp crisp rendering at any DPI
  const segments = [];
  for (let r = 0; r < qr.size; r += 1) {
    for (let c = 0; c < qr.size; c += 1) {
      if (!qr.modules[r][c]) continue;
      segments.push(`M${c + quietZone},${r + quietZone}h1v1h-1z`);
    }
  }
  const path = doc.createElementNS(ns, 'path');
  path.setAttribute('d', segments.join(''));
  path.setAttribute('fill', '#111111');
  svg.append(path);
  return svg;
}
