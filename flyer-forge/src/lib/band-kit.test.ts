import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { logoKey, NAME_KEY, parseManifest, planBandKit, pngSize, type BandKitManifest } from "./band-kit.ts";

const manifest: BandKitManifest = {
  name: "Lindsey Lane Band",
  logoDir: "../../gig-flyers/assets/logos",
  logos: [
    { file: "dark.png", preview: "previews/dark.png", name: "Black ink", primary: true },
    { file: "circle.png", preview: "previews/circle.png", name: "Badge" },
  ],
};

test("a fresh database gets the band name and every logo", () => {
  const plan = planBandKit(manifest, { bandName: "", logoCount: 0, seeded: new Set() });
  assert.equal(plan.setName, "Lindsey Lane Band");
  assert.deepEqual(plan.logos.map((l) => l.file), ["dark.png", "circle.png"]);
  assert.deepEqual(plan.markSeeded, [NAME_KEY, "logo:dark.png", "logo:circle.png"]);
});

test("a name or logos the band already set up are left alone", () => {
  const plan = planBandKit(manifest, { bandName: "The Lanes", logoCount: 2, seeded: new Set() });
  assert.equal(plan.setName, null);
  assert.deepEqual(plan.logos, []);
  assert.deepEqual(plan.markSeeded, [NAME_KEY, "logo:dark.png", "logo:circle.png"]);
});

test("nothing comes back after it was applied once, even if it was later cleared or deleted", () => {
  const seeded = new Set([NAME_KEY, ...manifest.logos.map(logoKey)]);
  const plan = planBandKit(manifest, { bandName: "", logoCount: 0, seeded });
  assert.deepEqual(plan, { setName: null, logos: [], markSeeded: [] });
});

test("a logo added to the manifest later is seeded only into an empty kit", () => {
  const seeded = new Set([NAME_KEY, "logo:dark.png"]);
  assert.deepEqual(planBandKit(manifest, { bandName: "x", logoCount: 0, seeded }).logos.map((l) => l.file), ["circle.png"]);
  assert.deepEqual(planBandKit(manifest, { bandName: "x", logoCount: 1, seeded }).logos, []);
});

test("the shipped manifest names the band and points at PNG logos with previews", () => {
  const shipped = parseManifest(JSON.parse(readFileSync(new URL("../../seed/band-kit.json", import.meta.url), "utf8")));
  assert.ok(shipped);
  assert.equal(shipped.name, "Lindsey Lane Band");
  assert.equal(shipped.logos.filter((l) => l.primary).length, 1);
  for (const logo of shipped.logos) {
    const original = readFileSync(new URL(`../../seed/${shipped.logoDir}/${logo.file}`, import.meta.url));
    const preview = readFileSync(new URL(`../../seed/${logo.preview}`, import.meta.url));
    const size = pngSize(original);
    const small = pngSize(preview);
    assert.ok(size && small, logo.file);
    assert.ok(preview.byteLength < 2 * 1024 * 1024 && Math.max(small.width, small.height) <= 640);
    assert.ok(Math.abs(size.width / size.height - small.width / small.height) < 0.01, `${logo.file} preview keeps the aspect ratio`);
  }
});

test("pngSize reads IHDR and rejects other bytes", () => {
  const head = Buffer.from("89504e470d0a1a0a0000000d49484452000005" + "7a00000462", "hex");
  assert.deepEqual(pngSize(head), { width: 1402, height: 1122 });
  assert.equal(pngSize(Buffer.from("not a png at all, definitely not")), null);
});
