"""Phase 9 tests: 150-scenario dataset integrity and MemoraX vs baseline benchmark runner."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.evaluation.dataset import build_benchmark_dataset
from app.evaluation.runner import BenchmarkRunner, PricingConfig
from app.models.telemetry import BenchmarkResult
from app.services.workspaces import create_workspace
from tests.conftest import make_settings
from tests.test_agent_chat_and_retrieval import AgentStubLLMProvider
from tests.test_conflict_resolution import DeterministicTestEmbeddingProvider


def test_benchmark_dataset_structure_and_split() -> None:
    dataset = build_benchmark_dataset()
    assert len(dataset) == 150

    split_counts = Counter(s.split for s in dataset)
    assert split_counts["dev"] == 90
    assert split_counts["eval"] == 60

    cat_counts = Counter(s.category for s in dataset)
    assert len(cat_counts) == 10
    assert all(cnt == 15 for cnt in cat_counts.values())

    # All IDs unique and dev/eval completely disjoint
    assert len({s.scenario_id for s in dataset}) == 150
    dev_ids = {s.scenario_id for s in dataset if s.split == "dev"}
    eval_ids = {s.scenario_id for s in dataset if s.split == "eval"}
    assert dev_ids.isdisjoint(eval_ids)


def test_benchmark_runner_compares_memorax_and_baseline_and_exports_reports(
    engine: Engine, tmp_path: Path
) -> None:
    settings = make_settings()
    runner = BenchmarkRunner(
        settings=settings,
        llm_provider=AgentStubLLMProvider(),
        embedding_provider=DeterministicTestEmbeddingProvider(),
        pricing=PricingConfig(),
    )

    with Session(engine) as session:
        ws = create_workspace(
            session, name="Bench Test WS", slug="bench-test-ws", pepper=settings.secret_key
        ).workspace

        report = runner.run(
            session,
            target_workspace_id=ws.id,
            split="eval",
            use_llm=False,
            output_dir=tmp_path,
            persist_to_db=True,
            run_name="pytest-eval-run",
        )

        assert report.total_scenarios == 60
        assert report.memorax.overall_answer_accuracy >= 0.90
        assert report.memorax.historical_retrieval_accuracy >= 0.90
        assert report.memorax.context_aware_retrieval_accuracy >= 0.90
        assert report.memorax.conflict_detection_f1 is not None
        assert report.memorax.conflict_detection_f1 >= 0.90
        assert report.memorax.resolution_decision_accuracy is not None
        assert report.memorax.resolution_decision_accuracy >= 0.90
        assert report.memorax.incorrect_overwrite_rate == 0.0
        assert report.memorax.dependency_impact_precision == 1.0
        assert report.memorax.dependency_impact_recall == 1.0
        assert report.memorax.api_cost_estimate_usd is None

        # Baseline cannot detect conflicts, make resolution decisions, or compute impacts
        assert report.baseline.conflict_detection_precision is None
        assert report.baseline.conflict_detection_f1 is None
        assert report.baseline.resolution_decision_accuracy is None
        assert report.baseline.dependency_impact_precision is None
        assert report.memorax.overall_answer_accuracy > report.baseline.overall_answer_accuracy

        assert len(report.representative_scenarios) == 3
        assert report.json_path is not None and Path(report.json_path).exists()
        assert report.csv_path is not None and Path(report.csv_path).exists()

        csv_text = Path(report.csv_path).read_text(encoding="utf-8")
        assert "conflict_detection_f1" in csv_text
        assert ",N/A" in csv_text

        stored = list(
            session.scalars(
                select(BenchmarkResult).where(BenchmarkResult.workspace_id == ws.id)
            ).all()
        )
        assert len(stored) == 2
