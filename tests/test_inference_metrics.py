from evals.run import inference_summary


def test_free_router_is_live_and_zero_cost():
    report = inference_summary([{"usage": {"mode": "openrouter", "model": "example/free:free",
                                            "backup": True}, "issues": [], "violations": []}])
    assert report["live_cases"] == report["backup_cases"] == 1
    assert report["llm_cost_usd"] == 0


def test_mixed_run_reports_real_inference_separately():
    rows = [
        {"usage": {"mode": "groq", "model": "openai/gpt-oss-120b", "backup": True,
                   "input_tokens": 1000, "output_tokens": 100}, "issues": [], "violations": []},
        {"usage": {"mode": "fallback", "fallback_reason": "HTTP 429"}},
        {"usage": {}},
    ]
    report = inference_summary(rows)
    assert report["live_cases"] == report["live_passed"] == report["backup_cases"] == 1
    assert report["fallback_reasons"] == {"HTTP 429": 1}
    assert report["llm_cost_known_usd"] == 0.000401
    assert "llm_cost_usd" not in report
    assert inference_summary(rows[:1])["llm_cost_usd"] == 0.000401
