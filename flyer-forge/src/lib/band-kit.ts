/**
 * The band's own name and logos, shipped with the app so a fresh database (a new deploy, a wiped volume)
 * still makes flyers for the right band. Each item is applied at most once, and never over a name or
 * logos someone has already set up in the kit.
 */

export interface BandKitLogo {
  file: string;
  preview: string;
  name: string;
  primary?: boolean;
}

export interface BandKitManifest {
  name: string;
  logoDir: string;
  logos: BandKitLogo[];
}

export interface BandKitState {
  bandName: string;
  /** Logos already in the kit, including archived ones. */
  logoCount: number;
  /** Keys of items applied on an earlier start. */
  seeded: ReadonlySet<string>;
}

export interface BandKitPlan {
  setName: string | null;
  logos: BandKitLogo[];
  /** Keys to record as handled, including ones skipped because the kit already had its own. */
  markSeeded: string[];
}

export const NAME_KEY = "band-name";
export const logoKey = (logo: Pick<BandKitLogo, "file">) => `logo:${logo.file}`;

export function parseManifest(raw: unknown): BandKitManifest | null {
  if (!raw || typeof raw !== "object") return null;
  const m = raw as Record<string, unknown>;
  const logos = Array.isArray(m.logos)
    ? m.logos.filter(
        (l): l is BandKitLogo =>
          !!l && typeof l === "object" && typeof l.file === "string" && typeof l.preview === "string" && typeof l.name === "string",
      )
    : [];
  return { name: typeof m.name === "string" ? m.name.trim() : "", logoDir: typeof m.logoDir === "string" ? m.logoDir : "", logos };
}

export function planBandKit(manifest: BandKitManifest, state: BandKitState): BandKitPlan {
  const markSeeded: string[] = [];
  let setName: string | null = null;
  if (manifest.name && !state.seeded.has(NAME_KEY)) {
    if (!state.bandName.trim()) setName = manifest.name;
    markSeeded.push(NAME_KEY);
  }
  const pending = manifest.logos.filter((l) => !state.seeded.has(logoKey(l)));
  const logos = state.logoCount === 0 ? pending : [];
  markSeeded.push(...pending.map(logoKey));
  return { setName, logos, markSeeded };
}

/** Width and height from a PNG's IHDR chunk, or null if the bytes aren't a PNG. */
export function pngSize(buf: Uint8Array): { width: number; height: number } | null {
  const sig = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  if (buf.byteLength < 24 || sig.some((b, i) => buf[i] !== b)) return null;
  if (String.fromCharCode(buf[12], buf[13], buf[14], buf[15]) !== "IHDR") return null;
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const width = view.getUint32(16);
  const height = view.getUint32(20);
  return width > 0 && height > 0 ? { width, height } : null;
}
