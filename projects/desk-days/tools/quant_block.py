"""Print the quantitative models block of the day, as the original program printed it.

    python3 quant_block.py          run in the day's folder; reads quant.json

The original pasted this block into its synthesis prompt. `_quant_block` below is that program's
own function, copied without a change, so the synthesizer reads the same lines and the same
"IMPORTANT RULES". When the day has no quantitative signals it prints nothing, as the original
pasted nothing. The adapter (bench/case4/run_package.py) runs it and puts what it prints in the
synthesizer's task, line for line.
"""
import json
import sys
from pathlib import Path
from typing import Any, Dict


def _quant_block(quant_signals: Dict[str, Any]) -> str:
    """The quantitative model outputs as a prompt block (empty when there are none)."""
    if not quant_signals:
        return ""
    block = "\n=== QUANTITATIVE MODELS (platform pipeline: these are HARD DATA, not opinions) ===\n"
    if "regime" in quant_signals:
        reg = quant_signals["regime"]
        block += f"HMM REGIME: {reg['current']} (probabilities: {json.dumps(reg['probabilities'])})\n"
    if "risk" in quant_signals:
        rk = quant_signals["risk"]
        block += (
            f"BOOK RISK: vol={rk['annualized_vol']:.1%}, "
            f"VaR95=${rk['var_95_1d']:,.0f}, CVaR95=${rk['cvar_95_1d']:,.0f}, "
            f"E[MDD]={rk['expected_max_drawdown']:.1%}, "
            f"Eff.N={rk['effective_n']:.1f}, HHI={rk.get('hhi', 'n/a')}\n"
        )
    if "scenarios" in quant_signals:
        block += "STRESS SCENARIOS:\n"
        for sc in quant_signals["scenarios"]:
            block += f"  {sc['name']}: {sc['pnl_pct']:+.1%} ({sc.get('description', '')})\n"
    if "cross_asset" in quant_signals:
        ca = quant_signals["cross_asset"]
        block += "CROSS-ASSET SIGNALS:\n"
        if "credit.slope_z60" in ca:
            block += f"  Credit curve slope z-score: {ca['credit.slope_z60']:+.2f} (>2=flight to quality, <-1.5=complacency)\n"
        if "credit.ccc_bbb_ratio" in ca:
            block += f"  CCC/BBB ratio: {ca['credit.ccc_bbb_ratio']:.2f} (normal 2.5-4.0, stressed >5.0)\n"
        if "hl.funding_regime" in ca:
            regime_labels = {-2: "CAPITULATION", -1: "bearish", 0: "neutral", 1: "bullish", 2: "EUPHORIA"}
            regime_val = int(ca["hl.funding_regime"])
            block += f"  Perp funding regime: {regime_labels.get(regime_val, '?')} ({regime_val})\n"
        if "hl.funding_convergence" in ca:
            block += f"  Funding convergence: {ca['hl.funding_convergence']:.2f} (1.0=unanimous, 0=split)\n"
        if "divergence.credit_equity" in ca:
            div_ce = ca["divergence.credit_equity"]
            block += f"  Credit-equity divergence: {div_ce:+.2f} (>1.5=credit sees more risk, <-1.5=VIX sees more)\n"
        if "divergence.stress_composite" in ca:
            block += f"  Stress composite: {ca['divergence.stress_composite']:+.2f}\n"
    if "factor_signals" in quant_signals:
        block += "FACTOR SIGNALS (composite of 60+ daily alpha factors per symbol):\n"
        for fs in quant_signals["factor_signals"][:20]:
            block += f"  {fs['symbol']}: score={fs['score']:+.3f} action={fs['action']} ({fs['coverage']} factors)\n"
    block += (
        "\nIMPORTANT RULES:\n"
        "- Factor signals are QUANTITATIVE EVIDENCE. If factor_action=sell for a symbol, "
        "you need STRONG qualitative reasons to override it with a buy.\n"
        "- If regime=bearish, limit long positions and prioritize hedges.\n"
        "- If HHI>0.25 (concentrated), suggest diversifying trades.\n"
        "- Confidence must be a NUMBER 0.0-1.0: 0.9=very high, 0.7=solid, 0.5=balanced, 0.3=speculative.\n"
    )
    return block


if __name__ == "__main__":
    sys.stdout.write(_quant_block(json.loads(Path("quant.json").read_text())))
