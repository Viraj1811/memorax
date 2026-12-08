"""CLI entrypoint to execute MemoraX vs baseline benchmarks and export JSON/CSV + DB results.

Usage from ``backend/``:
    python -m app.evaluation.run_benchmark --split eval --output-dir reports
    python -m app.evaluation.run_benchmark --split all --workspace-slug memorax-local-workspace
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import build_engine, build_session_factory
from app.evaluation.runner import BenchmarkRunner, PricingConfig
from app.models.workspace import Workspace
from app.services.embeddings import build_embedding_provider
from app.services.llm.factory import build_llm_provider
from app.services.workspaces import create_workspace


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run MemoraX evaluation benchmark suite.")
    parser.add_argument(
        "--split",
        choices=("dev", "eval", "all"),
        default="eval",
        help="Dataset split to evaluate (90 dev, 60 held-out eval, or 150 all).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports"),
        help="Directory for generated JSON and CSV reports.",
    )
    parser.add_argument(
        "--workspace-slug",
        type=str,
        default=None,
        help="Target workspace slug to store BenchmarkResult rows in the DB.",
    )
    parser.add_argument(
        "--use-llm",
        action="store_true",
        help="Enable configured Gemini LLM analysis (requires GEMINI_API_KEY).",
    )
    parser.add_argument(
        "--no-db",
        action="store_true",
        help="Do not persist benchmark_results rows to the database.",
    )
    args = parser.parse_args(argv)

    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")

    settings = get_settings()
    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    embedder = build_embedding_provider(settings)
    llm = build_llm_provider(settings)

    input_rate = os.getenv("LLM_INPUT_COST_PER_1M")
    output_rate = os.getenv("LLM_OUTPUT_COST_PER_1M")
    pricing = PricingConfig(
        input_cost_per_1m_usd=float(input_rate) if input_rate else None,
        output_cost_per_1m_usd=float(output_rate) if output_rate else None,
    )

    runner = BenchmarkRunner(
        settings=settings,
        llm_provider=llm,
        embedding_provider=embedder,
        pricing=pricing,
    )

    with session_factory() as session:
        if args.workspace_slug:
            ws = session.scalar(
                select(Workspace).where(Workspace.slug == args.workspace_slug)
            )
            if ws is None:
                ws = create_workspace(
                    session,
                    name=args.workspace_slug,
                    slug=args.workspace_slug,
                    pepper=settings.secret_key,
                ).workspace
        else:
            ws = session.scalar(select(Workspace).order_by(Workspace.created_at.asc()))
            if ws is None:
                ws = create_workspace(
                    session,
                    name="Benchmark Workspace",
                    slug="benchmark-workspace",
                    pepper=settings.secret_key,
                ).workspace

        report = runner.run(
            session,
            target_workspace_id=ws.id,
            split=args.split,
            use_llm=args.use_llm,
            output_dir=args.output_dir,
            persist_to_db=not args.no_db,
        )

    print(f"Run: {report.run_name} ({report.split}, {report.total_scenarios} scenarios)")
    print(f"Embedding: {report.embedding_model} | LLM: {report.llm_model}")
    print(
        f"MemoraX  -> accuracy={report.memorax.overall_answer_accuracy:.4f}, "
        f"f1={report.memorax.conflict_detection_f1}, "
        f"decision={report.memorax.resolution_decision_accuracy}, "
        f"avg_ms={report.memorax.avg_latency_ms}"
    )
    print(
        f"Baseline -> accuracy={report.baseline.overall_answer_accuracy:.4f}, "
        f"f1=N/A, decision=N/A, avg_ms={report.baseline.avg_latency_ms}"
    )
    if report.json_path and report.csv_path:
        print(f"Reports: {report.json_path}, {report.csv_path}")
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
