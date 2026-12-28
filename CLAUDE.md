# CLAUDE.md — Roto & Paint Scope Annotator

This file is the project brief and the working rules. Read it fully at the start of every session. Follow it exactly. If something here conflicts with a later instruction from the user, the user wins; then update this file.

## 1. What we are building

A web application for VFX studios, running on an internal network. A user points it at a directory, normally a **sequence**, whose subdirectories are **shots**. It:

1. reads every shot's plate (EXR or JPEG sequence, or MOV),
2. gets each shot's **scope of work** from text typed into the app; reading it from ShotGrid through the studio's in-house API is added later, in the studio environment,
3. picks key frames according to how the camera and objects move, and
4. produces **annotated frames** that tell the Roto and Paint team what to do on that shot, according to the roto and paint scope.

**Annotation is confined to roto and paint.** It covers roto (spline mattes), paint-out and cleanup areas (including shadow removal), clean plates, frame ranges and difficulty. The settings menu also lists the studio's other departments (animation, lighting, compositing, layout, camera matchmove, FX and so on) for possible future use; they need no annotation and produce none. A supervisor reviews, corrects and approves the annotations in the browser, then exports a brief.

The system must find and mark the regions on its own from the written scope. It must handle both chroma shots (green/blue screen) and non-chroma shots.

### Domain terms (use these words in code, UI, and prompts)

| Term | Meaning |
|---|---|
| Plate | The filmed footage for a shot, as scanned or delivered |
| Department | A studio team, e.g. `roto_paint`, `lighting`. Only `roto_paint` receives annotations |
| Production tracker | The studio's task management system, ShotGrid (now Autodesk Flow Production Tracking). The app never calls it directly |
| In-house API | The studio's own service on the internal network that serves ShotGrid data |
| Scope source | Where scope text comes from: the in-house API or typed text |
| Roto | Hand-drawn animated spline mattes isolating an object |
| Paint / cleanup | Removing unwanted things: wires, rigs, tracking markers, crew, boom mics, logos, blemishes, shadows |
| Clean plate | The plate with something painted out so only the background remains. The tool marks what the artist must remove; it does not create the clean plate |
| Chroma shot | Shot against green or blue screen. Work is usually garbage mattes, core mattes, edge/hair detail, markers on the screen, spill areas |
| Non-chroma shot | No screen. Isolation needs full roto |
| Garbage matte | Loose matte excluding everything that is not the subject |
| Core matte | Solid inner matte of the subject |
| Tracking markers | Crosses or dots placed on set for matchmove; usually painted out |
| Frame range | First and last frame number a task applies to. Always use the plate's real frame numbers (e.g. 1001–1096), never 0-based indexes, in anything a user sees |

## 2. Hard constraints

1. **No internet access at runtime.** No CDN scripts, no web fonts, no telemetry, no model downloads at startup. Every asset is bundled in the image or mounted from a volume. Set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` in every Python container.
   - In this build the app makes no outbound connection at all. The only one planned is to the studio's in-house API on the internal network (section 6a).
2. **All heavy computation runs server-side on GPU.** The browser only displays proxies and edits annotations. Never run model inference in the browser.
3. **Must run in two deployment modes from the same container images:**
   - a single GPU server using Docker Compose
   - a Kubernetes cluster with GPU nodes using the Helm chart in `deploy/helm/`
4. **Models are swappable by configuration.** No model name is hard-coded in application logic. The VLM is reached only through an OpenAI-compatible HTTP API.
5. **Plates are read-only.** Never write to, move, or modify source plates. All derived files go under `DATA_ROOT`. Files uploaded by artists are written once to `UPLOADS_ROOT` and are read-only from then on; an upload never overwrites a different file.
6. **A human approves everything.** Model output is always status `proposed` until a supervisor approves it.
7. **Model licences.** This is the owner's most important requirement, and it covers models only.
   - Models: Apache 2.0 or MIT only, for both code and weights.
   - **Approved exception:** MoGe-3 ViT-L. Its code is MIT (DINOv2 parts Apache 2.0) but its published weights are CC BY-NC-SA 4.0, non-commercial only. It stays optional and off by default.
   - Libraries, operating system components and other existing software (including FFmpeg and NVIDIA CUDA) may be used freely. Do not raise their licences with the owner.
   - `docs/LICENSES.md` records the licence of every model. Check it before adding or changing a model.

## 3. Architecture

Six services. Keep them separate; do not merge GPU code into the API.

| Service | Tech | GPU | Responsibility |
|---|---|---|---|
| `web` | React + TypeScript + Vite, served by nginx | no | UI: shot browser, frame viewer, annotation overlay and editor, review, export |
| `api` | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 | no | REST API, auth, settings, directory scan, job creation, serves proxies and annotation data |
| `worker` | Python, Celery | no | Scope fetch from the scope source, ingest (OpenImageIO, OpenColorIO, FFmpeg, FFprobe), keyframe selection, pipeline orchestration, export rendering |
| `vlm` | vLLM OpenAI-compatible server | yes | Runs the vision-language model (Qwen-VL or Gemma) |
| `segmenter` | Python, FastAPI, PyTorch | yes | Open-vocabulary detection (Grounding DINO), detection from an example image (OWLv2, optional), segmentation and video tracking (SAM 2.1 Hiera Large), and optional depth estimation (MoGe-3 ViT-L) |
| infra | PostgreSQL, Valkey | no | Database; Celery broker and result backend. Valkey speaks the Redis protocol |

Storage: plates are on a studio file share (or a local or NFS-mounted folder of the server) mounted read-only at `PLATES_ROOT`. Artists whose plates are on their own computer upload them through the web UI into `UPLOADS_ROOT`. Derived data (proxies, masks, exports) is written to `DATA_ROOT`. Model weights are mounted read-only at `MODELS_ROOT`.

### Why two models

The VLM is good at reading the breakdown and reasoning about what is in scope. It is not reliable at pixel-accurate localization. The segmenter is good at finding and masking a thing named by a short noun phrase, and at tracking it through the shot, but it cannot interpret a breakdown. So:

- **VLM = planner and verifier.** It turns scope text into short target phrases, then confirms which candidate regions really match, and writes the artist instruction.
- **Segmenter = localizer.** It produces masks, boxes, and per-frame tracks. Inside the service this is two models in sequence: Grounding DINO turns a text phrase into boxes on a single frame; SAM 2.1 turns those boxes into masks and propagates them through the shot. Grounding DINO has no video memory and SAM 2.1 does not understand text, so each needs the other.
- **Example detector = optional helper.** OWLv2 finds, on a keyframe, things that look like a region a user outlined on a reference image. It is used only for ScopeItems that come from a reference image (section 6b). It returns boxes; SAM 2.1 still makes the masks. The pipeline must work fully with it turned off.
- **Depth model = optional helper.** MoGe-3 estimates depth from a single frame. It is used only to add depth ordering to annotations (section 6, step 6). The pipeline must work fully with it turned off.

**Rule: never use coordinates generated by the VLM as geometry.** Geometry always comes from the segmenter or from a human edit. The VLM only selects among numbered candidates.

## 4. Repository layout

Create exactly this layout. Do not invent extra top-level folders.

```
.
├── CLAUDE.md
├── Makefile
├── docker-compose.yml
├── .env.example
├── pyproject.toml      # One dependency group per Python service, one uv.lock
├── .github/workflows/  # CI
├── services/
│   ├── api/            # FastAPI app, models, migrations, tests
│   ├── worker/         # Celery tasks: ingest, pipeline, export
│   ├── segmenter/      # GPU service wrapping the segmentation model
│   └── web/            # React app
├── packages/
│   └── common/         # Shared Python: Pydantic schemas, config, clients
├── prompts/            # VLM prompt templates as .md files, one per pipeline step
│   └── departments/    # One definition (.json) per department
├── deploy/
│   ├── helm/           # Helm chart
│   └── airgap/         # Scripts to save images and bundle weights for offline install
├── tests/
│   ├── fixtures/       # Small test sequences (PNG, 16 frames, 480p) and sample breakdowns
│   └── e2e/
└── docs/
    ├── DECISIONS.md    # One short entry per non-obvious decision
    └── PROGRESS.md     # Phase checklist; update at the end of every session
