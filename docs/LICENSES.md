# Model licences

Rule: CLAUDE.md section 2, item 7. Models must be Apache 2.0 or MIT, code and weights.
Libraries, operating system components and other existing software are not restricted
(owner's decision, 2026-12-23).

| Model | Licence | Checked at |
|---|---|---|
| Qwen3-VL 8B Instruct | Apache 2.0 | Model card (reported); the Qwen3-VL repository LICENSE is Apache 2.0 |
| Gemma 4 | Apache 2.0 | Google's announcement (reported) |
| Grounding DINO | Apache 2.0 | Repository LICENSE |
| SAM 2.1 | Apache 2.0, code and checkpoints | sam2 repository LICENSE and README |
| OWLv2 large patch14 ensemble | Apache 2.0 | Model card metadata (`license: apache-2.0`). Owner approved 2026-12-23 |
| MoGe-3 ViT-L | Code MIT; weights CC BY-NC-SA 4.0 (non-commercial) | MoGe README. **Approved exception** |

In Phase 6, read the licence files of the copies in the local repository. Also check the models
that these load besides their own weights (Grounding DINO uses a BERT text encoder).
