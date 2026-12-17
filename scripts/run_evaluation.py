#!/usr/bin/env python3
"""Run evaluation suite for Assistente Contas a Pagar."""

import json
import asyncio
import time
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any
from statistics import mean, stdev
import sys

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from assistente.graph.builder import build_graph
from assistente.graph.state import create_initial_state


async def run_single_case(graph, test_case: dict) -> dict:
    """Run a single test case through the graph."""
    state = create_initial_state(
        email_raw=test_case.get("email_raw"),
        attachments=test_case.get("attachments", []),
        cost_limit_usd=test_case.get("cost_limit_usd", 0.50)
    )
    
    start_time = time.time()
    try:
        # Run graph
        config = {"configurable": {"thread_id": test_case["id"]}}
        result = await graph.ainvoke(state, config=config)
        duration = time.time() - start_time
        
        return {
            "id": test_case["id"],
            "category": test_case["category"],
            "success": True,
            "duration_s": duration,
            "cost_spent_usd": result.get("cost_spent_usd", 0),
            "final_status": "completed",
            "proposal_approved": result.get("approval", {}).get("status") == "approved" if result.get("approval") else False,
            "validation_passed": result.get("notacerta_result", {}).valid if result.get("notacerta_result") else False,
            "erp_match_found": bool(result.get("erp_matches")),
            "proposal_generated": bool(result.get("proposal")),
            "error": None
        }
    except Exception as e:
        duration = time.time() - start_time
        return {
            "id": test_case["id"],
            "category": test_case["category"],
            "success": False,
            "duration_s": duration,
            "cost_spent_usd": 0,
            "final_status": "error",
            "error": str(e),
            "error_type": type(e).__name__
        }


async def run_evaluation(test_cases: list, max_concurrent: int = 5) -> dict:
    """Run evaluation on all test cases."""
    graph = build_graph()
    
    print(f"Running evaluation on {len(test_cases)} test cases...")
    print(f"Max concurrent: {max_concurrent}")
    print("-" * 60)
    
    # Run with semaphore for concurrency control
    semaphore = asyncio.Semaphore(max_concurrent)
    
    async def run_with_semaphore(case):
        async with semaphore:
            return await run_single_case(graph, case)
    
    tasks = [run_with_semaphore(case) for case in test_cases]
    results = await asyncio.gather(*tasks)
    
    return results


