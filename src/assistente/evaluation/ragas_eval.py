"""RAGAS evaluation for Assistente Contas a Pagar."""

import json
import asyncio
from typing import List, Dict, Any, Optional
from datetime import datetime
from pathlib import Path

# Optional RAGAS imports
try:
    from ragas import evaluate
    from ragas.metrics import (
        faithfulness,
        answer_relevancy,
        context_precision,
        context_recall,
        context_relevancy,
    )
    from datasets import Dataset
    RAGAS_AVAILABLE = True
except ImportError:
    RAGAS_AVAILABLE = False

from assistente.graph.builder import build_graph
from assistente.graph.state import create_initial_state


def load_evaluation_dataset(file_path: str) -> List[Dict[str, Any]]:
    """Load evaluation dataset from JSONL file."""
    cases = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


async def run_graph_on_cases(
    graph,
    test_cases: List[Dict[str, Any]],
    max_concurrent: int = 5
) -> List[Dict[str, Any]]:
    """Run graph on test cases and collect results for RAGAS evaluation."""
    semaphore = asyncio.Semaphore(max_concurrent)
    
    async def run_with_semaphore(case):
        async with semaphore:
            state = create_initial_state(
                email_raw=case.get("email_raw"),
                attachments=case.get("attachments", []),
                cost_limit_usd=case.get("cost_limit_usd", 0.50)
            )
            
            config = {"configurable": {"thread_id": case["id"]}}
            result = await graph.ainvoke(state, config=config)
            
            return {
                "id": case["id"],
                "category": case.get("category", "unknown"),
                "question": f"Process email with NF-e and boleto: {case.get('email_raw', '')[:100]}",
                "context": _extract_context(result),
                "answer": _extract_answer(result),
                "ground_truth": _extract_ground_truth(case),
                "success": True,
                "cost_spent_usd": result.get("cost_spent_usd", 0),
                "error": None
            }
    
    tasks = [run_with_semaphore(case) for case in test_cases]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # Handle exceptions
    processed_results = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            processed_results.append({
                "id": test_cases[i]["id"],
                "category": test_cases[i].get("category", "unknown"),
                "question": f"Process email: {test_cases[i].get('email_raw', '')[:100]}",
                "context": [],
                "answer": "",
                "ground_truth": _extract_ground_truth(test_cases[i]),
                "success": False,
                "cost_spent_usd": 0,
                "error": str(result)
            })
        else:
            processed_results.append(result)
    
    return processed_results


def _extract_context(result: Dict[str, Any]) -> List[str]:
    """Extract context from graph result for RAGAS."""
    context = []
    
    # Add NF-e extraction context
    if result.get("nfe_data"):
        nfe = result["nfe_data"]
        context.append(f"NF-e: {nfe.get('nfe_number')} from {nfe.get('emitter_name')} (CNPJ: {nfe.get('emitter_cnpj')})")
        context.append(f"Value: {nfe.get('total_value')}")
        context.append(f"Issue date: {nfe.get('issue_date')}")
    
    # Add NotaCerta validation context
    if result.get("notacerta_result"):
        nc = result["notacerta_result"]
        context.append(f"NotaCerta validation: {'PASS' if nc.valid else 'FAIL'}")
        for finding in nc.findings:
            context.append(f"Finding: {finding}")
    
    # Add ERP matching context
    if result.get("erp_matches"):
        for match in result["erp_matches"]:
            context.append(f"ERP Match: Order {match.get('order_number')} (score: {match.get('match_score')})")
    
    # Add boleto context
    if result.get("boleto_data"):
        bd = result["boleto_data"]
        context.append(f"Boleto: Value {bd.get('valor')}, Due {bd.get('vencimento')}")
    
    return context


def _extract_answer(result: Dict[str, Any]) -> str:
    """Extract final answer from graph result."""
    if result.get("approval"):
        return f"Approval: {result['approval'].get('status', 'unknown')}"
    elif result.get("proposal"):
        return f"Proposal generated: {result['proposal'].get('proposal_id', 'unknown')}"
    elif not result.get("notacerta_result") or not result["notacerta_result"].valid:
        return "Validation failed"
    elif not result.get("erp_matches"):
        return "No ERP match found"
    else:
        return "Processing incomplete"


def _extract_ground_truth(case: Dict[str, Any]) -> str:
    """Extract ground truth from test case."""
    expected = case.get("expected", {})
    if expected.get("should_approve"):
        return "Approve payment"
    elif expected.get("validation_failed"):
        return "Reject: Validation failed"
    elif expected.get("no_erp_match"):
        return "Reject: No ERP match"
    elif expected.get("ambiguous_match"):
        return "Reject: Ambiguous match"
    elif expected.get("boleto_error"):
        return "Reject: Boleto parsing error"
    elif expected.get("human_rejection"):
        return "Reject: Human rejected"
    else:
        return "Unknown"


def prepare_ragas_dataset(results: List[Dict[str, Any]]) -> Optional["Dataset"]:
    """Prepare dataset for RAGAS evaluation."""
    if not RAGAS_AVAILABLE:
        return None
    
    # Filter successful results
    successful = [r for r in results if r["success"]]
    if not successful:
        return None
    
    data = {
        "question": [r["question"] for r in successful],
        "contexts": [r["context"] for r in successful],
        "answer": [r["answer"] for r in successful],
        "ground_truth": [r["ground_truth"] for r in successful],
    }
    
    return Dataset.from_dict(data)


