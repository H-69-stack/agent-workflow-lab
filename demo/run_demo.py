#!/usr/bin/env python
"""One-shot demo: run the M and F channels end-to-end and print what they found.

This exists so that "does it work" is answerable in one command instead of five, and so the
numbers in the README can be re-derived rather than trusted.  It talks to the library
directly (not over HTTP) because the point is to exercise the science, not the transport.

    python demo/run_demo.py            # full 37 labelled tasks
    python demo/run_demo.py --limit 8  # fast smoke run

Writes to ``workspace/demo/`` so a demo never mixes with research records.

On Windows the console defaults to GBK and the Chinese section headers come out as
mojibake; set ``PYTHONIOENCODING=utf-8`` (PowerShell: ``$env:PYTHONIOENCODING="utf-8"``).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

import os

os.environ.setdefault("WRL_WORKSPACE", str(REPO_ROOT / "workspace" / "demo"))

from lab.config import settings  # noqa: E402
from lab.experiments import (  # noqa: E402
    ExperimentRunner,
    run_fidelity_experiment,
    run_instrument_experiment,
)
from lab.store import Store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="cap the number of tasks")
    parser.add_argument("--dataset", default=None, help="cwru / hust / pu")
    parser.add_argument("--analysis-path", default="fft_envelope")
    args = parser.parse_args()

    settings.ensure()
    store = Store(settings.db_path)

    print(f"workspace   {settings.workspace}")
    print(f"main system {settings.main_system}")

    # ---- M channel ------------------------------------------------------------------
    instrument_id = store.create_experiment(
        name="demo-instrument",
        kind="instrument",
        config={"task_limit": args.limit, "dataset": args.dataset},
    )
    runner = ExperimentRunner(store, instrument_id)
    summary = runner.run_sync(
        run_instrument_experiment,
        task_limit=args.limit,
        dataset=args.dataset,
        analysis_path=args.analysis_path,
    )
    instrument = summary["instrument"]
    print("\n=== M 通道：尺子本身 ===")
    print(f"  实验        {instrument_id}")
    print(f"  覆盖率      {instrument['coverage']:.3f}  (>= 0.80 才过 M 闸门)")
    print(f"  准确率      {instrument['accuracy']:.3f}  (>= 0.60 才过 M 闸门)")
    print(f"  判定        {instrument['verdict']}")

    # ---- F channel ------------------------------------------------------------------
    fidelity_id = store.create_experiment(
        name="demo-fidelity",
        kind="fidelity",
        config={"task_limit": args.limit, "dataset": args.dataset},
    )
    runner = ExperimentRunner(store, fidelity_id)
    summary = runner.run_sync(
        run_fidelity_experiment,
        task_limit=args.limit,
        dataset=args.dataset,
        analysis_path=args.analysis_path,
    )

    print("\n=== F 通道：保真阶梯 ===")
    print(f"  实验        {fidelity_id}")
    print(f"  参考档      {summary['reference_level']}")
    print(f"  耗时        {summary['wall_seconds']:.1f}s")
    print()
    header = f"  {'档':<4}{'算子':<22}{'成本':>6}{'准确率':>8}{'rho':>8}{'flip':>8}{'CR':>8}  闸门"
    print(header)
    print("  " + "-" * (len(header) - 2))
    for rung in summary["rungs"]:
        gate = "基线" if rung["is_reference"] else ("过" if rung["verdict"]["usable_as_proxy"] else "不过")
        print(
            f"  {rung['level_id']:<4}{rung['operator']:<22}{rung['estimated_cost']:>6.2f}"
            f"{rung['accuracy']:>8.3f}{rung['spearman']:>8.3f}{rung['flip_rate']:>8.3f}"
            f"{rung['calibration_ratio']:>8.3f}  {gate}"
        )

    # The two facts worth printing explicitly, because they are the finding and a reader
    # skimming a table can otherwise miss both.
    cheapest = min(summary["rungs"], key=lambda r: r["estimated_cost"])
    twin = [r for r in summary["rungs"] if r["level_id"] != cheapest["level_id"] and r["estimated_cost"] == cheapest["estimated_cost"]]
    if twin:
        other = twin[0]
        print(
            f"\n  同成本 {cheapest['estimated_cost']}× 的两档："
            f"{cheapest['level_id']} 准确率 {cheapest['accuracy']:.3f} vs "
            f"{other['level_id']} {other['accuracy']:.3f} "
            f"→ 差 {abs(cheapest['accuracy'] - other['accuracy']):.3f}"
        )
    # "Free lunch" is judged on label verdicts, not on rho: utility also carries the
    # contract checks, so a rung can flip nothing and still differ slightly in utility on
    # a task whose band edge moved — that is the measurement working, not a discrepancy.
    free = [
        r
        for r in summary["rungs"]
        if not r["is_reference"] and r["flip_rate"] == 0 and r["regression_rate"] == 0 and r["estimated_cost"] < 1
    ]
    for rung in free:
        print(
            f"  {rung['level_id']} 与全保真判定完全一致（flip=0, regress=0，准确率同为 "
            f"{rung['accuracy']:.3f}），成本却是 {rung['estimated_cost']}× → 免费午餐"
        )

    flips = summary.get("flip_matrix") or {}
    if flips.get("levels"):
        levels = flips["levels"]
        matrix = flips["matrix"]
        print("\n  翻转矩阵（行→列）")
        print("        " + "".join(f"{level:>9}" for level in levels))
        for index, row in enumerate(matrix):
            print(f"    {levels[index]:<4}" + "".join(f"{value:>9.3f}" for value in row))

    out = settings.experiments_dir / "demo_summary.json"
    out.write_text(
        json.dumps({"instrument": instrument_id, "fidelity": fidelity_id, "summary": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n  summary -> {out}")
    print(f"  UI      -> cd frontend && npm run dev   (backend: cd backend && python -m lab.serve)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
