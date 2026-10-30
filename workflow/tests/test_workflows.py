from __future__ import annotations

import json
import threading
import unittest

from oversaight_workflow.alerts import (
    UnsupportedRatingScaleError,
    calculate_alerts,
)
from oversaight_workflow.extraction import run_extraction
from oversaight_workflow.outputs import ExtractionOutput
from oversaight_workflow.runner import run_parallel_text


class FakeJsonModel:
    def __init__(self, *, synchronize: bool = False) -> None:
        self.barrier = threading.Barrier(2) if synchronize else None
        self.thread_names: set[str] = set()

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> str:
        self.thread_names.add(threading.current_thread().name)
        if self.barrier is not None:
            self.barrier.wait(timeout=3)

        if "EBITDA" in system_prompt:
            return json.dumps(
                {
                    "schema_version": "0.1",
                    "company": "MORIXE HNOS SA",
                    "agency": "FIX SCR",
                    "metrics": [
                        {
                            "name": "EBITDA Operativo",
                            "value": "12.036.679",
                            "unit": "miles",
                            "currency": "ARS",
                            "period": "Ejercicio 2023",
                            "duration_months": 12,
                        }
                    ],
                    "ratings": [
                        {
                            "rating": "A(arg)",
                            "currency": "No especificada",
                            "description": "Emisor de Largo Plazo",
                        }
                    ],
                }
            )

        return json.dumps(
            {
                "changes": [
                    {
                        "previous_rating": "BB(arg)",
                        "new_rating": "BBB(arg)",
                    }
                ]
            }
        )


class WorkflowTests(unittest.TestCase):
    def test_extraction_validates_the_repository_contract(self) -> None:
        output = run_extraction("texto del informe", FakeJsonModel())
        self.assertIsInstance(output, ExtractionOutput)
        self.assertEqual(output.metrics[0].duration_months, 12)
        self.assertEqual(output.ratings[0].currency, "No especificada")

    def test_parallel_runner_returns_both_contracts_from_separate_threads(self) -> None:
        model = FakeJsonModel(synchronize=True)
        output = run_parallel_text("texto del informe", model)

        self.assertEqual(output.extraction.company, "MORIXE HNOS SA")
        self.assertEqual(len(output.alerts.changes), 1)
        self.assertEqual(output.alerts.changes[0].direction, "upgrade")
        self.assertEqual(output.alerts.changes[0].notches, 3)
        self.assertEqual(len(model.thread_names), 2)

    def test_alert_example_counts_one_notch_as_downgrade(self) -> None:
        output = calculate_alerts(
            [
                ("A+(arg)", "A(arg)")
            ]
        )
        self.assertEqual(output.changes[0].direction, "downgrade")
        self.assertEqual(output.changes[0].notches, 1)

    def test_unsupported_scale_fails_instead_of_guessing(self) -> None:
        with self.assertRaises(UnsupportedRatingScaleError):
            calculate_alerts(
                [
                    ("A1", "A2")
                ]
            )

    def test_no_transition_returns_empty_changes(self) -> None:
        output = calculate_alerts([])
        self.assertEqual(output.model_dump(), {"schema_version": "0.1", "changes": []})


if __name__ == "__main__":
    unittest.main()
