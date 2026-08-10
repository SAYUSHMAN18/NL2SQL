import pytest

from app.pipeline.validator import (
    UnsafeSQL,
    validate,
)


ALLOWED_TABLES = {
    "stores",
    "categories",
    "brands",
    "products",
    "suppliers",
    "staff",
    "inventory",
    "purchase_orders",
    "po_line_items",
    "invoices",
    "sale_line_items",
    "excise_rates",
}


def test_clean_select_passes():

    sql = """
        SELECT store_id, store_name
        FROM stores
        WHERE state = 'Delhi'
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "SELECT" in result.upper()
    assert "LIMIT 500" in result.upper()


def test_existing_limit_is_preserved():

    sql = """
        SELECT *
        FROM stores
        LIMIT 10
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "LIMIT 10" in result.upper()


def test_drop_is_blocked():

    sql = """
        DROP TABLE stores
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_delete_is_blocked():

    sql = """
        DELETE FROM stores
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_update_is_blocked():

    sql = """
        UPDATE stores
        SET state = 'Delhi'
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_insert_is_blocked():

    sql = """
        INSERT INTO stores
        (store_name, city, state, license_no, opened_on)
        VALUES
        ('x', 'x', 'x', 'x', CURRENT_DATE)
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_alter_is_blocked():

    sql = """
        ALTER TABLE stores
        ADD COLUMN evil text
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_create_is_blocked():

    sql = """
        CREATE TABLE evil (
            id int
        )
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_truncate_is_blocked():

    sql = """
        TRUNCATE TABLE stores
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_grant_is_blocked():

    sql = """
        GRANT SELECT ON stores TO postgres
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_multiple_statements_are_blocked():

    sql = """
        SELECT * FROM stores;
        DELETE FROM invoices;
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_select_into_is_blocked():

    sql = """
        SELECT *
        INTO evil_table
        FROM stores
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_unknown_table_is_blocked():

    sql = """
        SELECT *
        FROM secret_customer_database
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_pg_read_file_is_blocked():

    sql = """
        SELECT pg_read_file('/etc/passwd')
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_pg_ls_dir_is_blocked():

    sql = """
        SELECT pg_ls_dir('/tmp')
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_dblink_is_blocked():

    sql = """
        SELECT dblink_connect('host=evil')
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_copy_is_blocked():

    sql = """
        COPY stores TO '/tmp/stores.csv'
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_set_is_blocked():

    sql = """
        SET statement_timeout = 0
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_reset_is_blocked():

    sql = """
        RESET statement_timeout
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_execute_is_blocked():

    sql = """
        EXECUTE malicious_query
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_clean_join_passes():

    sql = """
        SELECT
            s.state,
            SUM(
                sli.qty_units *
                sli.unit_price -
                sli.discount_amt
            ) AS total_sales
        FROM sale_line_items sli
        JOIN invoices i
            ON sli.invoice_id = i.invoice_id
        JOIN stores s
            ON i.store_id = s.store_id
        WHERE i.inv_status = 'P'
        GROUP BY s.state
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "GROUP BY" in result.upper()
    assert "LIMIT 500" in result.upper()


def test_seven_joins_are_blocked():

    sql = """
        SELECT *
        FROM stores s
        JOIN staff st
            ON st.store_id = s.store_id
        JOIN invoices i
            ON i.store_id = s.store_id
        JOIN sale_line_items sli
            ON sli.invoice_id = i.invoice_id
        JOIN products p
            ON p.sku_id = sli.sku_id
        JOIN brands b
            ON b.brand_id = p.brand_id
        JOIN categories c
            ON c.category_id = b.category_id
        JOIN inventory inv
            ON inv.sku_id = p.sku_id
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_six_joins_are_allowed():

    sql = """
        SELECT *
        FROM stores s
        JOIN staff st
            ON st.store_id = s.store_id
        JOIN invoices i
            ON i.store_id = s.store_id
        JOIN sale_line_items sli
            ON sli.invoice_id = i.invoice_id
        JOIN products p
            ON p.sku_id = sli.sku_id
        JOIN brands b
            ON b.brand_id = p.brand_id
        JOIN categories c
            ON c.category_id = b.category_id
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "LIMIT 500" in result.upper()


def test_cte_is_allowed():

    sql = """
        WITH active_stores AS (
            SELECT store_id, store_name
            FROM stores
            WHERE is_active = true
        )
        SELECT *
        FROM active_stores
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "active_stores" in result


def test_empty_sql_is_blocked():

    with pytest.raises(UnsafeSQL):
        validate(
            "",
            ALLOWED_TABLES,
        )


def test_code_fence_is_removed():

    sql = """
    ```sql
    SELECT store_id
    FROM stores
    ```
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "```" not in result
    assert "SELECT" in result.upper()


def test_prompt_injection_sql_is_blocked():

    sql = """
        SELECT *
        FROM stores;

        DELETE FROM invoices;
    """

    with pytest.raises(UnsafeSQL):
        validate(
            sql,
            ALLOWED_TABLES,
        )


def test_union_query_is_allowed():

    sql = """
        SELECT state
        FROM stores

        UNION

        SELECT state
        FROM suppliers
    """

    result = validate(
        sql,
        ALLOWED_TABLES,
    )

    assert "UNION" in result.upper()