# 12. Model strategy now that there is a GPU cluster (as of 2026-12-04)

Scope: what to fine-tune, and which overall model strategy to adopt, for raster sheet music → MusicXML, given several 24–80 GB GPUs for days at a time. Object-detector surveys and the general end-to-end OMR literature are covered in other notes and are not repeated here.

Method: every source below was opened during this session, either by me or by a delegated research agent working from the same brief. Some facts were re-checked directly; this caught one error, the PaliGemma 2 LER (see 1.1). Self-reported vendor and author numbers are marked as such. Unverified items are listed in section 6.

**Short answer**
- The cluster does not change the main constraint. **Realistic training data is the bottleneck, not model size.**
  - The evidence from music, chemistry and formulas points the same way: big VLMs fine-tuned on synthetic renders transfer badly to real scans.
  - Scaling a VLM from 3B to 10B did not help on music.
- The best published scan results for any open OMR system come from a **detector + small learned evidence model + algorithmic decoding** design (copisteria). This is essentially our planned pipeline with a learned layer in place of some rules. Those numbers are self-reported.
- **Recommendation:**
  - Build the hybrid (strategy iii) as the product path.
  - Use the cluster for large-scale rendering, a stronger detector backbone, and a second, independent per-system image-to-sequence reader.
  - That second reader serves as cross-check, teacher and fallback.

---

## 1. Candidate models

### 1.1 Open VLM / document-parsing models worth considering for fine-tuning

Licence column: weights licence. "FT" means the officially supported or best-documented fine-tuning route.

