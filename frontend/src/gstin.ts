// Mirrors core.kyc's GSTIN format + checksum check (same public mod-36 formula GSTIN uses
// everywhere) purely for instant client-side typing feedback. The backend's core.kyc is always
// the authoritative check - this never gates anything on its own, it just shows a tick sooner.
const CH = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const FORMAT_RE = /^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

function checksum(s14: string): string {
  let tot = 0;
  for (let i = 0; i < s14.length; i++) {
    const v = CH.indexOf(s14[i]) * (i % 2 === 0 ? 1 : 2);
    tot += Math.floor(v / 36) + (v % 36);
  }
  return CH[(36 - (tot % 36)) % 36];
}

export function gstFormatOk(s: string): boolean {
  return FORMAT_RE.test(s);
}

export function gstChecksumOk(s: string): boolean {
  return gstFormatOk(s) && checksum(s.slice(0, 14)) === s[14];
}
