# InspectFlow evaluation

The benchmark uses 56 synthetic inspection cases from the reproducible generator, covering 14 variants with separate product identifiers from the interactive demo. Its manifest stores source pages, invoice line items, label fields, and the seeded issue type. All businesses, brands, and documents are fictional.

Native PDF extraction reads PyMuPDF text. OCR-only rasterizes invoices and runs the requested English and Arabic OCR engine. The hybrid invoice route reads native text when available and otherwise uses OCR. The hybrid label route uses OCR and evaluates checklist findings. Each hybrid run also generates and opens PDF, Word, and Excel output. Gemini comparisons are available as a separate explicitly consented run.

## Recorded Tesseract fallback results

This 56-case run used Python 3.11 on Windows, PyMuPDF 2.2 and Tesseract 5.5.4 with the English and Arabic fast models through tesserocr.

| Method | Field exact match | Finding F1 | Mean per document |
| --- | ---: | ---: | ---: |
| Native PDF invoices | 93.2% | 100% | 18 ms |
| Tesseract invoice OCR | 100% | 100% | 1,478 ms |
| Tesseract label OCR | 74.5% | 47.6% | 833 ms |
| Tesseract hybrid invoices | 100% | 100% | 573 ms |
| Tesseract hybrid labels | 74.5% | 47.6% | 1,318 ms |

Exact and normalized matches were the same for this run. The label character error rate across annotated field values was 24.3%. Missing-field precision was 23.5% and recall was 100%. Both hybrid paths opened all 56 generated report sets successfully. Timing includes extraction, deterministic checks and, for hybrid, report generation and readback.

## Interpreting the measures

A review signal is a triage measure based on exceptions, unresolved fields, or flagged findings. It is distinct from a human review session. Per-case rows include measured runtime, field matches, OCR character error counts, issue classification, manual-review signals, and report validation outcomes. Aggregate quality scores sum counts across cases. Null means the denominator or measurement did not apply. These measurements describe this synthetic suite and machine. Production document accuracy, live Gemini latency, and human time saved need separate measurements.

- Scanned invoices such as IF-EVAL-5113 have no native text layer. OCR is required to recover their fields.
- Low-resolution and rotated labels such as IF-EVAL-5109 and IF-EVAL-5110 produced many missing or incorrect fields under default preprocessing. The workflow supports user-selected rotation and contrast enhancement.
- Some label failures come from token segmentation or difficulty reading mixed scripts. Compare the original text and regions, correct the field, and retain the reviewer note.
- The labelled financial-finding subset targets declared arithmetic errors. Duplicate invoices and cross-document matching are also exercised in the application and tests.

[Tesseract aggregate JSON](../evaluation/results/summary.json) · [Tesseract aggregate CSV](../evaluation/results/summary.csv) · [Tesseract case results](../evaluation/results/cases.csv)

## Reproduce the benchmark

Install the backend extras and run from the repository root. The PaddleOCR path can fetch its public model weights on first use. For the Tesseract fallback, install an engine with eng and ara. To match the recorded Python binding, install tesserocr and point INSPECTFLOW_TESSDATA to the directory containing the language files.

```sh
python -m pip install -e "./backend[ocr,test]"
inspectflow benchmark --engine paddle --output outputs/paddle-reproduction
inspectflow benchmark --engine tesseract --output outputs/tesseract-reproduction
inspectflow benchmark --skip-ocr --output outputs/native-reproduction
```

Gemini results require a configured provider and explicit consent. Each case sends its synthetic invoice and product label. Leave the output directory outside the recorded baseline.

```sh
inspectflow benchmark --skip-ocr --live-gemini 5 --send-synthetic --output outputs/gemini-evaluation
```

