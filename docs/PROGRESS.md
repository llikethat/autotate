# Progress

## Phase 0: Scaffold — done, waiting for the owner's confirmation
- [x] Repository layout, Makefile, Compose mock profile, config
- [x] Database models and first migration
- [x] Health endpoints on api and segmenter; mock segmentation and depth
- [x] CI: lint, test, mock-stack smoke test
- [x] `make up-mock`, `make test`, `make lint` pass

## Spec revision (2026-12-23)
- [x] CLAUDE.md updated for directory scan, ShotGrid scope, departments, camera-aware keyframes

## Phase 1: Scan, ingest + viewer — not started

## Code that no longer matches the spec (change it in the named phase)
- `TaskType` is a fixed roto/paint enum; it becomes a per-department list (Phase 2).
- No `Department` or `AppSetting`; no `department`, `camera_motion`, `tracker_id`, `source` or
  `external_ref` columns (Phase 2 migration).
- The new settings are not in `config.py` or `.env.example` (Phases 2 and 3).

## Questions to settle
- Items added to CLAUDE.md section 15: ShotGrid access and fields, folder layout, departments,
  moving-camera keyframes.
- Licence cases 1-5 in `docs/LICENSES.md`. Case 2 is needed for Phase 1 if MOV/MP4 are used.
- One polygon per annotation cannot describe holes or split shapes. Decide before Phase 3.
- Local users and roles (CLAUDE.md section 12) are not assigned to a phase. Proposed: Phase 4.
