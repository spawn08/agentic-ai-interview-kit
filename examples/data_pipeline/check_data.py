from sales_analysis.queries import SQLValidator, execute_sql
from sales_analysis.schema import SchemaDiscovery

db = SchemaDiscovery("sqlite:///./sample_data.db")
assert db.discover().count(" rows):") == 3
assert not SQLValidator.validate("DELETE FROM orders")[0]
assert not SQLValidator.validate("SELECT 1; SELECT 2")[0]
_, counts = execute_sql(db.engine, "SELECT COUNT(*) FROM orders")
assert counts == [(1000,)]
query = SQLValidator.enforce_limit("SELECT order_id FROM orders LIMIT 100", 5)
assert len(execute_sql(db.engine, query)[1]) == 5
_, totals = execute_sql(db.engine, "SELECT status, COUNT(*) FROM orders GROUP BY status")
assert len(totals) == 4 and sum(n for _, n in totals) == 1000
print(sorted(totals))
