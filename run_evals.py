#!/usr/bin/env python3
"""
BeeAI Multi-Agent Eval Runner
===============================
Runs evaluations against agent skills to verify they meet expectations.

For each skill with an evals/ directory, the runner:
  1. Loads the agent from its SKILL.md
  2. Runs each eval prompt through the agent
  3. Checks expectations against the output (LLM-as-judge or string matching)
  4. Produces a results JSON + summary report

Usage:
    # Run all skill evals
    python run_evals.py

    # Run evals for a specific skill
    python run_evals.py --skill research-agent

    # Run with a specific LLM judge (for expectation grading)
    python run_evals.py --judge ollama:granite3.3:8b

    # Dry run — show what would be tested without running agents
    python run_evals.py --dry-run
"""

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv

load_dotenv()

from core.skill_loader import discover_skills, discover_evals, load_skill, resolve_llm_model, parse_skill_md
from core.config import get_llm_model


# ---------------------------------------------------------------------------
# Expectation Grading
# ---------------------------------------------------------------------------

async def grade_expectation_llm(
    prompt: str,
    agent_output: str,
    expectation: str,
    judge_model: str,
) -> dict:
    """
    Use an LLM as judge to evaluate whether an expectation was met.
    Returns {"passed": bool, "reasoning": str}.
    """
    from beeai_framework.backend import ChatModel

    judge_prompt = (
        "You are an evaluation judge. Given an agent's input prompt, its output, "
        "and an expectation, determine if the expectation was MET or NOT MET.\n\n"
        f"PROMPT: {prompt}\n\n"
        f"AGENT OUTPUT:\n{agent_output}\n\n"
        f"EXPECTATION: {expectation}\n\n"
        "Respond with exactly one line: PASS or FAIL, followed by a brief reason.\n"
        "Example: PASS — The output correctly identifies the upward trend."
    )

    try:
        llm = ChatModel.from_name(judge_model)
        response = await llm.create(messages=[{"role": "user", "content": judge_prompt}])
        text = response.content[0].text.strip() if response.content else ""

        passed = text.upper().startswith("PASS")
        return {"passed": passed, "reasoning": text}

    except Exception as e:
        return {"passed": False, "reasoning": f"Judge error: {e}"}


def grade_expectation_heuristic(agent_output: str, expectation: str) -> dict:
    """
    Simple keyword-based grading when no LLM judge is available.
    Looks for key nouns from the expectation in the output.
    """
    output_lower = agent_output.lower()
    # Extract key phrases from expectation
    import re
    keywords = re.findall(r'[A-Za-z][a-z]{3,}', expectation)
    matched = sum(1 for kw in keywords if kw.lower() in output_lower)
    ratio = matched / max(len(keywords), 1)
    passed = ratio >= 0.4  # At least 40% keyword overlap

    return {
        "passed": passed,
        "reasoning": f"Keyword match: {matched}/{len(keywords)} ({ratio:.0%})",
    }


# ---------------------------------------------------------------------------
# Eval Runner
# ---------------------------------------------------------------------------

async def run_single_eval(
    agent,
    eval_case: dict,
    judge_model: str | None,
) -> dict:
    """Run a single eval case and grade all expectations."""
    prompt = eval_case["prompt"]
    eval_id = eval_case["id"]
    expectations = eval_case.get("expectations", [])

    print(f"    📝 Eval #{eval_id}: {prompt[:60]}...")

    start = time.time()
    try:
        response = await agent.run(
            messages=[{"role": "user", "content": prompt}],
        )
        output = response.result.text
        elapsed = time.time() - start
        error = None
    except Exception as e:
        output = ""
        elapsed = time.time() - start
        error = str(e)
        print(f"       ❌ Agent error: {e}")

    # Grade expectations
    results = []
    for exp in expectations:
        if error:
            grade = {"passed": False, "reasoning": f"Agent error: {error}"}
        elif judge_model:
            grade = await grade_expectation_llm(prompt, output, exp, judge_model)
        else:
            grade = grade_expectation_heuristic(output, exp)

        results.append({
            "expectation": exp,
            "passed": grade["passed"],
            "reasoning": grade["reasoning"],
        })

        status = "✅" if grade["passed"] else "❌"
        print(f"       {status} {exp[:50]}...")

    passed_count = sum(1 for r in results if r["passed"])
    total = len(results)

    return {
        "eval_id": eval_id,
        "prompt": prompt,
        "expected_output": eval_case.get("expected_output", ""),
        "agent_output": output[:2000],
        "error": error,
        "elapsed_seconds": round(elapsed, 2),
        "expectations": results,
        "passed": passed_count,
        "total": total,
        "pass_rate": round(passed_count / max(total, 1), 2),
    }


