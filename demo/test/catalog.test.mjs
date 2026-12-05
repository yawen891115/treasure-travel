// The page and the Django app must plan over the same 38 places: core.js is the source, and
// app/data/boston_places.json is exported from it. If it fails, run `npm run export-catalog`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { INTERESTS, ORIGINS, PLACES } from "../src/core.js";

const catalog = JSON.parse(readFileSync(new URL("../../app/data/boston_places.json", import.meta.url)));

test("the app catalog matches the demo places", () => {
  assert.deepEqual(
    catalog.places,
    PLACES.map((p) => ({
      id: p.id, name: p.name, area: p.area, lat: p.lat, lng: p.lng, tags: p.tags,
      open: p.open, close: p.close, visit_minutes: p.visit, cost_per_person: p.cost, description: p.blurb,
    })),
  );
  assert.deepEqual(catalog.origins, ORIGINS);
  assert.deepEqual(catalog.interests, INTERESTS);
});
