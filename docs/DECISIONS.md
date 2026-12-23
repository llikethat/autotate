# Decisions

## Owner decisions
- The Apache 2.0 or MIT rule covers models only. Libraries, operating system components, FFmpeg
  and NVIDIA CUDA are approved (2026-12-23). MoGe-3 is an approved exception for models.
- All model weights, including the VLM, are in one local repository on the inference system.

- **Product workflow** (2026-12-23): a sequence directory is scanned and each subfolder is a shot;
  scope is read from ShotGrid; departments are selected in settings; keyframes depend on camera and
  object motion. CLAUDE.md is updated to match. Owner's words cover the static-camera case only.

- Annotation is confined to roto and paint. Other departments are listed in settings for future use
  and produce nothing. Shadow removal and clean plates are paint work (2026-12-23). Task types
  `paint_shadow` and `clean_plate` were added for them.

- Phase 1 reads local or NFS-mounted folders of the server and lets artists upload from their own
  computer (2026-12-23).

- ShotGrid is reached through the studio's in-house API, and the scope is a shot-level field called
  `VFX Scope` or `VFX Description` (2026-12-23). This replaces the task-description assumption.

- No login and no in-house API connection in this build; both are added later in the studio
  environment. Test with uploaded plates or videos and typed scope (2026-12-23).

## Open items (CLAUDE.md section 15). All values below are ASSUMPTIONS until the owner answers
| Item | Assumption |
|---|---|
| GPU and VRAM; cluster GPU types | One 24 GB GPU on the server; cluster unknown |
| Plate formats | EXR sequences and MOV proxies |
| OCIO config, working space | ACES 1.3 studio config; plates in ACEScg or camera log |
| Plate mount and folder naming | `PLATES_ROOT/{show}/{sequence}/{shot}/plate/` |
| Shot length and resolution | 100-300 frames, up to 4K |
| Breakdown format | Typed or pasted text |
| Users and shots per day | Under 10 users, under 200 shots |
| Container registry | Not supplied |
| `MODEL_REPOS_ROOT` | Not supplied; needed before Phase 6 |
| First VLM | To be chosen after inspecting the repository |
| Folder layout inside a shot | Plates anywhere below the shot folder |
| Moving-camera keyframes | CLAUDE.md section 6, step 4 |

## Phase 0
Some choices below were made for library licences before the owner limited the rule to models.
They stay unless one causes a technical problem.
- **Valkey, not Redis.** Redis 7.4 is not permissively licensed. Same protocol and `REDIS_URL`.
- **pg8000, not psycopg.** psycopg is LGPL. pg8000 is BSD.
- **Vite 7, not 8.** Vite 8 depends on `lightningcss` (MPL-2.0).
- **TypeScript 5.9.** `openapi-typescript` does not accept newer major versions.
- **One `uv.lock`, one dependency group per service.** The real segmenter may need its own lock
  in Phase 6 if PyTorch or the model code requires other versions.
- **`packages/common` is imported as `common`** through `PYTHONPATH`; it is not installed.
- **The worker may import `autotate_api.models`** from Phase 1; the models stay in `services/api`.
- **API docs pages are off** because FastAPI's pages load scripts from a CDN.
- **CI is GitHub Actions** (ASSUMPTION: the studio may use a different CI server).
- **Compose has only the `mock` profile.** `vlm`, `single-gpu` and `multi-gpu` come in Phase 6.
- **The VLM mock is added in Phase 2,** with the first response schema.
- **Video segmentation mock** seeds on the first keyframe only; re-detection is Phase 3.
- **ASSUMPTIONS in the data model:** `bbox` is `(x_min, y_min, x_max, y_max)`; `polygon` is one
  outline; masks in the segmenter API are uncompressed column-major RLE; shot status values are
  `new, ingesting, ingested, processing, needs_review, approved, failed`; job states are
  `queued, running, succeeded, failed`; `priority` is an integer.

## Dependencies beyond those named in CLAUDE.md
| Dependency | Reason |
|---|---|
| uv | Locked, hashed Python installs |
| uvicorn | Serves FastAPI |
| pydantic-settings | The `Settings` class |
| pg8000 | PostgreSQL driver |
| numpy, pillow | Masks and image files in the segmenter |
| httpx, pytest | Tests |
| vitest | Web tests |
| openapi-typescript | Generates web types from OpenAPI |
| typescript-eslint, eslint-plugin-react-hooks | TypeScript and React lint rules |

## Workflow revision (spec only, no code yet)
- **No ShotGrid client of our own.** The app calls the studio's in-house API instead.
- **Camera motion by phase correlation in NumPy.** No new dependency. OpenCV's wheels bundle FFmpeg.
- **Departments are data files,** so a studio can add one without code changes.

## Phase 1
- **Uploads are chunked (8 MiB) and resumable,** into `UPLOADS_ROOT`, with no new dependency. Only
  plate file types are accepted. There is no upload size limit and no way to delete an upload yet.
- **ASSUMPTIONS in ingest:** the OCIO config built into OpenColorIO (ACES 1.3 studio) when
  `OCIO_CONFIG` is empty; colour space is the user's choice, else the file's tag, else ACEScg for
  EXR and sRGB otherwise; sRGB and Rec.709 pixels are copied unchanged; untagged HD video is
  Rec.709; proxies are never enlarged.
- **`SHOT` metadata is filled by ingest,** so frame range and size are nullable (migration 0002).
- **A running job silent for 10 minutes** is treated as dead, so ingest can be run again.
- **Symlinks inside a plate root are followed,** because studio shares often link plates.
- **FFmpeg is the Debian package,** pinned to the 7.1 series.
- Added dependencies: `openimageio` and `opencolorio` (named in CLAUDE.md), FFmpeg (worker image).

## Phase 2
- **The mock language model matches keywords** from `packages/common/fixtures/mock_vlm_scope.json`.
  It exists so the pipeline and UI can be tested without a GPU. It does not understand text.
- **Parsing a shot again replaces its tasks,** including hand edits. The UI asks first.
- **Show and sequence scope is edited from a shot page,** next to the shot's own text.
- **Departments are on or off studio-wide.** With roto and paint off, parsing is refused.
- **No `openai` dependency yet.** The real client, structured output and retry arrive in Phase 6.
- **Loose uploads** are stored as `folder/shot/file`: one shot per video, and one per image name
  without its frame number.

## Phase 3
- **The steps run one after another inside one Celery task per shot** (`autotate.pipeline`), not
  as one Celery task per step. Each step still commits before the next and a run can start at
  any step (`from_step`). This keeps one job per shot. It differs from CLAUDE.md section 6.
- **Candidate regions between localize and verify are a JSON file** under
  `DATA_ROOT/{shot_id}/pipeline/`, because they are not part of the data model.
- **Running again replaces proposed model annotations, tracks and flags.** Approved and
  human annotations stay, without a track.
- **The scope step keeps existing tasks,** so hand edits survive a run. Use "Find roto and paint
  work" to parse again.
- **Outlines are traced in NumPy** (`common/polygons.py`), with no new dependency.
- **The worker calls the segmenter with `urllib`,** with no new dependency.
- **Keyframe analysis uses the thumbnails** at 160 px wide. ASSUMPTION: a difference peak counts
  when it is one standard deviation above the mean.
- **Screen check bands (ASSUMPTION):** green hue 75 to 165 degrees, blue 190 to 260, saturation
  above 39%, value above 20%.
- **Depth maps: a larger value is farther.** The real MoGe wrapper must follow this (Phase 6).
- **Outlines are shown read-only on keyframes already,** so a run can be checked. Editing and
  approval are Phase 4.
