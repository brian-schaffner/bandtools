import "server-only";
import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { putChunk } from "@/lib/chunk-store";
import { sql } from "@/lib/db";
import { logoKey, parseManifest, planBandKit, pngSize, type BandKitLogo } from "@/lib/band-kit";

const MANIFEST = process.env.BAND_KIT_SEED?.trim() ?? "seed/band-kit.json";
const CHUNK_SIZE = 3 * 1024 * 1024;

let pending: Promise<void> | undefined;

/** Applies the shipped band kit once per server process; callers wait for it so the first page already shows it. */
export function ensureBandKit(): Promise<void> {
  pending ??= seedBandKit().catch((error: unknown) => {
    console.error("[band-kit] seeding failed; will retry on the next request", error);
    pending = undefined;
  });
  return pending;
}

async function seedBandKit(): Promise<void> {
  if (!MANIFEST) return;
  // The seed is copied next to the server in the image; tracing it would pull in the whole project.
  const manifestPath = path.resolve(/* turbopackIgnore: true */ process.cwd(), MANIFEST);
  const text = await readFile(manifestPath, "utf8").catch(() => null);
  const manifest = text ? parseManifest(JSON.parse(text)) : null;
  if (!manifest) return;
  const baseDir = path.dirname(manifestPath);

  const [band, logos, seeded] = await Promise.all([
    sql<{ name: string }>("select name from band where id = 1"),
    sql<{ n: string }>("select count(*) as n from assets where kind = 'logo'"),
    sql<{ key: string }>("select key from kit_seeds"),
  ]);
  const plan = planBandKit(manifest, {
    bandName: band[0]?.name ?? "",
    logoCount: Number(logos[0]?.n ?? 0),
    seeded: new Set(seeded.map((r) => r.key)),
  });
  if (plan.markSeeded.length === 0) return;

  if (plan.setName) {
    await sql(
      `insert into band (id, name, updated_at) values (1, $1, now())
       on conflict (id) do update set name = $1, updated_at = now() where band.name = ''`,
      [plan.setName],
    );
    console.log(`[band-kit] band name set to "${plan.setName}"`);
  }

  const failed = new Set<string>();
  for (const logo of plan.logos) {
    try {
      await addLogo(logo, path.resolve(baseDir, manifest.logoDir), baseDir);
      console.log(`[band-kit] added logo "${logo.name}"`);
    } catch (error) {
      failed.add(logoKey(logo));
      console.error(`[band-kit] could not add logo ${logo.file}`, error);
    }
  }

  for (const key of plan.markSeeded.filter((k) => !failed.has(k))) {
    await sql("insert into kit_seeds (key) values ($1) on conflict (key) do nothing", [key]);
  }
}

async function addLogo(logo: BandKitLogo, logoDir: string, baseDir: string): Promise<void> {
  const bytes = await readFile(path.join(logoDir, logo.file));
  const preview = await readFile(path.resolve(baseDir, logo.preview));
  const size = pngSize(bytes);
  if (!size || !pngSize(preview)) throw new Error("Seed logos and previews must be PNG files");
  const sha256 = createHash("sha256").update(bytes).digest("hex");
  const chunkCount = Math.max(1, Math.ceil(bytes.byteLength / CHUNK_SIZE));
  const id = `logo_${randomUUID().replace(/-/g, "").slice(0, 16)}`;
  await sql(
    `insert into assets (id, kind, name, mime, width, height, byte_size, sha256, chunk_count, credit, preview, preview_mime)
     values ($1, 'logo', $2, 'image/png', $3, $4, $5, $6, $7, 'Official band logo', $8, 'image/png')`,
    [id, logo.name, size.width, size.height, bytes.byteLength, sha256, chunkCount, preview],
  );
  for (let i = 0; i < chunkCount; i++) {
    await putChunk(id, i, bytes.subarray(i * CHUNK_SIZE, (i + 1) * CHUNK_SIZE));
  }
  if (logo.primary) await sql("update assets set is_primary = false where kind = 'logo'");
  await sql("update assets set complete = true, is_primary = $2 where id = $1", [id, !!logo.primary]);
}