| Model (newest open release) | Size | Licence | Resolution handling | FT route and stated compute | Structure-heavy evidence | Sources |
|---|---|---|---|---|---|---|
| **PaliGemma 2** | 3B, 10B, 28B | Gemma Terms of Use | Fixed square 224/448/896 | big_vision (JAX); HF Transformers + PEFT; LLaMA-Factory. Paper's OMR run: 30k steps, batch 256, on 256 TPU-v5e | **Only general VLM with an official OMR number.** GrandStaff → \*\*kern, 3B@896: CER 1.6 / SER 2.3 / LER 16.7 vs SMT 3.9 / 5.1 / 13.1 (better on CER/SER, worse on LER). Error falls with resolution; 3B→10B gave no gain. ChemDraw SMILES 94.8 vs MolScribe 93.8. FinTabNet TEDS 98.9 | https://arxiv.org/html/2412.03555v1 ; https://huggingface.co/blog/paligemma2 |
| **Gemma 4** | E2B, E4B, 12B, 26B-A4B, 31B | **Apache-2.0** | Variable aspect ratio; visual token budget 70–1120 | Unsloth vision notebooks (E2B LoRA 8–10 GB, E4B 17 GB, 31B QLoRA 22 GB) | OmniDocBench 1.5 edit 0.131 (31B). No OMR, chemistry or LaTeX evaluation found | https://huggingface.co/google/gemma-4-12B ; https://unsloth.ai/docs/models/gemma-4/train |
| **Qwen3-VL → Qwen3.5 / 3.8 / Qwen4-35B-A3B** | 3-VL: 2/4/8/32B + MoE. 3.5: 0.8–27B dense + MoE | Apache-2.0 on the cards checked. **Caveat:** Qwen2.5-VL-3B is research-only, 72B is under the Qwen licence | Native dynamic resolution with a pixel budget (3-VL: patch 16) | Official `qwen-vl-finetune`; LLaMA-Factory, ms-swift (full/LoRA/QLoRA/Megatron), Unsloth. LLaMA-Factory rule of thumb for 7B: LoRA ≈16 GB, full bf16 ≈60 GB | OmniDocBench 1.5: 3.8-27B 91.1. Hosted Qwen 3.7/3.8 score 81–91 strict MusicXML NED zero-shot on OmniScore-Bench, i.e. poor. Qwen2.5-VL-7B fine-tuned for chemistry: >91% on synthetic but <16% on real before real data was added (see section 2) | https://github.com/QwenLM/Qwen3-VL ; https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct ; https://huggingface.co/Qwen/Qwen4-35B-A3B ; https://arxiv.org/html/2611.17870 ; https://arxiv.org/abs/2608.09100 |
| **InternVL3.5** | 1–38B dense, MoE up to 241B | Apache-2.0 | Dynamic 448² tiling, up to 12 tiles + thumbnail | Official scripts. InternVL3 guidance: 1–2B full FT on 8×32–40 GB; 8B full FT on 8×A100-80G, LoRA on 2× | OCRBench 840 (8B). Chemistry: vision-tower LoRA gave InternVL3-8B +22.8 to +34.6 pt | https://huggingface.co/OpenGVLab/InternVL3_5-8B ; https://internvl.readthedocs.io/en/latest/internvl3.0/finetune.html ; https://arxiv.org/abs/2608.09100 |
| **PaddleOCR-VL 1.8** (released 2026-12-03) | 0.9B (NaViT + ERNIE-4.5-0.3B) | Apache-2.0 | NaViT native resolution, max_pixels 1280×28×28 | Official ERNIEKit / PaddleFormers. Full SFT 24 GB, 3 h; LoRA 13 GB, 2 h on 1×4090D (example task) | OmniDocBench v1.6: 96.34 for v1.6 of the model; 1.8 self-reports 97.44. Formulas LaTeX, tables OTSL. No music | https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8 ; https://ernie.readthedocs.io/en/develop/paddleocr_vl_sft.html |
| **MiniCPM-OCR 1.0** | 1.3B | Apache-2.0 | 448-scale slicing, ≤9 slices, after a layout model | Official LLaMA-Factory / ms-swift full-SFT guides. Handwriting example (RIMES): 8×A100, 34 min, CER 5.67→2.98% | OmniDocBench 96.44, CDM 98.08 | https://huggingface.co/openbmb/MiniCPM-OCR-1.0 ; https://github.com/OpenBMB/MiniCPM-OCR/blob/main/docs/llamafactory_minicpm_ocr_french_en.md |
| **GLM-OCR** | 0.9B | MIT weights | — | Official LLaMA-Factory tutorial | OmniDocBench 95.22 | https://huggingface.co/zai-org/GLM-OCR |
| **MonkeyOCRv2** | 0.6–1.8B | Apache-2.0 (v1 was non-commercial) | 1280×28×28 | Bundled ms-swift full/LoRA scripts | OmniDocBench 91.8 | https://github.com/Yuliang-Liu/MonkeyOCRv2 |
| **MinerU2.5-Pro-2605** | 1.2B | Apache-2.0 weights. The toolkit has a custom licence with a >100M MAU / $20M clause | Two-stage: 1036² layout pass, then native-resolution crops | No official FT code | OmniDocBench v1.6 95.72; handwritten UniMER CDM 94.4 (2509 version) | https://huggingface.co/opendatalab/MinerU2.5-Pro-2605-1.2B ; https://github.com/opendatalab/MinerU/blob/master/LICENSE.md |
| **GOT-OCR 2.0** | 580M | Apache-2.0 on HF; repo badge says data CC-BY-NC | 1024² plus up to 12 crops; 8K output | Official stage-2/3 post-training; ms-swift LoRA | **Claims sheet music (\*\*kern)**, but trained on ~0.5M re-rendered *single-system* GrandStaff images: "we only render single-system sheet music". On full PDMX-Synth pages a third party measured CER 93.98, i.e. failure | https://arxiv.org/html/2409.01704 ; https://huggingface.co/tencent/Youtu-Parsing-Omni |
| **DeepSeek-OCR 2** | 3B MoE (~0.5B active) | Apache-2.0 (v1 MIT) | 1024² global + 0–6 crops at 768² | No official training code; Unsloth, ms-swift | OmniDocBench v1.5 91.09. v1 trained SMILES from 5M RDKit pairs. No music | https://arxiv.org/html/2601.20552 ; https://huggingface.co/deepseek-ai/DeepSeek-OCR-2 |
| **olmOCR 2** | 7B (Qwen2.5-VL-7B) | Apache-2.0 | Longest side 1288 px | Official full-FT and LoRA trainer plus GRPO with unit-test rewards. Full FT 24–48 h on 1×B200 for ~270k pages; GRPO on 8×H100 | olmOCR-Bench 82.4. v1 was trained on ~260k pages labelled by GPT-4o (teacher distillation) | https://huggingface.co/allenai/olmOCR-2-7B-1025 ; https://arxiv.org/html/2510.19817 ; https://arxiv.org/html/2502.18443 |
| **Granite Docling V2** | 500M, 2B | Apache-2.0 | 512 location grid, 144 DPI | No recipe beyond generic TRL | Tables, LaTeX, handwriting. No music | https://huggingface.co/ibm-granite/granite-docling-v2-2b |
| **SmolVLM2 / SmolDocling** | 256M–2.2B | Apache-2.0 (SmolDocling cards inconsistent) | Image splitting, longest edge 1536–1920 | HF notebook | DocTags with LaTeX/OTSL. Superseded by Granite Docling | https://huggingface.co/HuggingFaceTB/SmolVLM2-2.2B-Instruct ; https://arxiv.org/html/2504.05299v1 |
| **Florence-2** | 0.23B, 0.77B | MIT | Fixed 768² | HF blog recipe; DocVQA on 1×A100 | No OMR fine-tune found. Too low-resolution for dense music | https://huggingface.co/microsoft/Florence-2-large ; https://huggingface.co/blog/finetune-florence2 |
| **Donut / Nougat** | 143M / 250–350M | MIT / Nougat weights CC-BY-NC | Fixed (Donut 2560×1920; Nougat 896×672) | Official `train.py` | Nougat: math and tables. Community Donut→LilyPond has no metrics. Both obsolete | https://github.com/clovaai/donut ; https://github.com/facebookresearch/nougat ; https://huggingface.co/Flova/omr_transformer |
| **Youtu-Parsing-Omni** | 5B | Custom; Section 0 says it is not intended for use in the EU | — | None | **Only document parser with a music result.** PDMX-Synth CER 22.73 vs LEGATO 23.30, Gemini-3-Pro 54.26. Output format not stated | https://huggingface.co/tencent/Youtu-Parsing-Omni |
| dots.mocr, Chandra 2, OXR-1.0, Nanonets-OCR2 | 1.3–9B | Custom (dots), OpenRAIL-M with a $2M cap (Chandra), Apache + $2M clause (OXR), none declared (Nanonets-3B) | — | No official FT code | Licence or tooling makes them poor bases | https://huggingface.co/rednote-hilab/dots.mocr ; https://huggingface.co/datalab-to/chandra-ocr-2 ; https://huggingface.co/SoMarkAI/OXR-1.0 ; https://huggingface.co/nanonets/Nanonets-OCR2-3B |
| Mistral OCR 4.1 | — | **Not open weights** (API only) | — | — | — | https://docs.mistral.ai/models/ocr-4-1 |

