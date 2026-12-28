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
| reportlab 5.2.0 (worker; brings charset-normalizer) | Renders the PDF brief, named in CLAUDE.md section 9 |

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

## Phase 5
- **One export job per shot** (`autotate.export`, job kind `export`). It writes `brief.pdf`,
  `annotations.json` and `frames.zip` under `DATA_ROOT/{shot_id}/export/`.
- **An export first removes the shot's earlier export,** so the files never show work that is no
  longer approved. A shot with nothing approved fails with "nothing is approved yet".
- **The PDF uses Helvetica only,** which every PDF reader has, so no font is embedded or fetched.
  Text outside Western European characters (for example Japanese) prints as black squares.
  Fixing that needs a font file bundled in the worker image.
- **A brief section shows only its own task's outlines** on its keyframe. The zip frames show
  every approved outline of the frame.
- **Frame ranges in the brief (ASSUMPTION)** come from the tracks of the task's approved
  annotations, not from every track of the task, so a rejected object adds no range. An
  annotation without a track counts as its own frame.
- **Complexity of a section (ASSUMPTION)** is the highest among its approved annotations, with
  all their reasons. Each different instruction text is printed once.
- **The zip holds every frame with an approved annotation,** including frames a supervisor drew
  on that are not keyframes. PNGs have the proxy's size.
- **Task colours for Python** are in `common/task_colors.py`. A test compares them with the web
  app's `taskColors.ts`.
- **`GET /exports`** returns, for every shot, the approved count, latest export job and files in
  one call. The Export page polls it. It is not named in CLAUDE.md.
- **A shot with nothing approved cannot be ticked** on the Export page. The server still checks.
- **The PDF test reads page text with `zlib` and `base64`** from the standard library, so the
  real compressed file is tested and no PDF reader is added.
- **`reportlab` has no type hints,** so its imports carry `# type: ignore[import-untyped]`.

## Phase 4
- **Owner's decision (2026-12-24):** build Phases 4, 5 and 6 in one go, before confirming 0 to 3.
- **An edit makes an annotation `human`** and clears its `mask_path`, because the saved mask no
  longer matches the corrected outline. Approving or rejecting alone does not change `source`.
- **A hand-drawn region** is `proposed`, confidence 1.0, complexity `medium`, with no track.
- **Shot status follows the annotations:** `approved` when none is proposed and at least one is
  approved; back to `needs_review` when a new proposal appears.
- **"Convert to task" (ASSUMPTION)** asks for a task type and a 1 to 5 word phrase, then makes a
  ScopeItem and a proposed human annotation shaped like the flag's box, and deletes the flag.
- **Confirmation dialogs are the browser's own** (`window.confirm`).
- **Reference pictures (ASSUMPTION):** JPEG, PNG or TIFF up to 16 MiB, taken as display-referred
  and stored as a JPEG with a 1920 px long edge. EXR references are not read.
- **The API names a new region by calling the VLM itself,** so the phrase appears at once. It is
  one HTTP call; no GPU code is in the API. A typed phrase skips the call.
- **Deleting a region deletes the tasks made from it.** Their annotations stay, without a task.
- **Reference tasks are synchronised in the scope step** and after "Find roto and paint work".
- **The outline editor** moves points and adds pieces. It cannot insert or delete a single point.
- Added dependency: `pillow` in the API (reference pictures and the marked image for the VLM).

## Phase 6
- **Models found on the development server (2026-12-24).** Nothing was downloaded.
  | Model | Path | Version | Licence |
  |---|---|---|---|
  | Grounding DINO base (Swin-B), Transformers format | `/srv/matchanim/weights/grounding-dino-base` (`model.safetensors`) | not recorded in the folder | Apache 2.0 |
  | SAM 2.1 Hiera Large | `/srv/matchanim/weights/sam2/sam2.1_hiera_large.pt`, config `configs/sam2.1/sam2.1_hiera_l.yaml` | source at `/srv/matchanim/repos/sam2`, commit `2b90b9f` | Apache 2.0 |
  | Qwen3-VL-8B-Instruct | `/home/burny/models/qwen/Qwen3-VL-8B-Instruct` | config written by Transformers 4.57.0.dev0 | Apache 2.0 |
  MoGe-3 and OWLv2 weights are not on the system, so `moge` and `owlv2` are refused at startup.
