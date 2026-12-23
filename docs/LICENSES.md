# Licences

Rule: CLAUDE.md section 2, item 7. Checked on 2026-12-23 for the pinned versions.

## Approved by the owner

| Component | Licence | Scope of the approval |
|---|---|---|
| FFmpeg, FFprobe and related tools (Phase 1) | LGPL-2.1+, or GPL depending on how it is built | Use within the studio environment (2026-12-23). Run as separate programs |

Prefer an LGPL build. Do not distribute the images outside the studio without reviewing this.
MoGe-3 is approved too; see Models.

## Waiting for the owner's decision

| # | Component | Licence | Why it is here | Alternative |
|---|---|---|---|---|
| 1 | Linux userland in the base images (Debian trixie for Python services; Alpine for web, PostgreSQL, Valkey) | Mostly GPL and LGPL, run as separate programs or as the C runtime | Every container image needs an operating system | None practical |
| 3 | `libquadmath` and `libgfortran` inside the NumPy wheel (segmenter image) | LGPL-2.1+; GPL-3 with runtime exception | NumPy is required by the model code | Build NumPy from source without them |
| 4 | `certifi` (via `httpx`, tests) and `pathspec` (via `mypy`, type check) | MPL-2.0 | Development tools only, not in any runtime image | Drop `mypy` and FastAPI's test client |
| 5 | NVIDIA driver, container toolkit and CUDA libraries (Phase 6, not used yet) | NVIDIA proprietary | GPU inference with PyTorch and vLLM | None on NVIDIA GPUs |

Row 4 also affects Phase 2 and later: the `openai` client named in CLAUDE.md depends on `httpx`,
which depends on `certifi`, so MPL-2.0 would ship in the worker image. If that is not approved, call
the OpenAI-compatible API with the standard library instead.

ShotGrid itself is Autodesk's proprietary service that the studio already runs. Autotate would only
call its API and ships no Autodesk code.

## Models

| Model | Licence | Checked at |
|---|---|---|
| Qwen3-VL 8B Instruct | Apache 2.0 | Model card (reported); the Qwen3-VL repository LICENSE is Apache 2.0 |
| Gemma 4 | Apache 2.0 | Google's announcement (reported) |
| Grounding DINO | Apache 2.0 | Repository LICENSE |
| SAM 2.1 | Apache 2.0, code and checkpoints | sam2 repository LICENSE and README |
| MoGe-3 ViT-L | Code MIT; weights CC BY-NC-SA 4.0 (non-commercial) | MoGe README. **Approved exception** |

In Phase 6, read the licence files of the copies in the local repository. Also check what each
model loads besides its own weights (Grounding DINO uses a BERT text encoder).

## Runtime components

| Component | Licence |
|---|---|
| PostgreSQL 16.16 | PostgreSQL License |
| Valkey 8.1.13 | BSD-3-Clause |
| nginx 1.27.5 | BSD-2-Clause |
| Python 3.11.18 | PSF-2.0 |
| FastAPI, SQLAlchemy, Alembic, Pydantic, redis-py | MIT |
| Uvicorn, Celery, NumPy, pg8000 | BSD-3-Clause (NumPy: see row 3) |
| Pillow 13.0.0 and its bundled image libraries | MIT-CMU and other permissive licences |
| React | MIT |

Build and test tools are permissive apart from row 4. `caniuse-lite` is CC-BY-4.0 data.

## Planned, to check when added

vLLM (Apache 2.0), PyTorch (BSD-style), ReportLab (BSD), OpenImageIO and OpenColorIO (the
library licences are permissive; check the libraries bundled in their wheels).
