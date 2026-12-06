# Treasure Travel demo

One self-contained page: type a trip in plain words (or set limits), and a rule-based planner builds a route over 38 Boston places on a map. Every plan is checked for opening hours, budget, finish time and walking limit. The "How it works" charts show the offline ranking benchmark from `../training/results/`.

```bash
npm ci
npm test              # planner and catalog tests
npm run build         # writes index.html (Leaflet, fonts, CSS, JS inlined)
```

Open `index.html` directly, or host that one file anywhere. `.github/workflows/pages.yml` publishes it to GitHub Pages when run by hand.

| File | What |
|---|---|
| `src/core.js` | The 38 places, walking estimate, schedule checker, text matching, planner, request parser |
| `src/app.js`, `charts.js`, `styles.css`, `template.html` | The page |

The places come from `../app/data/boston_places.json`: real landmarks at approximate coordinates, with hours checked on the venues' own sites where the file says so. The page plans over each place's usual daily window; the website also applies per-day closures (for example Tuesdays). Walking time is straight-line distance at 4.5 km/h with a 1.3 street factor. The map tiles load from the internet (OpenStreetMap, CARTO).