- **SAM 2 is imported through `sys.path`** from `SAM2_REPO_PATH` (a new setting), not installed:
  an editable install would write into the read-only repository. Its optional compiled
  post-processing is absent; SAM 2 warns and continues.
- **Grounding DINO runs through the `transformers` library,** because the local copy is in that
  format. The library comes from the package index; the weights and config are local only.
- **Versions:** Python 3.11, PyTorch 2.8.0 with CUDA 12.8 (the RTX Pro 6000 Blackwell needs it),
  torchvision 0.23.0, transformers 5.13.0, in a `segmenter-gpu` dependency group of the same
  lock. The same versions were run on this GPU outside Docker.
- **One set of SAM 2.1 weights** serves the image and the video predictor.
- **Tracking state is kept for one video request** and reused between objects, then freed.
- **Measured (segmenter only, outside Docker):** load and warm-up 11 s; 1.9 GB of GPU memory when
  idle; tracking one object through 351 frames of 1152 x 1920 proxies took 50 s and peaked at
  3.3 GB. The VLM's memory use is NOT measured yet.
- **vLLM v0.35.0.** Its documentation gives `response_format={"type": "json_schema", ...}` for
  schema-constrained output; `guided_json` was removed in v0.12.0. Not yet run here.
- **The VLM weights are outside the model repository on this server,** so Compose mounts them
  separately (`VLM_MODEL_HOST_DIR`). vLLM runs as the image's own user.
- **`make up` and `make up-mock` set the backends themselves** and remove the other kind of
  segmenter first, because both answer to the name `segmenter`.
- **A VLM answer that fails validation twice** is saved under `DATA_ROOT/vlm_failures/`.
- Added dependencies: `openai` (named in CLAUDE.md), `torch`, `torchvision`, `transformers`,
  `hydra-core`, `iopath`, `tqdm` (SAM 2 and Grounding DINO need them).
- **Measured in Docker, single-gpu profile, 48 GB card (2026-12-27):** 34.7 GB in use with vLLM
  (fraction 0.6) and the segmenter idle, 35.4 GB after a run. The full pipeline on a 351-frame
  shot with 6 tasks and 12 keyframes took 499 s. No VLM answer failed validation twice.
- **Docker stores images under containerd's root,** not Docker's `data-root`. On the
  development server both were moved to `/srv`; the images need about 40 GB.
- **`make up` and `make up-mock` restart `web` last:** nginx resolves the API's address once.
- **The GPU image installs with `uv sync`,** because `uv export` drops the PyTorch index.


- **Keyframes (owner's rule, 2026-12-27):** one keyframe for a static camera with nothing new;
  more only for a moving camera or new objects. The first, middle and last frame and the
  motion peaks are no longer forced. "New object" is measured as change in a band along the
  frame edges (`KEYFRAME_NEW_CONTENT`); this is an ASSUMPTION.
- **Camera motion is voted by tiles.** The whole-frame estimate called a locked-off shot of a
  walking person "moving", because the person filled much of the frame.
- **Speed (2026-12-27).** The segmenter follows all new objects of a keyframe in one pass,
  keeps a shot's frames loaded until another shot arrives, and the worker asks once per
  distinct target. The 351-frame test shot went from 492 s to 335 s with 12 keyframes.
- **Tracking only through changed frames (owner's decision, 2026-12-27).** The keyframes step
  also writes `pipeline/tracking_frames.json`; localize sends it to the segmenter. A file,
  like the candidate regions, so the data model did not change. A visible range now runs
  between tracked frames; frames between them have no mask. `TRACKING_MAX_GAP=1` tracks
  every frame. The starting values are an ASSUMPTION, tried on one shot only.
- **Add or remove an area (owner's decision, 2026-12-28).** The API calls the segmenter itself
  (`POST /v1/segment/refine`), as it does the VLM for reference regions, so the answer is on
  screen at once. SAM 2.1 gets the rough region's box and one point inside it. It changes the
  edited frame only; the track through the rest of the shot is not solved again.
- **Deleting a keyframe (owner's decision, 2026-12-28)** deletes every annotation and flag on
  that frame, approved ones too, after a confirmation. The last keyframe is kept. Annotating
  again picks the keyframes afresh.
- **Review layout (2026-12-28):** two columns, region cards instead of a table, click a region
  on the picture to select it, rejected regions hidden until asked for, and one line under the
  shot's name saying what to do next.
