// Writes app/data/boston_places.json from src/core.js, the catalog the Django app plans over.
//   npm run export-catalog
import { writeFileSync } from "node:fs";
import { INTERESTS, ORIGINS, PLACES } from "./src/core.js";

const catalog = {
  city: "Boston, MA",
  note: "Real Boston landmarks at approximate coordinates. Opening hours, prices and visit lengths are estimates written for this project, not live data. Verify before you go.",
  interests: INTERESTS,
  origins: ORIGINS,
  places: PLACES.map((p) => ({
    id: p.id, name: p.name, area: p.area, lat: p.lat, lng: p.lng, tags: p.tags,
    open: p.open, close: p.close, visit_minutes: p.visit, cost_per_person: p.cost, description: p.blurb,
  })),
};
writeFileSync(new URL("../app/data/boston_places.json", import.meta.url), JSON.stringify(catalog, null, 1) + "\n");
console.log(`Wrote ${catalog.places.length} places`);
