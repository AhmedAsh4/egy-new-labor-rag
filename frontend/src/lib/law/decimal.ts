/**
 * Exact decimal arithmetic for the calculators (a fraction of two BigInts).
 *
 * The Python calculators use `decimal.Decimal`; floats would drift from them at
 * the piastre. Values here are exact fractions, rounded half-up to 0.01 only
 * where Python calls `money()` or `quantize(..., ROUND_HALF_UP)`.
 */

const abs = (x: bigint) => (x < 0n ? -x : x);
const gcd = (a: bigint, b: bigint): bigint => {
  a = abs(a);
  b = abs(b);
  while (b) [a, b] = [b, a % b];
  return a || 1n;
};

export class Dec {
  readonly n: bigint;
  readonly d: bigint;

  private constructor(n: bigint, d: bigint) {
    if (d === 0n) throw new RangeError("division by zero");
    if (d < 0n) [n, d] = [-n, -d];
    const g = gcd(n, d);
    this.n = n / g;
    this.d = d / g;
  }

  static readonly ZERO = new Dec(0n, 1n);

  /** Parse "1234", "4.125", "-2", "1e3" or a finite number (via its shortest string form). */
  static of(x: Dec | string | number | bigint): Dec {
    if (x instanceof Dec) return x;
    if (typeof x === "bigint") return new Dec(x, 1n);
    const s = typeof x === "number" ? (Number.isFinite(x) ? String(x) : "") : x.trim();
    const m = /^([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(s);
    if (!m || (m[2] === "" && (m[3] ?? "") === "")) throw new RangeError(`not a number: ${String(x)}`);
    const [, sign, int, frac = "", exp = "0"] = m;
    let n = BigInt((int || "0") + frac) * (sign === "-" ? -1n : 1n);
    let d = 10n ** BigInt(frac.length);
    const e = Number(exp);
    if (e > 0) n *= 10n ** BigInt(e);
    else if (e < 0) d *= 10n ** BigInt(-e);
    return new Dec(n, d);
  }

  plus(o: Dec | number | string): Dec {
    const b = Dec.of(o);
    return new Dec(this.n * b.d + b.n * this.d, this.d * b.d);
  }
  minus(o: Dec | number | string): Dec {
    const b = Dec.of(o);
    return new Dec(this.n * b.d - b.n * this.d, this.d * b.d);
  }
  times(o: Dec | number | string): Dec {
    const b = Dec.of(o);
    return new Dec(this.n * b.n, this.d * b.d);
  }
  div(o: Dec | number | string): Dec {
    const b = Dec.of(o);
    return new Dec(this.n * b.d, this.d * b.n);
  }
  cmp(o: Dec | number | string): number {
    const b = Dec.of(o);
    const x = this.n * b.d - b.n * this.d;
    return x < 0n ? -1 : x > 0n ? 1 : 0;
  }
  lt(o: Dec | number | string) {
    return this.cmp(o) < 0;
  }
  gt(o: Dec | number | string) {
    return this.cmp(o) > 0;
  }
  gte(o: Dec | number | string) {
    return this.cmp(o) >= 0;
  }
  eq(o: Dec | number | string) {
    return this.cmp(o) === 0;
  }
  isZero() {
    return this.n === 0n;
  }
  isInteger() {
    return this.d === 1n;
  }
  static min(a: Dec, b: Dec) {
    return a.lt(b) ? a : b;
  }
  static max(a: Dec, b: Dec) {
    return a.gt(b) ? a : b;
  }

  /** Round half away from zero (Python ROUND_HALF_UP) to `places` decimals. */
  round(places = 2): Dec {
    const scale = 10n ** BigInt(places);
    const scaled = this.n * scale;
    let q = scaled / this.d;
    const r = abs(scaled % this.d);
    if (2n * r >= this.d) q += this.n < 0n ? -1n : 1n;
    return new Dec(q, scale);
  }

  /** Fixed-point string, rounded half-up: `money(x)` in Python is `x.toFixed(2)`. */
  toFixed(places = 2): string {
    const r = this.round(places);
    const scale = 10n ** BigInt(places);
    const v = (r.n * scale) / r.d;
    const sign = v < 0n ? "-" : "";
    const digits = abs(v).toString().padStart(places + 1, "0");
    return places ? `${sign}${digits.slice(0, -places)}.${digits.slice(-places)}` : `${sign}${digits}`;
  }

  toNumber(): number {
    return Number(this.toFixed(12));
  }

  toString(): string {
    return this.toFixed(12).replace(/\.?0+$/, "");
  }
}

/** Python `dec()`: parse a non-negative number or throw. */
export function dec(x: Dec | string | number, name = "value"): Dec {
  let d: Dec;
  try {
    d = Dec.of(x);
  } catch {
    throw new RangeError(`${name} must be a non-negative number, got ${String(x)}`);
  }
  if (d.lt(0)) throw new RangeError(`${name} must be a non-negative number, got ${String(x)}`);
  return d;
}

/** Python `money()`: round half-up to piastres. */
export const money = (d: Dec) => d.round(2);
