# Progress

## Phase 0: Scaffold — done, waiting for the owner's confirmation
- [x] Repository layout, Makefile, Compose mock profile, config
- [x] Database models and first migration
- [x] Health endpoints on api and segmenter; mock segmentation and depth
- [x] CI: lint, test, mock-stack smoke test
- [x] `make up-mock`, `make test`, `make lint` pass

## Phase 1: Ingest + viewer — not started

## Questions to settle
- Licence cases 1-5 in `docs/LICENSES.md`. Case 2 is needed for Phase 1 if MOV/MP4 are used.
- One polygon per annotation cannot describe holes or split shapes. Decide before Phase 3.
- Local users and roles (CLAUDE.md section 12) are not assigned to a phase. Proposed: Phase 4.
