---
name: OversAIght MVP scope
description: Durable product boundary and validation policy for the first PDF workflow MVP.
---

Keep the first OversAIght MVP to two independent Python workflows that process the same rating-report PDF: structured extraction and rating-change alerts. Both outputs must match the existing Pydantic contracts in `workflow/oversaight_workflow/outputs.py`. Prefer zero-shot extraction for this stage. Compute alert direction and notch counts in Python from a supported rating scale; fail explicitly when the scale is unknown.

**Why:** The product owner deliberately reduced the broader agentic solution to the smallest testable stage.

**How to apply:** Do not add a UI, database, agent framework, Drive ingestion, or extra output fields to this MVP unless the product owner asks. Keep both outputs independently validated and preserve the contract examples.