```

## 5. Data model

Define these as SQLAlchemy models in `services/api` and as Pydantic schemas in `packages/common`. The Pydantic schemas are the single source of truth; generate the TypeScript types for `web` from the FastAPI OpenAPI document, do not hand-write them.

- **Show** → has many **Sequence** → has many **Shot**. A show is a ShotGrid project.
- **Department**: `code`, `name`, `annotates` (true only for `roto_paint`). Defined in `prompts/departments/`, so listing another department needs no code change. Which departments are enabled is a setting stored in the database.
- **AppSetting**: `key`, `value`. Holds what the settings menu edits.
- **ScopeDoc**: `id`, `level` (`show` | `sequence` | `shot`), `owner_id`, `department`, `source` (`typed` | `studio_api` | `mock`), `external_ref` (nullable), `raw_text`, `created_at`. A null `department` applies to every department. Scope is inherited: a shot's effective scope is show scope + sequence scope + shot scope. Shot-level text overrides sequence-level, which overrides show-level, when they conflict.
- **Shot**: `id`, `sequence_id`, `code` (e.g. `SQ010_SH0040`), `plate_root` (`plates` | `uploads`), `plate_path` (relative to that root; a sequence is written with a `%0Nd` frame field), `plate_kind` (`sequence` | `video`), `first_frame`, `last_frame`, `width`, `height`, `fps`, `missing_frames`, `format_info`, `colorspace` (frame range, size and colour space are null until ingest), `shot_type` (`chroma_green` | `chroma_blue` | `non_chroma` | `unknown`), `camera_motion` (`static` | `moving` | `unknown`), `keyframes` (list of frame numbers, empty until step 4), `tracker_id` (nullable), `status`.
- **ScopeItem** (produced by scope parsing or from a reference region, one per task): `id`, `shot_id`, `task_type`, `target_phrase`, `description`, `priority`, `source_level`, `reference_region_id` (nullable; added in Phase 4).
  - `task_type` is one of: `roto`, `garbage_matte`, `core_matte`, `paint_marker`, `paint_wire_rig`, `paint_object`, `paint_shadow`, `clean_plate`, `paint_cleanup`, `other`.
  - `target_phrase` is a short noun phrase of 1 to 5 words for the segmenter, e.g. `boom microphone`, `tracking marker`, `man in red jacket`.
- **Annotation**: `id`, `shot_id`, `scope_item_id` (nullable), `frame`, `task_type`, `bbox`, `polygon`, `mask_path`, `label`, `instruction`, `complexity` (`low` | `medium` | `high`), `complexity_reasons` (list of strings), `confidence` (0–1), `source` (`model` | `human`), `status` (`proposed` | `approved` | `rejected`), `track_id`, `depth_order` (nullable integer; 1 = nearest to camera among annotations on that frame; null when depth is off).
- **Track**: `id`, `shot_id`, `scope_item_id`, `first_frame`, `last_frame`, `visible_ranges` (list of `[start, end]`). One track per object instance followed through the shot.
- **Flag**: something the model noticed that is NOT in the written scope (e.g. an unlisted crew reflection). Fields: `shot_id`, `frame`, `bbox`, `note`. Flags are never tasks. They are shown separately as "Not in scope — confirm with supervisor".
- **Reference** (Phase 4): an example image a user supplies for a sequence or a shot. Fields: `id`, `level` (`sequence` | `shot`), `owner_id`, `image_path` (a proxy-sized sRGB JPEG under `DATA_ROOT`), `width`, `height`, `created_at`. A sequence-level reference applies to every shot of the sequence.
- **ReferenceRegion** (Phase 4): one outlined item on a Reference. Fields: `id`, `reference_id`, `task_type`, `polygon`, `bbox`, `note` (what the artist must do), `target_phrase` (1 to 5 words; written by the VLM from the outlined region, editable by the user).
- **Job**: `id`, `shot_id`, `kind`, `state`, `progress`, `error`, timestamps. Running a sequence creates one job per shot, so one failed shot does not stop the others.

**Outlines (ASSUMPTION, chosen by the project coordinator on 2026-12-23; the owner has not confirmed it).** One annotation's `polygon` can describe an object with holes (for example the gap between an arm and the body) and with separate pieces. It is a list of pieces, each an outer ring with zero or more hole rings.

### Coordinate convention

All geometry is stored **normalized 0.0–1.0, origin top-left, x right, y down**, relative to the full plate resolution. Convert only at the edges: to pixels for drawing, and to bottom-left origin when exporting to Nuke (later phase). Write this conversion once in `packages/common/geometry.py` with unit tests.

## 6. Pipeline

Each step is one Celery task. Each task is idempotent and can be re-run alone. Each writes its result to the database before the next starts.

0. **Scan.** Input: a directory under `PLATES_ROOT` or `UPLOADS_ROOT`, normally a sequence. Each immediate subdirectory is one shot, and its folder name is the shot code. Search inside each shot folder for EXR, JPEG (also DPX, PNG, TIFF) sequences and MOV/MP4 files. Show what was found and let the user confirm before creating shots. When a shot has more than one candidate plate, propose EXR first, then other image sequences, then video, and let the user change it. A folder with no plate is listed as skipped with the reason.
1. **Ingest.** Input: the confirmed plate of one shot (a frame sequence or one video file). Read MOV and MP4 with FFmpeg and FFprobe, run as separate programs. Detect the frame range from filenames; video frames are numbered from `VIDEO_START_FRAME` (ASSUMPTION, default 1001). Missing frames are reported and the rest are ingested. Read with OpenImageIO (EXR, DPX, PNG, JPG, TIFF) or ffmpeg (MOV, MP4). Convert to display sRGB using OpenColorIO with the config at `OCIO_CONFIG` and the shot's `colorspace`. Write JPEG proxies (long edge 1920 px) and thumbnails (long edge 320 px) under `DATA_ROOT/{shot_id}/`. **Models only ever see these sRGB proxies, never raw linear or log data.**
2. **Classify shot type.** First a deterministic check: convert sampled proxies to HSV and measure the fraction of pixels in a saturated green band and a saturated blue band. Above a threshold (configurable, start at 25%) → chroma candidate. Then ask the VLM to confirm using 3 frames. Save `shot_type`.
3. **Fetch and parse scope.** Read the shot's scope text from the scope source (section 6a) and save it as a ScopeDoc. Build the effective scope text (section 5 inheritance). The shot's text may describe work for several departments. Send it to the VLM with 3 representative frames and the `shot_type`; the prompt tells it to pick out **only the roto and paint work**, including work implied by another request (for example a shadow to remove), and to ignore the rest. The VLM returns a JSON list of ScopeItems; an empty list is listed as "no roto and paint work found", and a shot with no scope text as "no scope found". For chroma shots the prompt must tell the VLM to think in terms of garbage mattes, core mattes, edge detail, markers on the screen, and objects crossing the screen edge. For non-chroma shots, full roto.
4. **Select keyframes.** Keyframes are where detection runs and what the artist is shown; tracking still covers every frame. Cap at `MAX_KEYFRAMES` (default 12). **Owner's rule (2026-12-27): a static camera with nothing new in the shot gets one keyframe, the first frame. More keyframes come only from a moving camera or from new objects.**
   - **Camera motion.** Cut the downscaled grayscale proxies into tiles and estimate each textured tile's shift between consecutive frames (phase correlation, NumPy). The camera's shift is the one that more than half of those tiles share; otherwise it is zero. This keeps a large moving subject in front of a fixed background from counting as a camera move. The camera is `static` when the accumulated shift never exceeds `CAMERA_STATIC_THRESHOLD` (start 0.02 of frame width).
   - **Static camera.** The first frame. Another keyframe when more than `KEYFRAME_NEW_CONTENT` (start 0.05) of the pixels in a band along the frame edges have changed since the last keyframe, which means something entered or left the frame (ASSUMPTION: new objects come in through the frame edge; one that appears in the middle of the frame is not noticed, and the user adds it by hand).
   - **Moving camera.** The first frame, and a new keyframe each time the view has shifted more than `KEYFRAME_VIEW_SHIFT` (start 0.15 of frame width) since the previous one.
   - Phase correlation measures translation only. A zoom or rotation without translation is not seen as a camera move.
5. **Localize.** For every ScopeItem, call the segmenter's video endpoint with `target_phrase`, the proxy folder, and the keyframe list. Inside the segmenter:
   1. **Detect on keyframes.** Run Grounding DINO on each keyframe with the phrase. Grounding DINO expects lowercase text with each phrase ending in ` .` (space, full stop). Keep boxes above `GDINO_BOX_THRESHOLD` (start 0.30) and `GDINO_TEXT_THRESHOLD` (start 0.25). Apply non-maximum suppression (IoU 0.5). Drop boxes covering more than 90% of the frame.
   2. **Segment.** Give each kept box to the SAM 2.1 image predictor as a box prompt to get a mask.
   3. **Propagate.** (Owner's decision, 2026-12-27: a pre-analysis in step 4 picks the frames that changed, and objects are tracked only through those. A frame is used when more than `TRACKING_FRAME_CHANGE` (start 0.05) of its pixels differ from the last used frame, or `TRACKING_MAX_GAP` (start 12) frames have passed; the first frame, the last frame and the keyframes are always used. Masks and visible ranges exist for those frames only.) Load those frames of the proxy folder into the SAM 2.1 video predictor. Add the first keyframe's masks as objects, propagate forward and backward through the whole shot.
   4. **Re-detect and merge.** On each later keyframe, compare the Grounding DINO masks with the propagated masks on that frame. A detection with mask IoU ≥ 0.5 against an existing object is the same object (do nothing). A detection with no match is a new object that entered the shot: add it as a new object at that keyframe and propagate again. This is how objects that are not visible on the first frame get found.
   5. **Visibility.** An object is visible on a frame when its propagated mask area is above 0.01% of the frame. Build `visible_ranges` from that.

   The worker saves Tracks, saves masks as PNG files, and saves simplified polygons (Douglas–Peucker) in the database.

   Practical rules: the SAM 2.1 video predictor needs a folder of JPEG frames with integer file names; create a symlink folder under `DATA_ROOT` that maps real frame numbers to that naming, and map back in results. Run the video predictor on the proxies, not on full-resolution plates. Keep frames on CPU and move them to GPU in batches so a 300-frame shot does not exhaust VRAM. Free the predictor state after each shot.
6. **Depth order (optional, only when `DEPTH_BACKEND` is not `none`).** For each keyframe, call the segmenter's depth endpoint to get a depth map. For each candidate mask on that frame, take the median depth inside the mask. Rank candidates nearest-first and save as `depth_order`. If two candidates' boxes overlap, record which is in front; this is passed to the next step as evidence for the `occlusion` complexity reason. Depth is estimated per frame and is not stable frame to frame, so use it only for ordering within one frame. Never compare depth values across frames, and never show metric distances in the UI.
7. **Verify and describe.** For every ScopeItem and keyframe, draw the candidate regions on the proxy as numbered outlines (set-of-marks style) and send that image to the VLM with the ScopeItem. The VLM returns: which numbers match, `complexity`, `complexity_reasons` (from a fixed list: `motion_blur`, `fine_hair`, `transparency`, `occlusion`, `fast_motion`, `soft_focus`, `small_target`, `screen_edge_crossing`), and a one- to two-sentence `instruction` for the artist. Create Annotations with status `proposed`. Discard candidates the VLM rejects.
8. **Flag unlisted items.** One VLM call per keyframe: "list anything visible that would normally need cleanup but is not in this scope". Run each returned phrase through the segmenter's image endpoint to get a box. Save as Flags.
9. **Ready for review.** Set shot status to `needs_review`.

### 6b. Reference images (owner's decision, 2026-12-23; built in Phase 4, real model in Phase 6)

A user can give an example instead of, or in addition to, written scope.

1. The user uploads one image for a sequence or a shot, or picks a frame of an ingested shot. The image is stored as a Reference.
2. The user outlines each item on it in the app (the same polygon tool as review), picks a task type and types a short note. Each outline is a ReferenceRegion. **Outlines are drawn in the app.** An image with annotations already painted into its pixels is not read (ASSUMPTION: reading painted-in marks is too unreliable to build on).
3. One VLM call per Reference, with the regions drawn as numbered outlines, writes a `target_phrase` for each region. The user can edit it.
4. In step 3 of the pipeline, every ReferenceRegion that applies to a shot becomes one ScopeItem of that shot, with `reference_region_id` set, `description` = the note, and `source_level` = the Reference's level. These are added to the ScopeItems parsed from text.
5. In step 5, a ScopeItem with `reference_region_id` is localized on each keyframe by the example detector (OWLv2 image-guided detection: query = the Reference image cropped to the region's box) when `EXAMPLE_BACKEND` is not `none`, and by Grounding DINO with the `target_phrase` otherwise. The boxes then go through SAM 2.1 exactly as for text.
6. Step 7 verifies these candidates like any others, and is also shown the reference crop.

Expected to work for things that look the same in every shot (markers, rigs, logos, a costume). Expected to work poorly for shadows and cleanup patches. Not tested until Phase 6.

### 6a. Scope sources

One Python interface, `ScopeSource`, in `packages/common`: find a shot in the source and return its scope text. Implementations: `typed`, `mock` (fixture JSON) and `studio_api`. Other sources can be added behind the same interface.

- **This build (owner's decision, 2026-12-23):** users upload plates or videos, or pick them from a folder the server can reach, and type the scope of work into a field. `studio_api` is **not built here**. The owner adds it later in the studio environment, where the in-house API is available. Do not guess its contract.
- `studio_api` will call that API, which serves ShotGrid data.
- The scope is a **shot-level field**, called `VFX Scope` or `VFX Description`. The field name is configurable in `SCOPE_FIELD`, a list tried in order (ASSUMPTION: the name varies between shows).
- The connection is **read-only** (ASSUMPTION): nothing is written back.
- A shot folder is matched to a ShotGrid shot by shot code (ASSUMPTION, for the later connector).
- Typed scope always works and can override or add to fetched text. Show and sequence level scope is typed.
- An API error fails that shot's job with a readable message. It never falls back silently to empty or old scope.

### VLM call rules

- Use the `openai` Python client pointed at `VLM_BASE_URL`. Model name from `VLM_MODEL`.
- Every call requests **structured JSON output constrained by a JSON schema** generated from the Pydantic model. Check the installed vLLM version's documentation for the exact request parameter; do not guess it.
- Validate every response with Pydantic. On validation failure, retry once with the validation error appended. If it fails again, mark the step failed with the raw response saved. Never silently accept malformed output.
- Prompts live in `prompts/*.md` as templates. Do not write prompt text inline in Python.
- Keep temperature at 0 for all pipeline calls.
- Send at most 4 images per call, each downscaled to long edge 1280 px.

### Segmenter service API

Wrap the model behind this small HTTP API so the model can be replaced without touching the worker.

- `POST /v1/segment/image` — body: image path, list of phrases → per phrase: list of `{mask_rle, bbox, score}`.
- `POST /v1/segment/video` — body: proxy folder path, frame range, keyframe list, optionally the list of frames to track through, phrase, and optionally an example (`{image_path, bbox}`, Phase 4) → list of instances, each with per-frame `{frame, mask_rle, bbox, score}`. With an example and `EXAMPLE_BACKEND` not `none`, detection uses the example instead of the phrase.
- `POST /v1/segment/refine` — body: image path, the current outline, a rough region, `add` or `remove` → the new outline.
- `POST /v1/depth/image` — body: image path → path of a saved 16-bit PNG relative depth map plus a validity mask. Returns 404 when `DEPTH_BACKEND=none`.
- `GET /healthz`, `GET /readyz` (ready only after weights are loaded).

Paths are passed by reference (shared volume), not uploaded as bytes.

Inside the service, define four small Python interfaces — `Detector`, `ExampleDetector` (Phase 4), `Segmenter`, `DepthEstimator` — each with a real and a mock implementation. The worker never imports model code; it only calls this HTTP API. Load all enabled models once at startup and keep them in memory. Handle one video request at a time per GPU (a lock or a single worker process); queue the rest.

## 7. Mock mode (required — build this first)

Development and CI machines may have no GPU. Both model backends must have a mock implementation selected by environment variable:

- `VLM_BACKEND=mock` → returns deterministic, schema-valid JSON from fixture files.
- `SEGMENTER_BACKEND=mock` → returns deterministic rectangles and ellipses as masks.
- `EXAMPLE_BACKEND=mock` (Phase 4) → returns the same deterministic box on every keyframe. `EXAMPLE_BACKEND=none` disables example detection; tests must cover both.
- `DEPTH_BACKEND=mock` → returns a vertical gradient as the depth map. `DEPTH_BACKEND=none` disables depth; tests must cover both.

The whole pipeline, the UI, and all tests must pass in mock mode with `make test`. Real-model behaviour is tested separately with `make test-gpu`, which is skipped when no GPU is present.

## 8. Web UI

Pages:

0. **Settings** — enable departments (multiple choice; only roto and paint produces annotations, and the others are marked as such). Settings for the in-house API (address, scope field name, "Test connection"; any key stays in the server's secret configuration) come with the later connector.
1. **Shows / Sequences / Shots** — tree browser with status badges. Add shots by browsing to a sequence directory on the studio share or among the uploads, and confirming the scan result. A folder on the artist's own computer can be uploaded in chunks; choosing it again resumes an interrupted upload. Run the pipeline on one shot or the whole sequence.
2. **Scope editor** — text area per level (show, sequence, shot), plus any text fetched from a scope source. Shows the effective merged scope for a shot and the parsed ScopeItems. ScopeItems can be edited, added, deleted, and the pipeline re-run from step 5.
3. **Shot review** (the main page):
   - Frame viewer with timeline scrubber showing real frame numbers. Keyboard: left/right = one frame, shift = ten frames, space = play.
   - Overlay drawn on an HTML canvas over the proxy: polygon outline + label per annotation, coloured by `task_type`. Fixed colour per task type, defined once in a theme file.
   - Timeline rows, one per Track, showing visible ranges as bars.
   - Side panel listing annotations for the current frame: task type, instruction, complexity, confidence. Buttons: approve, reject, edit.
   - Edit mode: drag polygon points, draw a new polygon or box, change task type, edit instruction text. Human edits set `source=human`.
   - **Add or remove an area (owner's decision, 2026-12-28):** in edit mode the user draws a rough polygon or box over an area and chooses "Add this area" or "Remove this area". The segmenter solves again: SAM 2.1 finds the exact edge of what the rough region points at, and that is added to the outline or cut out of it. The result is saved at once as a human edit.
   - **Layout and keyframes (owner's decisions, 2026-12-28):** the picture and timeline are on the left and the regions of the current frame are beside them, one card each; clicking a region on the picture selects its card. A keyframe can be deleted from the keyframe row; its annotations and flags go with it, and the last keyframe cannot be deleted.
   - Flags shown in a separate panel with "convert to task" and "dismiss".
   - "Approve all" for the shot, with a confirmation dialog.
   - **Bulk approval for many shots (owner's decision, 2026-12-23):** "Approve all" for a whole sequence, with an optional minimum confidence so that only annotations at or above it are approved. The sequence view lists its shots with the number of proposed annotations and the lowest confidence, lowest first, so a supervisor opens only the doubtful shots. Approval is still a human action (section 2, item 6); nothing is approved automatically.
   - **References** (section 6b): add a reference image to a sequence or shot, outline regions on it, edit the phrase and note.
4. **Export** — choose shots → generate brief.

UI rules: no external fonts or scripts; all dependencies installed from the package registry at build time and bundled. Dark theme by default (artists work in dark rooms). Desktop only, minimum width 1440 px.

## 9. Export

- **PDF brief per shot**: header (show, sequence, shot code, frame range, resolution, shot type), the effective scope text, then one section per ScopeItem with: the best keyframe rendered with overlays, frame ranges, complexity, and instruction. Then a "Not in scope — confirm" section listing Flags. Render server-side in the worker with ReportLab.
- **JSON export**: all approved annotations and tracks for the shot in the Pydantic schema.
- **Annotated frames**: PNG keyframes with overlays burned in, zipped.

Only `approved` annotations appear in exports.

## 10. Configuration

All configuration comes from environment variables, loaded by one Pydantic `Settings` class in `packages/common/config.py`. Provide `.env.example` with every variable and a comment.

Required variables: `PLATES_ROOT`, `DATA_ROOT`, `MODELS_ROOT`, `OCIO_CONFIG`, `DATABASE_URL`, `REDIS_URL`, `VLM_BACKEND`, `VLM_BASE_URL`, `VLM_MODEL`, `SEGMENTER_BACKEND`, `SEGMENTER_BASE_URL`, `GDINO_MODEL_PATH`, `GDINO_BOX_THRESHOLD`, `GDINO_TEXT_THRESHOLD`, `SAM2_CHECKPOINT_PATH`, `SAM2_CONFIG`, `SAM2_REPO_PATH` (the local checkout of the SAM 2 source code), `DEPTH_BACKEND` (`none` | `moge` | `mock`), `MOGE_MODEL_PATH`, `EXAMPLE_BACKEND` (`none` | `owlv2` | `mock`), `OWLV2_MODEL_PATH`, `OWLV2_THRESHOLD`, `MODEL_REPOS_ROOT`, `MAX_KEYFRAMES`, `CHROMA_THRESHOLD`, `CAMERA_STATIC_THRESHOLD`, `KEYFRAME_VIEW_SHIFT`, `KEYFRAME_NEW_CONTENT`, `TRACKING_FRAME_CHANGE`, `TRACKING_MAX_GAP`, `PROMPTS_ROOT`, `UPLOADS_ROOT`, `VIDEO_START_FRAME`, `SCOPE_SOURCE` (`typed` | `mock`; `studio_api` later), `VLM_GPU_MEMORY_FRACTION`, `VLM_MAX_MODEL_LEN`. Compose also reads `MODEL_REPOS_HOST_DIR` and `VLM_MODEL_HOST_DIR`, the host folders mounted read-only into the `segmenter` and `vlm` containers. `SCOPE_API_URL`, `SCOPE_API_KEY` and `SCOPE_FIELD` come with the later connector.

Values edited in the settings menu are stored in the database and override the environment defaults. API keys are read only from the environment or a Kubernetes Secret and are never logged or returned by the API.

### Model defaults (confirm before mirroring weights)

| Role | Default | Alternate | Notes |
|---|---|---|---|
| VLM | Qwen3-VL Instruct, 8B class | Gemma 4 (multimodal variant) | Served by vLLM. Pick the size that fits the GPU; see sizing below |
| Detector | Grounding DINO | — | Text phrase → boxes on one frame. Loaded from the local repository; find out which checkpoint (Swin-T or Swin-B) is there by inspecting it |
| Segmenter / tracker | SAM 2.1 Hiera Large | Smaller SAM 2.1 Hiera variant if VRAM is short | Box → mask, and mask propagation through video |
| Example detector (optional) | OWLv2 large, patch 14, ensemble | off | Example image region → boxes on one frame. Apache 2.0. Loaded from a local folder. Default `EXAMPLE_BACKEND=none` until Phase 6 |
| Depth (optional) | MoGe-3 ViT-L | off | Per-frame depth for ordering only. Default `DEPTH_BACKEND=none` until Phase 6 |

### Local model repository (how models are loaded)

Grounding DINO, SAM 2.1 Hiera Large, OWLv2 and MoGe-3 ViT-L are loaded from a **local repository on the inference system**: the model source code and the checkpoint files are already on disk. Follow these rules:

1. **Never load from a hub.** Do not call `from_pretrained` with a hub ID, `torch.hub.load` with a remote source, or any function that would download code or weights. Always pass local filesystem paths.
2. **Ask the user for the repository root path** at the start of Phase 6 and set it as `MODEL_REPOS_ROOT`. Then list its contents and read each model's README and loading code before writing any wrapper. Do not assume the folder layout, config file names, or checkpoint file names; discover them.
3. **Import model code from the local repository**, not from a package index. In the `segmenter` image, either install each model's source with `pip install --no-index --no-deps -e <path>` or add the path to `PYTHONPATH`. Choose whichever the repository's own instructions support, and record the choice in `docs/DECISIONS.md`.
4. **Record what is there.** For each model write down in `docs/DECISIONS.md`: path, checkpoint file name, git commit or version if available, and the Python and PyTorch versions it needs. If two models need conflicting dependency versions, stop and tell the user; do not upgrade or patch the model code.
5. **Do not modify files in the local repository.** Treat it as read-only. Wrapper code lives in `services/segmenter/`.
6. **Mount, do not copy, for development.** Compose and Helm mount `MODEL_REPOS_ROOT` read-only into the `segmenter` container. The air-gap bundle step (Phase 7) is where a copy is made.
7. **Fail clearly at startup.** If a configured path or checkpoint is missing, the service exits with a message naming the missing path. `/readyz` returns 200 only after every enabled model has loaded and run one warm-up inference.

The VLM weights (Qwen-VL and Gemma) are in the same local repository. vLLM serves them from that local folder: pass the local path to vLLM, never a hub ID. Mount `MODEL_REPOS_ROOT` read-only into the `vlm` container as well. `MODELS_ROOT` and `MODEL_REPOS_ROOT` may be set to the same path. Do not hard-code repo IDs; read local paths from config. Record the chosen models, versions, and licences in `docs/DECISIONS.md`.

### GPU sizing guidance

- `vlm` and `segmenter` each request one whole GPU. On Kubernetes they are separate Deployments on separate GPUs.
- On a single-GPU server both must share one card: use a smaller or quantized VLM and cap vLLM's GPU memory fraction so the segmenter fits. Provide two Compose profiles: `single-gpu` and `multi-gpu`.
- Measure real VRAM use with `nvidia-smi` on the target hardware and record it in `docs/DECISIONS.md`. Do not rely on estimates.

## 11. Deployment

### Docker Compose (single server)

`docker-compose.yml` defines all services. GPU services use the NVIDIA runtime. `docker compose --profile mock up` must start the full stack with mock backends and no GPU.

### Kubernetes (Helm chart in `deploy/helm/`)

- One Deployment per service. `vlm` and `segmenter` set `resources.limits."nvidia.com/gpu": 1` and accept `nodeSelector` and `tolerations` from values.
- Image registry is a single value (`global.imageRegistry`) so the chart works with a private intranet registry.
- Volumes: `PLATES_ROOT` (ReadOnlyMany), `MODELS_ROOT` (ReadOnlyMany), `DATA_ROOT` (ReadWriteMany), `UPLOADS_ROOT` (ReadWriteMany). All given as existing PVC names in values.
- `vlm` and `segmenter` have a `startupProbe` with a long timeout (model loading takes minutes) and a `readinessProbe` on `/readyz` or the vLLM health endpoint.
- Include a `NetworkPolicy` that denies all egress outside the namespace except DNS. When the in-house API connector is added, also allow that address, only from the `api` and `worker` pods.
- `worker` replica count is a value; GPU service replica counts are values. No autoscaling in the first version.
- `helm lint` and `helm template` must pass in CI.

### Air-gapped install (`deploy/airgap/`)

Scripts to: (1) build all images and `docker save` them to tar files, (2) load and push them to a private registry, (3) copy model weights into the layout expected under `MODELS_ROOT`. Document the full procedure in `deploy/airgap/README.md`.

## 12. Build phases

Work on **one phase at a time, in order**. Do not start the next phase until the current one meets its acceptance criteria and the user confirms. (Owner's decision, 2026-12-24: Phases 4, 5 and 6 were built in one go, before Phases 0 to 3 were confirmed.) Update `docs/PROGRESS.md` at the end of each session.

| Phase | Deliver | Acceptance criteria |
|---|---|---|
| 0. Scaffold | Repo layout, Makefile, Compose with mock profile, config, database models and first migration, health endpoints, CI lint + test | `make up-mock` starts everything; `make test` passes; `GET /healthz` returns 200 on api and segmenter |
| 1. Scan, ingest + viewer | Folder browsing and upload in the web UI, sequence directory scan, ingest task, proxy generation with OCIO, shot browser, frame viewer with scrubber | Scanning a fixture sequence creates one shot per subfolder; PNG and EXR shots ingest; viewer scrubs with correct frame numbers |
| 2. Departments + scope | Settings menu, department definitions, `ScopeSource` with typed and mock implementations, scope editor, inheritance merge, scope parsing against mock VLM, ScopeItem CRUD | Mock shot scope mentioning several departments produces only roto and paint ScopeItems; merge precedence covered by unit tests |
| 3. Pipeline (mock) | Steps 2 and 4 to 8 with mock backends, camera-motion keyframes, sequence batch run, job progress in UI | One click runs the full pipeline on the fixture sequence and produces proposed annotations, tracks, and flags; keyframe tests cover a static and a moving camera |
| 4. Review UI | Overlay, timeline tracks, approve/reject/edit, polygon editing, flags panel, bulk approval for a sequence, reference images with the mock example detector (section 6b) | A user can correct a polygon, change an instruction, approve a shot and a sequence; a region outlined on a reference image produces proposed annotations on every shot of the sequence; all edits persist after reload |
| 5. Export | PDF brief, JSON, annotated PNG zip | Exports contain only approved annotations; PDF renders with no network access |
| 6. Real models | vLLM integration; real Grounding DINO + SAM 2.1 backend; real OWLv2 example detector, and a test of how well reference images work; threshold and prompt tuning; test how well soft shadows can be isolated (expected to be hard, not yet tested); `make test-gpu`; then MoGe-3 depth as the last item | Pipeline runs end to end on a GPU with real weights, first with depth off and then with depth on; structured output validation failure rate is logged |
| 7. Kubernetes + air-gap | Helm chart, NetworkPolicy, air-gap scripts and README | `helm lint` passes; install procedure documented step by step |
| Later (not in this build) | In-house API connector and login (both added by the owner in the studio environment), Nuke / Silhouette shape export, writing back to ShotGrid, ftrack / Kitsu support, bid-hours estimation | — |

**No login in this build** (owner's decision, 2026-12-23): it is added later in the studio environment. Anyone who can reach the web page can use it, so run it only on a trusted network. When login is added, keep it behind one dependency, with two roles, `supervisor` (can approve and export) and `viewer`.

## 13. Working rules for Claude Code

1. **Start each session** by reading this file and `docs/PROGRESS.md`. State which phase you are in and what you will do in this session before writing code.
2. **Make small changes.** One feature per commit. Run `make lint` and `make test` before saying a task is done. If a test fails, fix it; do not delete or skip the test.
3. **Do not add features that are not in this file.** If you think something is missing, ask the user.
4. **Do not add a dependency** without a one-line reason in `docs/DECISIONS.md`. Prefer libraries already listed here.
5. **Ask before guessing** when a requirement is unclear, when a library API is uncertain, or when a choice affects the data model. For library APIs, read the installed package's documentation or source instead of relying on memory. This matters most for vLLM, Grounding DINO, the SAM 2 package, MoGe, OpenImageIO, and OpenColorIO, whose APIs change between versions.
6. **Pin every dependency version** in `pyproject.toml` / `package.json` lockfiles and every base image by tag. The production network cannot fetch anything later.
7. **Never call an external URL** from application code, tests, or the built front end.
8. **Type everything.** Python: full type hints, `mypy --strict` on `packages/common` and `services/api`. TypeScript: `strict: true`, no `any`.
9. **Logging:** structured JSON logs with `shot_id` and `job_id` on every pipeline log line. Log every model call's duration.
10. **Errors:** a failed pipeline step sets the Job to `failed` with a readable message shown in the UI. Never swallow exceptions.
11. **Tests:** unit tests for geometry conversion, scope inheritance, directory scan, frame-range detection, camera-motion detection, keyframe selection, and schema validation. One end-to-end test that runs the full mock pipeline on the fixture sequence.
12. **Style:** Python formatted and linted with `ruff`; front end with `eslint` + `prettier`. Write short functions with clear names. Add a docstring to every public function saying what it takes and returns.

## 14. Commands

Create these Makefile targets and keep this table accurate.

| Command | Does |
|---|---|
| `make up-mock` | Start full stack with mock model backends (no GPU) |
| `make up` | Start full stack with real model backends. `GPU_PROFILE=single-gpu` (default) or `multi-gpu` |
| `make down` | Stop the stack |
| `make test` | All unit and mock end-to-end tests |
| `make test-gpu` | Real-model tests, run inside the GPU segmenter image; skipped without a GPU |
| `make lint` | ruff, mypy, eslint, prettier check |
| `make migrate` | Apply database migrations |
| `make types` | Regenerate TypeScript types from the OpenAPI document |
| `make airgap-bundle` | Build and save all images to tar files |
| `make fixtures` | Regenerate the test sequences in `tests/fixtures/` |
| `make deps` | Install the locked Python and npm dependencies |
| `make format` | Apply ruff and prettier formatting |

## 15. Open items — the user must fill these in

Ask the user for these at the start of Phase 0 and record the answers in `docs/DECISIONS.md`. Until answered, use the stated assumption.

| Item | Assumption until answered |
|---|---|
| GPU model and VRAM on the single server; GPU node types in the cluster | One 24 GB GPU on the server; cluster GPUs unknown |
| Plate formats in use | EXR sequences and MOV proxies |
| OCIO config and working colour space | ACES 1.3 studio config; plates in ACEScg or camera log |
| How plates are mounted (NFS/SMB path) and typical folder naming | `PLATES_ROOT/{show}/{sequence}/{shot}/plate/` |
| Typical shot length and resolution | 100–300 frames, up to 4K |
| How the breakdown is supplied (typed text, spreadsheet, PDF) | Typed or pasted text; spreadsheet import later |
| Number of concurrent users and shots per day | Under 10 users, under 200 shots per day |
| Private container registry address | To be supplied |
| Root path of the local model repository (`MODEL_REPOS_ROOT`) holding Grounding DINO, SAM 2.1 Hiera Large, and MoGe-3 ViT-L | On the development server (2026-12-24): `/srv/matchanim` holds Grounding DINO base, the SAM 2.1 Hiera Large checkpoint and the SAM 2 source code. The MoGe-3 weights are not there, so `DEPTH_BACKEND=moge` is not built. The studio system's path is still to be supplied |
| Which VLM in the local repository to use first (exact Qwen-VL or Gemma variant and size) | Qwen3-VL-8B-Instruct, the default in section 10. On the development server it is in its own folder, outside the model repository, so Compose mounts it separately (`VLM_MODEL_HOST_DIR`) |
| Folder layout inside a shot folder | Plate files anywhere below the shot folder |
| Keyframe rule | Settled by the owner on 2026-12-27: section 6, step 4 |
| OWLv2 in the local model repository | Still not there on 2026-12-24, so `EXAMPLE_BACKEND=owlv2` is not built. `EXAMPLE_BACKEND` is `none` or `mock` |

Settled (do not ask again): the VLM weights are in the same local repository as the other models. All models (Qwen-VL, Gemma, Grounding DINO, SAM 2.1 Hiera Large, MoGe-3 ViT-L, and OWLv2 since 2026-12-23) are approved by the user for use.