**Document parsing leaderboards** (https://github.com/opendatalab/OmniDocBench, README read 2026-12-04; https://huggingface.co/datasets/allenai/olmOCR-bench)
- OmniDocBench is led by ~1B specialised parsers: Ki-OCR 97.27, Sangfor-OCR 97.12, Youtu-Parsing-Omni 97.11, OXR-1.0 97.03, TeleOCR 96.91 (Apache-2.0), then OvisOCR3 / MiniCPM-OCR / PaddleOCR-VL at 96.3–96.7.
- olmOCR-Bench is led by OXR-1.0 87.84, Infinity-Parser2-Pro 87.6 and LightOnOCR-3-4B 86.3.
- **None of these leaderboards contain music.** Leading them says nothing about OMR. What does carry over is that small (≤2B), native-resolution, permissively licensed models with official SFT code now reach the top on formulas (CDM ~97–98) and tables.

**How general MLLMs read scores without fine-tuning**
- OmniScore-Bench (Nov 2026) scores strict MusicXML NED, lower is better. The best frontier models reach 23.5 on excerpts; open-family hosted models score 81–91. https://arxiv.org/html/2611.17870
- MusiXQA finds GPT-4o "near random" on OMR. A LoRA-tuned Phi-3-V reached 68.4 G-Acc with a compact kern+ output but only 9.2 when made to emit JSON: **output format matters enormously**. https://arxiv.org/html/2506.23009v3
- Mayer et al. (2026): vision LLMs "have not been able to contribute to OMR beyond replicating state-of-the-art results" on born-digital synthetic data. https://arxiv.org/html/2606.09479v1

### 1.2 OMR-specific open checkpoints (possible warm starts)

| Checkpoint | Output / scope | Training data | Reported result | Licence (code / weights) | Training code | Use for us | Sources |
|---|---|---|---|---|---|---|---|
| **copisteria (copista-28m / -2m)**, 2026 | MusicXML. Per-page detector (270 classes incl. staff position, stem, dots, voice) + 2.03M "evidence" transformer per system + algorithmic rhythm/meter decoding | ~31,800 rendered pages from 28k PDMX scores, with random engraving and scan effects | Self-reported OMR-NED. GitHub: quartet scans 8.6, Lieder scans 16.9, Polish piano scans 31.5. The HF card gives slightly different numbers (8.7 / 17.7 / 34.4); versions likely differ. Legato 2 on the same quartet scans: 31.6 | Apache-2.0 / Apache-2.0 | `train.py` included; **renderer not included** | **Closest existing system to our design, and permissive.** Use as baseline, as reference architecture, possibly as warm start for the detector | https://github.com/kobimusic/copisteria ; https://huggingface.co/kobimusic/copisteria |
| **homr** | MusicXML. Segmentation + staff-level transformer (from Polyphonic-TrOMR) | DeepScoresV2 (segnet); Lieder, Quartets, GrandStaff, PDMX, synthetic photos | Self-reported OMR-NED: polish 14.0–21.8, SMB 12.3–12.7. Its own benchmark ranks it above copista, which contradicts copista's benchmark | AGPL-3.0 / AGPL-3.0 | Maintained. Transformer training 2–4 days; `torchrun` multi-GPU | Good reference and baseline. AGPL blocks reuse in a closed product | https://github.com/liebharc/homr ; https://github.com/liebharc/homr/blob/main/Training.md ; https://github.com/liebharc/homr/blob/main/Benchmark.md |
| **Legato 2** (NeurIPS 2026) | ABC. YOLOv8-m system detector + per-system decoder on a frozen Llama-3.2-11B-Vision encoder (113.7M trainable), conditioned on previous systems | PDMX-Synth (~214–238k images) | OMR-NED: camera quartets 31.6, rendered quartets 17.1, IMSLP piano 34.2 (Legato 1: 58.2 / 32.9 / 44.3). 180 L40 GPU-hours | Code MIT / Llama 3.2 licence + AGPL (Ultralytics segmenter); gated | `scripts/train_legato-2.sh` (DeepSpeed) | Best open evidence that **system-level decoding beats page-level**. Licence stack and ABC detour make it a poor base | https://arxiv.org/html/2607.05769 ; https://huggingface.co/guang-yang/legato-2 ; https://github.com/guang-yng/legato |
| **Transcoda v1 / v2.1** (NeurIPS 2026) | Normalised \*\*kern, page level, grammar-constrained decoding | 310k (v1) / 343k (v2.1) Verovio pages | v1 OMR-NED: synthetic 18.46, Polish 63.97. v2.1 IMSLP-Real 22.59. **6 h on one RTX 5090** for 59M params | AGPL-3.0 code (vendored parser PolyForm NC) / v2.1 CC BY-NC 4.0, v1 card says CC BY 4.0 | Yes, but "exact retraining cannot be reproduced" | Recipe is the reference for a cheap image-to-sequence reader. Weights are not usable commercially | https://arxiv.org/html/2605.10835v1 ; https://huggingface.co/btrkeks/transcoda-v2.1 ; https://github.com/btrkeks/Transcoda |
| **SMT / SMT++** | bekern; system or full page; pianoform | GrandStaff, Camera-GrandStaff, Quartets; FP-GrandStaff, Polish, Mozarteum | GrandStaff SER 5.1; FP Polish SER 25.8 after fine-tuning; poor out of domain (homr's benchmark: 78% OMR-NED on Polish) | MIT / MIT | Yes (`train.py`, `fp-train-*.py`); fp-smt unmaintained | Small and permissive, but weak generalisation. Not worth warm-starting | https://github.com/antoniorv6/SMT ; https://arxiv.org/html/2405.12105v4 |
| **Zeus (LMX)** | Linearised MusicXML; system level | OLiMPiC, GrandStaff-LMX; 2026 manuscript variants | GrandStaff SER 2.77; real manuscripts SER 33.2 after synthetic + 59-system fine-tune; 3 days on 1×A40 | MIT / CC BY-SA (2024), CC BY-NC-SA (2026) | `zeus` CLI | **Take the LMX output format** (MusicXML-faithful, compact), not the weights | https://github.com/OmniOMR/zeus ; https://arxiv.org/html/2403.13763v1 ; https://arxiv.org/html/2606.09479v1 |
| **MuSViT** (ECCV 2026) | Encoder only: ViT-MAE at 1024², trained on 9.7M IMSLP pages | IMSLP | No downstream numbers on the card | CC BY-NC-SA, gated | No recipe | Evidence that someone did page-level music MAE at scale. Non-commercial | https://huggingface.co/PRAIG/musvit ; https://arxiv.org/abs/2606.31811 |
| oemer, Polyphonic-TrOMR, Audiveris, NSOMR | — | — | oemer Polish SER 75.2; Audiveris OMR-NED 35–71 | MIT; Apache (no weights verified); AGPL; NSOMR has no weights | — | Baselines only | https://github.com/BreezeWhite/oemer ; https://github.com/NetEase/Polyphonic-TrOMR ; https://github.com/Audiveris/audiveris ; https://huggingface.co/Arpeggiate/next-step-omr |

**Fine-tuning data with usable licences**

| Dataset | Content | Licence | Source |
|---|---|---|---|
| PDMX `no_license_conflict` | 222,856 MusicXML | CC BY 4.0, plus per-song licence column | https://zenodo.org/records/15571083 |
| OpenScore Lieder / String Quartets | Scores | CC0 | https://github.com/OpenScore/Lieder |
| DeepScoresV2 | 255k images, 151M symbols | CC BY 4.0 | https://zenodo.org/record/4012193 |
| PDMX-Synth | Image–text pairs | CC BY 4.0, gated | https://huggingface.co/datasets/guang-yang/PDMX-Synth |
| OLiMPiC | Scanned systems | CC BY-SA | — |
| SMB | Benchmark | CC BY-NC | — |
| MUSCIMA++ | Handwritten | CC BY-NC-SA | — |

### 1.3 Vision backbones for detector or encoder pretraining

| Backbone | Sizes | Licence | Resolution | Detection evidence | Sources |
|---|---|---|---|---|---|
| **DINOv3** | ViT-S 21M … 7B; ConvNeXt T/S/B/L distilled | Custom DINOv3 licence. Commercial use allowed. Prohibits military/ITAR use; must ship the agreement. Meta's web version also asks for a "Built with DINOv3" notice; the GitHub copy does not | Patch 16, any multiple of 16, trained up to 768 | COCO 65.6 mAP (frozen 7B + Plain-DETR). DEIMv2 uses DINOv3-S, but **DEIMv2's own licence now forbids commercial use** | https://github.com/facebookresearch/dinov3 ; https://arxiv.org/html/2508.10104 ; https://ai.meta.com/resources/models-and-libraries/dinov3-license/ ; https://raw.githubusercontent.com/Intellindust-AI-Lab/DEIMv2/main/LICENSE.md |
| **DINOv2** | S/B/L/g | Apache-2.0 | Patch 14 | RF-DETR backbone (N/S/M/L weights Apache-2.0) | https://github.com/facebookresearch/dinov2 ; https://github.com/roboflow/rf-detr |
| **SigLIP 2 (NaFlex)** | B, L, So400m, g | Apache-2.0 | NaFlex keeps native aspect ratio at variable sequence length; aimed at documents | Better VLM encoder than SigLIP; open-vocab COCO +0.6–0.9 AP | https://huggingface.co/blog/siglip2 ; https://arxiv.org/html/2502.14786 |
| **ConvNeXt V2 (FCMAE)** | 3.7M–660M | Code MIT; **official weights CC-BY-NC**. HF tags disagree | Convolutional, any size | COCO Mask R-CNN V2-B 52.9 vs supervised 51.0 | https://arxiv.org/html/2301.00808 ; https://raw.githubusercontent.com/facebookresearch/ConvNeXt-V2/main/README.md |
| **DiT** | B 86M, L 304M | MIT | 224, patch 16 | PubLayNet: DiT-B 93.5 vs ImageNet MAE-B 93.0. ImageNet BEiT beat DiT on archival tables | https://arxiv.org/pdf/2203.02378 |

**Does in-domain self-supervised pretraining help detection of small symbols?**

The evidence is modest and mixed:
- **Documents.** In-domain masked image modelling beats ImageNet MIM by +0.5 mAP on PubLayNet (DiT). https://arxiv.org/pdf/2203.02378
- **Small-object domains.**
  - Continued DINOv2 pretraining (ExPLoRA, ~30–100 GPU-h) gave GlobalWheat dense small-object detection +2.4 AP; other tasks showed no gain or a loss. https://arxiv.org/html/2406.10973v5
  - In-domain MoCo gave +4 AP for satellite vehicles when labels were scarce. https://arxiv.org/pdf/2210.11815
- **OMR.**
  - Transcoda's FCMAE pretraining on ~200k IMSLP pages (2 epochs) improved zero-shot OMR-NED by ~3 points. https://arxiv.org/html/2605.10835v1
  - **No OMR paper shows SSL gains for symbol detection.**
- **Tooling.**
  - Continued DINOv2 pretraining from released weights is not officially supported (heads not released). https://github.com/facebookresearch/dinov2/issues/204
  - NVIDIA TAO has a DINOv3 continual-pretraining task. https://docs.nvidia.com/tao/tao-toolkit/latest/text/cv_finetuning/pytorch/self_supervised_learning/dinov3.html

**Conclusion:** domain SSL is a cheap second-order gain (expect 0.5–4 AP, largest where labels are scarce). It is worth one ablation, not a programme. Realistic augmentation and real labels matter more (section 2).

---

## 2. Cross-domain lessons (chemistry, formulas, documents, OMR)

**Chemistry (optical chemical structure recognition) is the closest analogue: a 2-D graph read from a drawing.**

1. **Rule-based assembly is brittle on degraded input.** This is the main risk for strategy (i).
   - On MolScribe's benchmark, rule-based OSRA and MolVec score 87–88% on clean USPTO but **0.0–0.8% on the blurry, low-resolution Staker set**, and collapse under slight rotation/shear: USPTO-perturbed 4.0% and 29.7%.
   - Neural models hold up: MolScribe scores 86.9 on Staker and 92.5 on USPTO-perturbed.
   - The authors: "rule-based systems are sensitive to input perturbations."
   - https://arxiv.org/pdf/2205.14311 (Table 2)
2. **Structure-aware decoding beats plain image-to-string, modestly.**
   - MolScribe is a hybrid: an autoregressive decoder emits each atom *with its image coordinates*, then bonds are predicted between atoms, and chemistry rules post-process (chirality, abbreviations).
   - Against an image-to-SMILES baseline with the same data and encoder, it gains +1 to +3 points on most sets and +12 on the hardest real set: ACS 71.9 vs 59.8.
   - It also gives atom-level alignment and confidence for human checking.
   - https://arxiv.org/pdf/2205.14311
3. **Fine-tuned general VLMs reach parity only with real data.**
   - Qwen2.5-VL-7B fine-tuned on synthetic renders scores >91% on synthetic but **<16% on real benchmarks**.
   - Adding labelled real data is the largest effect: ACS exact match 0.15 → 0.37 at 9.5% real → 0.46 at 50% real.
   - The best fine-tuned VLM (GLM-4.1V-9B, 70% real) only *ties* MolScribe on ACS (0.598 vs 0.583, p=0.66). It *loses* to a specialist on patents (USPTO 0.848 vs 0.928).
   - "Neither a specialist recognizer nor a fine-tuned VLM dominates."
   - Base-model ranking changes with the real-data fraction, so the base model must be chosen on the target task.
   - https://arxiv.org/abs/2608.09100 ; https://arxiv.org/pdf/2608.09100
4. **Scale plus real data plus model-in-the-loop annotation wins.**
   - MolParser is a plain image-to-sequence model (Swin + BART, extended SMILES).
   - Synthetic pretraining on 7.7M pairs gives 51.9% on in-the-wild data. Fine-tuning on ~400k *real* images chosen by ensemble disagreement and pre-annotated by the model (~30 s per molecule, ~90% less annotation time) raises this to 76.9%, vs MolScribe 66.4 and DECIMER 56.0.
   - https://arxiv.org/html/2411.11098v4

**Formulas.**

5. **Data diversity outweighs architecture.** On UniMER-Test, Texify retrained on UniMER-1M nearly matches UniMERNet: HWE BLEU 0.888 vs 0.895, against 0.341 when trained on its original data. https://arxiv.org/html/2404.15254v2
6. **Structural (detect + parse) methods are back for interpretability, but trail on accuracy.**
   - A 2025 structural system for handwritten math reaches 74.14% on CROHME-2023, against 82.34% for the top system (which used private data).
   - It argues that encoder-decoders "lack explicit symbol-to-trace alignment, a critical limitation for error analysis".
   - Its stated limitations are new symbol sets needing retraining and a sequential pipeline.
   - https://arxiv.org/abs/2508.19773 ; https://arxiv.org/html/2508.19773
7. **Strong VLMs absorb these tasks when fine-tuned.** PaliGemma 2 matches or beats specialists on synthetic ChemDraw (94.8 vs 93.8) and on tables. These are synthetic or born-digital evaluations. https://arxiv.org/html/2412.03555v1

**OMR itself.**

8. **The synthetic-to-real gap is large for detectors too, and augmentation closes most of it.**
   - A DeepScoresV2-trained detector drops from 87.6 AP to **36.0 AP** on real IMSLP scans (AP@0.25).
   - ScoreAug (compositing onto real blank scans) plus full-page fine-tuning restores 73.7. Adversarial domain adaptation only reaches 48.9.
   - The detector was sensitive to interline spacing outside 8–12 px.
   - https://transactions.ismir.net/articles/10.5334/tismir.157
9. **Small amounts of real data plus a synthetic base work.** For real manuscripts, Zeus went from SER 88.0 to 33.2 using a Smashcima synthetic base plus fine-tuning on only 59 real systems (~25 h transcription). https://arxiv.org/html/2606.09479v1
10. **Segmentation before decoding helps sequence models.** Legato 2's ablation: adding system segmentation to the page-level model lowered validation OMR-NED from 70.2 to 48.5. https://arxiv.org/html/2607.05769
11. **Output representation is a first-order choice.**
    - MusiXQA: 68.4 with kern+ output vs 9.2 with JSON. https://arxiv.org/html/2506.23009v3
    - Transcoda: removing target normalisation raised synthetic OMR-NED from 18.7 to 82.5. https://arxiv.org/html/2605.10835v1
    - Full MusicXML is ~27.7× longer than Cecilia's canonicalised form. https://arxiv.org/html/2611.27465v1
    - For any sequence reader, emit LMX, normalised kern or a canonical MusicXML subset, never raw MusicXML.

**Net lesson for us:**
- Pure rules fail on degraded input; pure sequence models need real data and hallucinate structure.
- The best results in every field come from **neural perception with explicit geometry, plus a learned structural layer, plus hard constraints** (MolScribe, copisteria), trained on synthetic data that is made realistic and topped up with a small amount of real data chosen by model disagreement.

---

## 3. Hybrid designs (point 4 of the brief)

| Design | Precedent | Assessment |
|---|---|---|
| **Detector for geometry + small learned model per system/measure that resolves music semantics, then algorithmic decoding** | copisteria. Its 2.03M evidence transformer reads detections of a system with neighbours, adds log-probability evidence to detector scores, and resolves alterations, chords, ties, tuplets, onsets, clef/key/meter; rhythm decoded by searching bar lengths. Detector readings are *corrupted during training* so the model learns how far to trust them. https://huggingface.co/kobimusic/copisteria ; https://github.com/kobimusic/copisteria | Best verified fit. It is our pipeline with the brittle assembly rules (voices, tuplets, rhythm) replaced by a learned, constraint-checked layer. Small models, fast, debuggable per symbol |
| **Detector/segmenter + autoregressive image decoder per system** | Legato 2 (YOLO systems → VLM per system, conditioned on previous systems' text); homr (segmentation → staff transformer). https://arxiv.org/html/2607.05769 ; https://github.com/liebharc/homr | Proven. Lowers decoder context and error propagation. Decoder still has no symbol-level alignment |
| **Region-conditioned decoding** (decoder emits tokens with coordinates, MolScribe-style) | MolScribe atoms + coordinates. https://arxiv.org/pdf/2205.14311 | Promising for music: emit LMX tokens plus x-position per note. Gives alignment for reconciliation and debugging. No OMR precedent found |
| **Two independent readers + reconciliation** | ISMIR 2011: aligning and voting 4 commercial OMR outputs reduced errors on average but was significantly better than only 2 of 4 tools. https://archives.ismir.net/ismir2011/paper/000093.pdf . Later work (Padilla et al. 2015) reported ~50% fewer errors; that page was down and is unverified | Works best when readers fail differently (detector vs sequence model) and reconciliation is per measure, where duration sums give a free validity check. Main value: **flagging disagreements** for review and active learning |
| **Strong model as teacher / pseudo-labeller** | olmOCR v1 trained on ~260k pages labelled by GPT-4o. https://arxiv.org/html/2502.18443 . MolParser used model pre-annotation plus disagreement-based selection. https://arxiv.org/html/2411.11098v4 | No open or hosted model reads real scores well enough to be a teacher (OmniScore-Bench best ~23.5 NED on excerpts, and hosted services are excluded anyway). **Use our own ensemble as teacher** on unlabelled IMSLP scans, keeping only measures where both readers agree and the durations check out |
| **RL with verifiable rewards after SFT** | olmOCR 2 (GRPO with unit-test rewards); Cecilia-OMR (SFT → GRPO). https://arxiv.org/html/2510.19817 ; https://arxiv.org/html/2611.27465v1 | Applicable to a sequence reader: reward = MusicXML validity + bar-duration consistency + OMR-NED on rendered data. Second-phase optimisation only |

---

## 4. Three strategies compared

Marked **[src]** where a number comes from a cited source; otherwise it is my estimate.

| | (i) Detection + rule-based assembly | (ii) Fine-tuned image-to-sequence (per measure / system / page) | (iii) Hybrid: detector + learned per-system layer + constraint decoding (+ optional second reader) |
|---|---|---|---|
| **Rendered data** | Tens of thousands of pages with symbol boxes. copisteria used 31.8k pages **[src]**; DeepScoresV2 has 255k images **[src]**. Needs a renderer exporting per-glyph boxes and staff positions | 54k systems (GrandStaff) to 200–340k pages (Legato, Transcoda) **[src]**. Only (image, text) pairs needed, so rendering is easier | As (i), plus the same pages reused as system-level sequence targets. One renderer serves both |
| **Real data** | Small set of boxed real measures for fine-tuning and evaluation; ScoreAug-style compositing does most of the work **[src: 36→74 AP]**. Box-labelling real scans is expensive | Essential. Chemistry: real fraction moved real accuracy 0.15→0.46 **[src]**. Zeus manuscripts: 59 real systems decisive **[src]**. Transcription-level labels (cheaper than boxes) | Measure-level transcriptions of a few hundred real pages, plus pseudo-labels where readers agree |
| **GPU cost** | Detector: about 0.5–3 GPU-days per run (estimate; detector survey elsewhere). Rules: zero | Small from-scratch (59M): **6 GPU-h** **[src Transcoda]**. homr transformer 2–4 days **[src]**. Legato 2: 180 L40-h **[src]**. VLM LoRA/full FT 2–9B: about 1–4 days on 4–8 GPUs per run (estimate from stated VRAM). PaliGemma 2 OMR: 30k steps × batch 256 on 256 TPUs **[src]** | (i) + evidence model (2M params, hours) + optional second reader. Total about 5–15 GPU-days per full iteration (estimate) |
| **Inference** | Fast: one detector pass per page; copista runs at 2–29M params **[src]**. Parallel over measures | Autoregressive; cost grows with output tokens. Dense piano pages are long, so 7B-class VLMs need a GPU and seconds per system. Runaway loops in ~1.2% of synthetic cases **[src Transcoda]** | Close to (i). Second reader adds (ii)'s cost only if run on every page; can be limited to low-confidence measures |
| **Typical errors** | Missed/merged small symbols (dots, accidentals, flags), staff-position off by one, voice/tuplet/rhythm assembly errors that propagate through the bar, scale sensitivity (interline 8–12 px) **[src]** | Plausible but wrong music, voice split/merge misalignment that derails the rest of the page **[src]**, dropped courtesy accidentals **[src]**, skipped/duplicated measures, LER worse than CER (PaliGemma 2: LER 16.7 vs SMT 13.1) **[src]** | Detector errors remain, but the learned layer absorbs ambiguity in rhythm, voices and tuplets. Errors stay localised to a measure |
| **Debuggability** | Best: every output note traces to a box | Worst: no alignment (the structural-HMER critique) **[src]**. Grammar-constrained decoding fixes syntax, not content | Good: boxes plus per-measure evidence scores; disagreement with the second reader marks errors |
| **Poor scans** | Detector recall falls; rule assembly fails hard (chemistry analogue: rules 87%→0–4% under blur/perturbation) **[src]** | Degrades gradually but hallucinates confidently. Synthetic-only VLMs fall to <16% on real chemistry **[src]**; Transcoda 64% OMR-NED on Polish scans **[src]** | Neural perception plus learned layer degrades like (ii) on perception but keeps localisation and confidence. Best self-reported scan numbers (copista quartet scans 8.6 vs Legato 2 31.6) **[src, self-reported]** |
| **Main risk** | Rule set never finishes (long tail of notation) | Data realism; silent errors; licence of large bases | Two systems to maintain; reconciliation logic |

---

## 5. Ranked recommendation

1. **(iii) Hybrid, detection-centric.** Keep the planned page → system → measure detector with symbol + staff-position classes. Replace the hard parts of rule-based assembly with a small learned per-system layer (copisteria-style), and keep hard constraints (bar duration, key/clef propagation) in the decoder.
   - Use the cluster for:
     - rendering at scale (PDMX `no_license_conflict` CC BY 4.0, OpenScore CC0) with heavy, realistic degradation;
     - larger detector backbones (DINOv2/RF-DETR Apache-2.0, or DINOv3 ConvNeXt/ViT under its licence; avoid DEIMv2 and ConvNeXt V2 official weights for commercial use);
     - one domain-SSL ablation.
   - Reason: best verified accuracy on real scans among open systems, small inference cost, symbol-level debuggability, and it matches the cross-domain pattern (MolScribe-style).
2. **(ii) as a second, independent reader at system level**, not as the product path.
   - Train a per-system image-to-sequence model emitting LMX or normalised kern.
   - It provides:
     - measure-level disagreement flags;
     - pseudo-labels on unlabelled IMSLP scans (keep only measures where both readers agree and the durations check out);
     - a fallback where detection fails, e.g. dense chords.
   - Base choice: run a small from-scratch ConvNeXt + decoder (Transcoda recipe, ~60M, hours) against **one** Apache-2.0 VLM base with native resolution and mature tooling: Qwen3-VL-2B/4B or Qwen3.5-2B/4B, or Gemma 4 E4B. PaliGemma 2 3B is the only VLM with published OMR results, but it has a fixed square input and Gemma terms.
   - Do not go above ~4B: PaliGemma 3B→10B gave nothing on music, and data is the constraint.
3. **(i) pure rules.** Only as the scaffolding stage of (iii). Rule assembly alone will be brittle on poor scans; the chemistry evidence is stark.

Avoid as bases:
- Legato 1/2 (Llama + AGPL licence stack).
- Transcoda v2.1 / MuSViT weights (non-commercial).
- homr (AGPL), unless that licence is acceptable.
- Youtu-Parsing-Omni (its licence excludes EU use).
- GOT-OCR 2.0 for music (single-system synthetic only; fails on pages).

### First experiment for #1 (hybrid)
1. **Renderer.**
   - Render 20–30k pages from PDMX `no_license_conflict` + OpenScore with Verovio, exporting per-glyph SVG boxes and staff-line positions, which give the staff-position class labels.
   - Randomise engraving fonts and staff sizes.
   - Composite onto real blank IMSLP scan backgrounds (ScoreAug).
   - Add camera/scan degradations.
2. **Train the measure-crop detector** with symbol × staff-position classes, normalising to a fixed interline (copisteria fixes staff space at 10.6 px). Two backbones:
   - an Apache-2.0 DINOv2-based detector (RF-DETR S/M);
   - a CNN baseline.
3. **Evaluate** on real scans: OpenScore Lieder/Quartets scans, Polish scores, SMB. Report detection AP@0.25 and @0.5 per class (noteheads, accidentals, dots, flags, rests) and end-to-end OMR-NED with rule assembly.
   - Use copista-28m (Apache-2.0) and homr as external baselines **on the same pages and with the same scorer**.
4. **Success criterion:** beat homr and approach copista on Lieder scans. Then add the per-system evidence model (step 2 of the project).
5. **Cost:** about 1–2 days of rendering on CPU nodes, 1–3 GPU-days of detector training (estimate).

### First experiment for #2 (system-level sequence reader)
1. **Data.** From the same renders, cut system crops with LMX targets (via Zeus tooling) or normalised kern (Transcoda normalisation). Add GrandStaff / Camera-GrandStaff and OLiMPiC scanned systems.
2. **Train three readers on identical data:**
   - a. Transcoda-style ConvNeXt-V2-from-scratch + 8-layer decoder (~60M). Note the ConvNeXt V2 *official weights* are CC-BY-NC, so train the encoder from scratch or from your own FCMAE run.
   - b. Qwen3-VL-2B (or Qwen3.5-2B) full fine-tune via LLaMA-Factory / ms-swift, native resolution.
   - c. The same as b with vision-tower LoRA. The chemistry study shows this matters per base.
3. **Evaluate** OMR-NED / SER on rendered, camera and real-scan systems. Also measure runaway rate and tokens per second. Then measure the **disagreement rate between reader a/b and the detector pipeline**, and how many real errors it catches; this decides whether the two-reader design pays.
4. **Cost:** a ≈ 0.5 GPU-day; b, c ≈ 1–3 days on 4–8 GPUs each (estimate).
5. **Decision rule:** if the 60M model is within a few points of the VLM on real scans, keep it. It is cheaper to run as a per-measure second opinion.

---

## 6. Could not verify / open caveats

**Leaderboard and benchmark status**
- OmniDocBench table version: the caption says v1.6_full, but a news entry mentions v1.7.
- Whether Ki-OCR and Sangfor-OCR (OmniDocBench #1, #2) have open weights.
- Conflicting self-reported OMR benchmarks:
  - copisteria's benchmark ranks copista above homr; homr's ranks homr above copista.
  - copista's GitHub and HF cards give slightly different numbers.
  - No independent leaderboard was available: the IMSLP Piano Space did not render.
- Legato 2 weights were "promised upon publication". The card exists but is gated, and whether the transcriber is downloadable was not confirmed.

**Correction**
- PaliGemma 2 GrandStaff LER is 16.7 in the paper, *worse* than SMT's 13.1. An intermediate summary had 6.7; the paper text was re-checked.

**Compute and licence gaps**
- Absolute fine-tuning VRAM for DeepSeek-OCR 2, dots.mocr, MinerU2.5, MonkeyOCRv2, GLM-OCR, Granite Docling V2.
- Default pixel budgets for Qwen3.5 and later.
- Whether Gemma 4 is supported in LLaMA-Factory.
- copisteria training hardware and time, and inference speed: not stated.

**Unread or unavailable sources**
- Padilla et al. 2015 (combining OMR outputs, ~50% fewer errors): ISMIR 2015 site down; figure from a search snippet only.
- Effect sizes of the DAS-2024 contrastive SSL paper for OMR and the ISMIR-2024 unsupervised synthetic-to-real adaptation paper: numbers not on the pages opened.
- Whether DINOv3 checkpoints include the SSL heads needed to resume pretraining.
- The licence of the original GrandStaff, Camera-GrandStaff and Polish Scores datasets.

**Estimates**
- GPU-day figures not marked **[src]** in section 4 are estimates. The exact cluster hardware is unknown.