async def run_ragas_evaluation(
    test_cases_path: str = "tests/synthetic/test_cases.jsonl",
    output_path: Optional[str] = None,
    max_concurrent: int = 5
) -> Dict[str, Any]:
    """Run RAGAS evaluation on the graph."""
    
    if not RAGAS_AVAILABLE:
        return {
            "error": "RAGAS not installed. Install with: pip install ragas datasets",
            "ragas_available": False
        }
    
    # Load test cases
    test_cases = load_evaluation_dataset(test_cases_path)
    
    # Build graph
    graph = build_graph()
    
    # Run graph on test cases
    print(f"Running graph on {len(test_cases)} test cases...")
    results = await run_graph_on_cases(graph, test_cases, max_concurrent)
    
    # Prepare RAGAS dataset
    dataset = prepare_ragas_dataset(results)
    if dataset is None:
        return {
            "error": "No successful results to evaluate",
            "ragas_available": True,
            "total_cases": len(test_cases),
            "successful": len([r for r in results if r["success"]])
        }
    
    # Define metrics
    metrics = [
        faithfulness,
        answer_relevancy,
        context_precision,
        context_recall,
        context_relevancy,
    ]
    
    # Run evaluation
    print("Running RAGAS evaluation...")
    ragas_result = evaluate(dataset, metrics=metrics)
    
    # Prepare output
    output = {
        "timestamp": datetime.utcnow().isoformat(),
        "ragas_available": True,
        "total_cases": len(test_cases),
        "successful_cases": len([r for r in results if r["success"]]),
        "metrics": {
            "faithfulness": float(ragas_result["faithfulness"]),
            "answer_relevancy": float(ragas_result["answer_relevancy"]),
            "context_precision": float(ragas_result["context_precision"]),
            "context_recall": float(ragas_result["context_recall"]),
            "context_relevancy": float(ragas_result["context_relevancy"]),
        },
        "details": ragas_result.to_pandas().to_dict(orient="records") if hasattr(ragas_result, "to_pandas") else []
    }
    
    # Save if output path provided
    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, default=str, ensure_ascii=False)
        print(f"Results saved to {output_path}")
    
    return output


def print_ragas_results(results: Dict[str, Any]):
    """Print RAGAS evaluation results."""
    if not results.get("ragas_available"):
        print(f"RAGAS evaluation not available: {results.get('error')}")
        return
    
    if "error" in results:
        print(f"RAGAS evaluation error: {results['error']}")
        return
    
    print("\n" + "=" * 60)
    print("RAGAS EVALUATION RESULTS")
    print("=" * 60)
    print(f"Total cases: {results['total_cases']}")
    print(f"Successful: {results['successful_cases']}")
    print(f"\nMetrics:")
    for metric, value in results["metrics"].items():
        print(f"  {metric}: {value:.4f}")
    
    # Check thresholds
    print("\n" + "=" * 60)
    print("RAGAS GATES")
    print("=" * 60)
    
    gates_passed = True
    if results["metrics"]["faithfulness"] < 0.80:
        print(f"❌ FAIL: Faithfulness {results['metrics']['faithfulness']:.2%} < 80%")
        gates_passed = False
    else:
        print(f"✅ PASS: Faithfulness {results['metrics']['faithfulness']:.2%} ≥ 80%")
    
    if results["metrics"]["answer_relevancy"] < 0.80:
        print(f"❌ FAIL: Answer Relevancy {results['metrics']['answer_relevancy']:.2%} < 80%")
        gates_passed = False
    else:
        print(f"✅ PASS: Answer Relevancy {results['metrics']['answer_relevancy']:.2%} ≥ 80%")
    
    if results["metrics"]["context_precision"] < 0.70:
        print(f"❌ FAIL: Context Precision {results['metrics']['context_precision']:.2%} < 70%")
        gates_passed = False
    else:
        print(f"✅ PASS: Context Precision {results['metrics']['context_precision']:.2%} ≥ 70%")
    
    if results["metrics"]["context_recall"] < 0.70:
        print(f"❌ FAIL: Context Recall {results['metrics']['context_recall']:.2%} < 70%")
        gates_passed = False
    else:
        print(f"✅ PASS: Context Recall {results['metrics']['context_recall']:.2%} ≥ 70%")
    
    if gates_passed:
        print("\n✅ ALL RAGAS GATES PASSED")
    else:
        print("\n❌ SOME RAGAS GATES FAILED")


if __name__ == "__main__":
    import argparse
    import sys
    
    parser = argparse.ArgumentParser(description="Run RAGAS evaluation")
    parser.add_argument("-t", "--test-cases", default="tests/synthetic/test_cases.jsonl", help="Path to test cases")
    parser.add_argument("-o", "--output", help="Output results JSON file")
    parser.add_argument("-c", "--concurrency", type=int, default=5, help="Max concurrent runs")
    args = parser.parse_args()
    
    result = asyncio.run(run_ragas_evaluation(
        test_cases_path=args.test_cases,
        output_path=args.output,
        max_concurrent=args.concurrency
    ))
    
    print_ragas_results(result)
    
    if result.get("error") or not result.get("ragas_available"):
        sys.exit(1)