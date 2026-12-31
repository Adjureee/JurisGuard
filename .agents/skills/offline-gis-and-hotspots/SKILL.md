---
name: offline-gis-and-hotspots
description: >-
  Work on JurisGuard's offline-only client address map, MapLibre GL / Leaflet
  layers, ADM3 city/municipality boundary matching, and barangay/city hotspot
  aggregation. Use when modifying backend/client_hotspots.py,
  frontend/src/utils/panaboCoordinates.ts, frontend/public/maps/, map/analytics
  map components, scripts/download_offline_map.py,
  scripts/build_city_province_index.py, or map/geocoding tests.
---

# Offline GIS & Client Hotspots Workflow

## Non-Negotiable Offline & Privacy Rules

1. **Zero External Map Requests at Runtime**:
   - Vector tiles (`frontend/public/maps/streets/`), glyphs, worker assets, and ADM3 boundaries must load exclusively from the JurisGuard frontend origin.
   - Never send client addresses, barangays, or coordinates to any third-party geocoder or tile server.
   - Only explicit setup scripts (e.g., `scripts/download_offline_map.py`) may access the network.
2. **Conservative Geographic Matching**:
   - Count distinct accessible client profiles; match city/municipality polygons conservatively against address text.
   - Leave ambiguous or multi-match addresses unresolved and excluded from mapped counts.
   - City markers use boundary bounding-box centers as approximate references—never infer residential coordinates, crime incidence, or legal status.

## Key Files

- `backend/client_hotspots.py`: Backend hotspot aggregation and address-to-city matching.
- `backend/bootstrap.py`: `BARANGAY_CENTROIDS` and location defaults.
- `frontend/src/utils/panaboCoordinates.ts`: Local coordinate lookup helpers.
- `frontend/public/maps/`: Offline OpenMapTiles vector tiles and ADM3 boundary data.
- `scripts/download_offline_map.py`, `scripts/build_city_province_index.py`, `scripts/verify_demo_map.py`: Offline asset preparation and demo map checks.

## Verification Steps

1. Backend hotspot & location tests:
   ```powershell
   .\backend\venv\Scripts\python.exe -m unittest tests/backend/test_client_hotspots.py tests/backend/test_case_location_defaults.py
   ```
2. Frontend map & geocoding contract tests:
   ```powershell
   node --test tests/frontend/client_map_data.test.cjs tests/frontend/dashboard_geocoding.test.cjs
   ```
3. Offline browser smoke test (blocks external requests, checks WebGL & responsive layout):
   ```powershell
   .\backend\venv\Scripts\python.exe tests/frontend/offline_map_browser_smoke.py
   ```
4. Frontend typecheck & build from `frontend/`: `npm run typecheck; npm run build`.
