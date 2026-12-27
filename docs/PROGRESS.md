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

## Phase 4: Review UI — done, waiting for the owner's confirmation
- [x] Approve, reject and correct an annotation; draw a new region (polygon or box); drag points
- [x] Timeline rows per track; flags panel with "convert to task" and "dismiss"
- [x] "Approve all" for a shot, and for a sequence with an optional minimum confidence
- [x] Sequence review list, least certain shot first
- [x] Reference images: upload or pick a frame, outline regions, edit phrase and note; regions
      become tasks of every shot they apply to; mock example detector, tested on and off
- [ ] Checked in a headless browser only (open, edit, draw, cancel). Not used by a person yet
- [ ] No way to add a point to, or remove one from, an existing outline; draw the piece again

## Phase 5: Export — see the Phase 5 entries in DECISIONS.md
- [x] PDF brief, JSON and annotated PNG zip per shot; only approved annotations
- [x] Export page: choose shots, generate, download
- [ ] PDF prints non-Latin text as squares (Helvetica only)
- [ ] Not measured: export time and zip size for long shots at 1920 px proxies

## Phase 6: Real models — code written; NOT yet run end to end in Docker
- [x] Real segmenter backend: Grounding DINO (base) and SAM 2.1 Hiera Large, loaded from local
      paths. Run on the development server's GPU outside Docker, on a 351-frame shot
- [x] VLM client for an OpenAI-compatible server: JSON-schema output, one retry, raw answer saved
      on failure, failure rate logged. Tested against a fake server only
- [x] Compose profiles `single-gpu` and `multi-gpu`, `vlm` service (vLLM v0.35.0), GPU segmenter
      image, `make up`, `make test-gpu`
- [x] Ran end to end in Docker on 2026-12-27 (`make up`, single-gpu), depth off: scope parse and
      the full pipeline on a 351-frame chroma shot succeeded; `make test-gpu` passes (3 tests)
- [ ] Results need tuning. Right: the person, the carried shoe, the treadmill. Wrong: "tracking
      markers" marked the shoe, the whole treadmill and a label; "shadow on floor" marked the
      floor, not a shadow; one flag boxed the person; one track has no name
- [ ] Not done: prompt and threshold tuning, the soft-shadow test, the run with depth on
- [ ] Not built: OWLv2 example detector and MoGe-3 depth. Their weights are not on this system

## Questions to settle
- Folder layout and the moving-camera keyframe rule (CLAUDE.md section 15).
- ASSUMPTION to confirm: outlines support holes and separate pieces (CLAUDE.md section 5). Built.
- Phase 6: test how well Grounding DINO and SAM 2.1 isolate soft shadows.
- No login in this build, so anyone who can open the web page can upload and change scope.
