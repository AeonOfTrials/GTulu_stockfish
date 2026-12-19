export const fmtInt = n => Math.round(Number(n) || 0).toLocaleString();

// 1.62M / 41.2k / 812 : compact numbers for chips and tables (the exact value goes into a title attribute).
export function fmtCompact(n) {
  n = Number(n) || 0;
  const a = Math.abs(n);
  if (a >= 1e9) return (n / 1e9).toFixed(2) + 'B';
  if (a >= 1e6) return (n / 1e6).toFixed(2) + 'M';
  if (a >= 1e4) return (n / 1e3).toFixed(1) + 'k';
  return Math.round(n).toLocaleString();
}

export const fmtNum = (n, digits = 1) =>
  Number(n || 0).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: digits });
export const fmtPct = (x, digits = 1) => `${(Number(x || 0) * 100).toFixed(digits)}%`;
export const fmtSigned = (n, digits = 1) => `${n >= 0 ? '+' : '−'}${fmtNum(Math.abs(n), digits)}`;
