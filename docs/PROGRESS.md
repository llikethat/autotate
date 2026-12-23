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

## Phase 2: Departments + scope — done, waiting for the owner's confirmation
- [x] Department definitions, Settings page, enabled departments stored in the database
- [x] Typed scope per show, sequence and shot, merged by level; `ScopeSource` with mock
- [x] Scope parsing as a worker job against the mock model; tasks can be added, edited, deleted
- [x] Upload of single videos and loose plate files, besides sequence folders
- [ ] Not tested: real language understanding. The mock model only matches keywords (Phase 6)

## Phase 3: Pipeline (mock) — done, waiting for the owner's confirmation
- [x] Shot type: pixel check, then the mock VLM
- [x] Camera motion by phase correlation; keyframes for static and moving cameras
- [x] Segmenter: detect on keyframes, propagate, re-detect and merge, visibility
- [x] Tracks, mask PNGs, outlines with holes and separate pieces
- [x] Depth order (mock or off), verify and describe, flags
- [x] Run one shot or a whole sequence; progress in the app; read-only outlines on keyframes
- [ ] Not tested: any real model. Mock regions are placed by a hash of the phrase, so they do
      not sit on the object they name
- [ ] Not measured: time and memory for long 4K shots

## Code that no longer matches the spec (change it in the named phase)
- Reference images, `ScopeItem.reference_region_id`, `EXAMPLE_BACKEND` and bulk approval (Phase 4).
- The VLM client has no `openai` call, structured output or retry yet (Phase 6).

## Questions to settle
- Folder layout and the moving-camera keyframe rule (CLAUDE.md section 15).
- ASSUMPTION to confirm: outlines support holes and separate pieces (CLAUDE.md section 5). Built.
- Phase 6: test how well Grounding DINO and SAM 2.1 isolate soft shadows.
- No login in this build, so anyone who can open the web page can upload and change scope.
