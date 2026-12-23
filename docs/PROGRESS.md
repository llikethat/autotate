# Progress

## Phase 0: Scaffold — done, waiting for the owner's confirmation
- [x] Repository layout, Makefile, Compose mock profile, config
- [x] Database models and first migration
- [x] Health endpoints on api and segmenter; mock segmentation and depth
- [x] CI: lint, test, mock-stack smoke test
- [x] `make up-mock`, `make test`, `make lint` pass

## Spec revision (2026-12-23)
- [x] CLAUDE.md updated for directory scan, ShotGrid scope, departments, camera-aware keyframes

## Phase 1: Scan, ingest + viewer — done, waiting for the owner's confirmation
- [x] Folder browsing (studio share and uploads), chunked resumable upload
- [x] Sequence scan, frame-range detection, shot import
- [x] Ingest of image sequences and video to sRGB proxies, with OCIO
- [x] Shot tree and frame viewer with real frame numbers, keyboard control and playback
- [x] PNG, EXR and MOV fixtures
- [ ] Not measured: ingest time and disk use for long 4K sequences

## Code that no longer matches the spec (change it in the named phase)
- `TaskType` lacks `paint_shadow` and `clean_plate` (Phase 2).
- No `Department` or `AppSetting`; no `ScopeDoc.department`, `camera_motion`, `tracker_id`, `source` or
  `external_ref` columns (Phase 2 migration).
- The new settings are not in `config.py` or `.env.example` (Phases 2 and 3).

## Questions to settle
- Items added to CLAUDE.md section 15: ShotGrid access and fields, folder layout,
  moving-camera keyframes.
- One polygon per annotation cannot describe holes or split shapes. Decide before Phase 3.
- Local users and roles (CLAUDE.md section 12) are not assigned to a phase. Proposed: Phase 4.
- Phase 6: test how well Grounding DINO and SAM 2.1 isolate soft shadows.
- No login exists yet, so anyone who can open the web page can upload and import.