async def run_skill_evals(
    skill_dir: str,
    judge_model: str | None,
    dry_run: bool = False,
) -> dict:
    """Run all evals for a single skill."""
    evals_data = discover_evals(skill_dir)
    if not evals_data:
        return {"skill": skill_dir, "status": "no_evals"}

    skill_name = evals_data.get("skill_name", Path(skill_dir).name)
    eval_cases = evals_data.get("evals", [])

    print(f"\n🧪 {skill_name} — {len(eval_cases)} eval(s)")

    if dry_run:
        for ec in eval_cases:
            print(f"    #{ec['id']}: {ec['prompt'][:60]}...")
            for exp in ec.get("expectations", []):
                print(f"       → {exp}")
        return {"skill": skill_name, "status": "dry_run", "eval_count": len(eval_cases)}

    # Load the agent
    try:
        agent = await load_skill(skill_dir)
    except Exception as e:
        print(f"  ❌ Failed to load skill: {e}")
        return {"skill": skill_name, "status": "load_error", "error": str(e)}

    # Resolve which LLM this agent is using
    meta = parse_skill_md(skill_dir)
    agent_llm = resolve_llm_model(meta)

    # Run each eval case
    results = []
    for ec in eval_cases:
        result = await run_single_eval(agent, ec, judge_model)
        results.append(result)

    total_expectations = sum(r["total"] for r in results)
    total_passed = sum(r["passed"] for r in results)
    overall_rate = round(total_passed / max(total_expectations, 1), 2)

    print(f"\n  📊 {skill_name}: {total_passed}/{total_expectations} expectations passed ({overall_rate:.0%})")

    return {
        "skill": skill_name,
        "agent_llm": agent_llm,
        "status": "completed",
        "eval_results": results,
        "summary": {
            "total_evals": len(results),
            "total_expectations": total_expectations,
            "total_passed": total_passed,
            "pass_rate": overall_rate,
        },
    }


# ---------------------------------------------------------------------------
# Report Generation
# ---------------------------------------------------------------------------

def generate_report(all_results: list, output_dir: str) -> str:
    """Generate a JSON results file and print a summary table."""
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "global_llm": get_llm_model(),
        "skills": all_results,
    }

    # Calculate totals
    completed = [r for r in all_results if r.get("status") == "completed"]
    total_exp = sum(r["summary"]["total_expectations"] for r in completed)
    total_pass = sum(r["summary"]["total_passed"] for r in completed)
    overall = round(total_pass / max(total_exp, 1), 2)

    report["overall"] = {
        "skills_tested": len(completed),
        "total_expectations": total_exp,
        "total_passed": total_pass,
        "pass_rate": overall,
    }

    # Write JSON report
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    report_file = out_path / "eval_results.json"
    report_file.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    # Print summary
    print("\n" + "=" * 60)
    print("  EVAL RESULTS SUMMARY")
    print("=" * 60)
    print(f"  {'Skill':<25} {'Pass Rate':>10} {'Passed':>8} {'Total':>8}")
    print("  " + "-" * 53)
    for r in completed:
        s = r["summary"]
        print(f"  {r['skill']:<25} {s['pass_rate']:>9.0%} {s['total_passed']:>8} {s['total_expectations']:>8}")
    print("  " + "-" * 53)
    print(f"  {'OVERALL':<25} {overall:>9.0%} {total_pass:>8} {total_exp:>8}")
    print("=" * 60)
    print(f"\n  📄 Full report: {report_file}\n")

    return str(report_file)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

async def main():
    parser = argparse.ArgumentParser(description="Run evaluations on BeeAI agent skills")
    parser.add_argument("--skill", help="Run evals for a specific skill only (e.g. research-agent)")
    parser.add_argument("--judge", help="LLM model for expectation judging (e.g. ollama:granite3.3:8b)")
    parser.add_argument("--dry-run", action="store_true", help="Show evals without running them")
    parser.add_argument("--output", default="eval_output", help="Output directory for results")
    args = parser.parse_args()

    print("\n🧪 BeeAI Multi-Agent Eval Runner\n")
    print(f"   Global LLM: {get_llm_model()}")
    if args.judge:
        print(f"   Judge LLM:  {args.judge}")
    else:
        print("   Judge:      heuristic (use --judge for LLM-as-judge)")
    print()

    # Discover skills to eval
    if args.skill:
        skill_dirs = [f"skills/{args.skill}"]
        if not Path(skill_dirs[0]).exists():
            print(f"❌ Skill not found: {skill_dirs[0]}")
            sys.exit(1)
    else:
        skill_dirs = discover_skills("skills")

    # Run evals
    all_results = []
    for sd in skill_dirs:
        result = await run_skill_evals(sd, args.judge, args.dry_run)
        all_results.append(result)

    if not args.dry_run:
        generate_report(all_results, args.output)


if __name__ == "__main__":
    asyncio.run(main())
