# Phase 1B · Blind human review

**Status: pending.** Build both packs with `python -m pipeline.phase1b.blind`. Each `local/<first 12 SHA-256 characters>/` directory contains JSONL reading material and a blank template for its task. The versioned manifest records hashes, sizes and schema keys. Source records and annotations stay outside Git and the distribution. Do not redistribute third-party narratives.

1. Each reader makes a copy of `template.jsonl` named `reader_a.jsonl` or `reader_b.jsonl` in the same directory. Enter a reader ID in `reviewer`, preserve the keys and pack hash and set `status` to `reviewed` or `uncertain`. Keep model outputs hidden and labels independent until both readings are sealed.
2. For text, transcribe only explicit evidence about the vessel and its last voyage. Use literal names, an ordered list of calls, negative integers for years BC, length in metres, tonnage in the stated units and power in hp. Distinguish a sounding from a loss. Use `null` where evidence is absent. Record units, multiple causes and doubts in `comment`. English summaries and historical significance need a separate qualitative assessment.
3. For pairs, set `match` to true or false only when vessel identity can be determined. Proximity or a shared place in a document is insufficient. Leave unresolved cases null with `uncertain` and a reason. Do not search for coordinates or attempt to locate discoveries.
4. After both independent readings, a third reader resolves disagreements in `adjudication.jsonl` with reasons, preserving the originals. Retain unresolved cases, report their frequency and exclude them from the evaluable denominator.

The text sample takes up to 12 distinct narratives per source and length band (1–79, 80–219, 220–699 and 700+ characters), excluding development hashes. The pair sample takes up to 12 per combination of probability band, separation, name availability and provenance group. SHA-256 fixes the order.

Evaluation mappings live in `data/interim/phase1b/*-review-map.jsonl`. Weight each stratum by its population divided by sample size and compute intervals clustered by vessel. Pair recall is conditional on passing the blocking stage. Measure blocking losses with external references. Generating these samples confers no certification.
