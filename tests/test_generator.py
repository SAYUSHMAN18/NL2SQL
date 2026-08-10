from app.pipeline.generator import build_prompt, extract_sql


def test_prompt_contains_security_rules():
    prompt = build_prompt("total sales by state")

    assert "exactly ONE SELECT query" in prompt
    assert "Never INSERT" in prompt
    assert "Never DELETE" in prompt
    assert "Never read server files" in prompt


def test_retrieved_schema_is_injected():
    prompt = build_prompt(
        "total sales by state",
        "stores(store_id, state)\ninvoices(invoice_id, store_id, inv_status)",
    )

    assert "stores(store_id, state)" in prompt
    assert "invoices(invoice_id, store_id, inv_status)" in prompt


def test_extract_sql_removes_fence():
    sql = extract_sql("```sql\nSELECT * FROM stores\n```")

    assert sql == "SELECT * FROM stores"
