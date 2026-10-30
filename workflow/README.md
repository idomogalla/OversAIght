# OversAIght PDF workflows (MVP)

The MVP runs two independent zero-shot workflows in parallel against one
searchable rating-report PDF:

1. **Extraction** returns `ExtractionOutput` from `oversaight_workflow/outputs.py`
   (company, agency, EBITDA values and ratings).
2. **Alerts** asks for explicit previous/new credit-rating pairs, then Python
   calculates upgrade/downgrade and notch distance and returns `AlertOutput`.

Both outputs are validated with the Pydantic contracts in `outputs.py`. The
alert workflow only counts notches on the configured Argentina long-term scale.
An unrecognized scale raises an error instead of silently guessing. Withdrawals,
outlook changes, and green-bond assessments are not treated as upgrades or
downgrades.

## Run

The project needs `OPENAI_API_KEY` in the environment (store it in Replit
Secrets, not in a file). `OPENAI_MODEL` is optional and defaults to
`gpt-5-mini`. A full run makes two OpenAI API calls, and charges follow the
account associated with that key. The PDF itself stays local; extracted text is
sent to the model.

After installing the package from this directory, run both workflows:

```bash
python -m pip install -e .
python -m oversaight_workflow /path/to/rating-report.pdf
```

This writes `extraction.json` and `alert.json` to
`<pdf-name>_oversaight_outputs/` in the current directory. Choose another
directory with `--output-dir`.

Run one workflow and print exactly its output contract to stdout:

```bash
python -m oversaight_workflow /path/to/rating-report.pdf --workflow extraction
python -m oversaight_workflow /path/to/rating-report.pdf --workflow alerts
```

Scanned PDFs without searchable text are rejected; OCR, Docling, catalog
matching, persistent report history, and automatic Drive ingestion are outside
this MVP.

## Tests

```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```

Unit tests use a deterministic fake model and do not make paid API calls.