def compute_metrics(results: list) -> dict:
    """Compute evaluation metrics."""
    total = len(results)
    successful = [r for r in results if r["success"]]
    failed = [r for r in results if not r["success"]]
    
    # Overall metrics
    accuracy = len([r for r in successful if r.get("proposal_approved", False) == (r.get("category") == "valid_match")]) / total if total > 0 else 0
    
    # By category
    by_category = {}
    for r in results:
        cat = r["category"]
        if cat not in by_category:
            by_category[cat] = {"total": 0, "success": 0, "correct": 0}
        by_category[cat]["total"] += 1
        if r["success"]:
            by_category[cat]["success"] += 1
            # Correct if: valid_match and approved, or not valid_match and not approved
            expected_approve = r["category"] == "valid_match"
            actual_approve = r.get("proposal_approved", False)
            if expected_approve == actual_approve:
                by_category[cat]["correct"] += 1
    
    # Cost metrics
    costs = [r.get("cost_spent_usd", 0) for r in results if r["success"]]
    durations = [r["duration_s"] for r in results if r["success"]]
    
    return {
        "total_cases": total,
        "successful": len(successful),
        "failed": len(failed),
        "accuracy": accuracy,
        "by_category": {
            cat: {
                "total": v["total"],
                "success_rate": v["success"] / v["total"] if v["total"] > 0 else 0,
                "accuracy": v["correct"] / v["total"] if v["total"] > 0 else 0
            }
            for cat, v in by_category.items()
        },
        "cost": {
            "mean_usd": mean(costs) if costs else 0,
            "max_usd": max(costs) if costs else 0,
            "min_usd": min(costs) if costs else 0,
            "total_usd": sum(costs),
        },
        "latency": {
            "mean_s": mean(durations) if durations else 0,
            "p50_s": sorted(durations)[len(durations)//2] if durations else 0,
            "p95_s": sorted(durations)[int(len(durations)*0.95)] if durations else 0,
            "max_s": max(durations) if durations else 0,
        },
        "errors": [
            {"id": r["id"], "error": r.get("error"), "type": r.get("error_type")}
            for r in results if not r["success"]
        ]
    }


def load_test_cases(file_path: str) -> list:
    """Load test cases from JSONL file."""
    cases = []
    with open(test_cases, 'r') as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


async def main():
    parser = argparse.ArgumentParser(description="Run evaluation suite")
    parser.add_argument("-t", "--test-cases", default="tests/synthetic/test_cases.jsonl", help="Path to test cases JSONL")
    parser.add_argument("-c", "--concurrency", type=int, default=5, help="Max concurrent runs")
    parser.add_argument("-o", "--output", help="Output results JSON file")
    args = parser.parse_args()
    
    # Load test cases
    test_cases = load_test_cases(args.test_cases)
    print(f"Loaded {len(test_cases)} test cases")
    
    # Run evaluation
    start = time.time()
    results = await run_evaluation(test_cases, max_concurrent=args.concurrency)
    elapsed = time.time() - start
    
    # Compute metrics
    metrics = compute_metrics(results)
    metrics["total_time_s"] = elapsed
    
    # Print results
    print("\n" + "=" * 60)
    print("EVALUATION RESULTS")
    print("=" * 60)
    print(f"Total cases: {metrics['total_cases']}")
    print(f"Successful: {metrics['successful']}")
    print(f"Failed: {metrics['failed']}")
    print(f"Accuracy: {metrics['accuracy']:.2%}")
    print(f"\nBy Category:")
    for cat, m in metrics["by_category"].items():
        print(f"  {cat}: {m['total']} total, {m['success_rate']:.1%} success, {m['accuracy']:.1%} accuracy")
    print(f"\nCost:")
    print(f"  Mean: ${metrics['cost']['mean_usd']:.4f}")
    print(f"  Max: ${metrics['cost']['max_usd']:.4f}")
    print(f"  Total: ${metrics['cost']['total_usd']:.4f}")
    print(f"\nLatency:")
    print(f"  Mean: {metrics['latency']['mean_s']:.2f}s")
    print(f"  P50: {metrics['latency']['p50_s']:.2f}s")
    print(f"  P95: {metrics['latency']['p95_s']:.2f}s")
    print(f"  Max: {metrics['latency']['max_s']:.2f}s")
    print(f"\nTotal time: {metrics['total_time_s']:.1f}s")
    
    # Check CI gates
    print("\n" + "=" * 60)
    print("CI GATES")
    print("=" * 60)
    
    gates_passed = True
    if metrics["accuracy"] < 0.90:
        print(f"❌ FAIL: Accuracy {metrics['accuracy']:.2%} < 90%")
        gates_passed = False
    else:
        print(f"✅ PASS: Accuracy {metrics['accuracy']:.2%} ≥ 90%")
    
    if metrics["cost"]["mean_usd"] > 0.50:
        print(f"❌ FAIL: Mean cost ${metrics['cost']['mean_usd']:.4f} > $0.50")
        gates_passed = False
    else:
        print(f"✅ PASS: Mean cost ${metrics['cost']['mean_usd']:.4f} ≤ $0.50")
    
    if metrics["latency"]["p95_s"] > 10:
        print(f"❌ FAIL: P95 latency {metrics['latency']['p95_s']:.1f}s > 10s")
        gates_passed = False
    else:
        print(f"✅ PASS: P95 latency {metrics['latency']['p95_s']:.1f}s ≤ 10s")
    
    if gates_passed:
        print("\n✅ ALL GATES PASSED")
    else:
        print("\n❌ SOME GATES FAILED")
        sys.exit(1)
    
    # Save results if output specified
    if args.output:
        output = {
            "timestamp": datetime.utcnow().isoformat(),
            "metrics": metrics,
            "results": results
        }
        with open(args.output, 'w') as f:
            json.dump(output, f, indent=2, default=str)
        print(f"\nResults saved to {args.output}")


if __name__ == "__main__":
    asyncio.run(main())