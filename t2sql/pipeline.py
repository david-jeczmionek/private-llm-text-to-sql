"""Question -> SQL -> read-only result -> answer in one to three sentences.

1. The model writes SQLite from the live schema (with business rules in the column comments).
2. The query is validated and run on a locked-down read-only connection.
3. A database error is fed back to the model, which gets up to MAX_SQL_ATTEMPTS tries.
4. The model explains the result. Totals, minimum and maximum are computed in code and given to
   it, and any number in its sentence that is not in the result is flagged.

Prompts are short and stable: on a CPU every prompt token costs time, and an identical prefix
(system prompt + schema) is cached by llama.cpp between questions.
"""

import csv
import io
import re
import time
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

from . import db
from .llm import LLMClient

COMPANY = "Trailhead Outfitters"
MAX_SQL_ATTEMPTS = 3

SQL_SYSTEM = """You write SQLite queries for {company}, a fictional outdoor-gear wholesaler.
Data covers {first} to {last}. This year is {year}; last year is {last_year}.

{schema}
Rules:
- Write one read-only SELECT (or WITH ... SELECT) using only the tables and columns above.
- Use sales_lines for revenue, margin, product, category, customer, region and account manager questions.
  It already has customer_name, country, region, account_manager, product_name and category: no joins needed.
- Keep queries short and without comments.
- Dates are TEXT 'YYYY-MM-DD'. Year: strftime('%Y', order_date) = '{year}'. Month: strftime('%Y-%m', order_date).
  SQLite has no DATE_TRUNC, EXTRACT, YEAR() or ILIKE.
- Compute every number the answer needs (totals, percentages, growth) in SQL.
  Percentage = 100.0 * part / whole. Margin % = 100.0 * SUM(gross_margin) / SUM(revenue).
- Round money with ROUND(x, 2) and give result columns readable names.
- Rankings: ORDER BY ... DESC LIMIT 10 unless the question says otherwise.
{extra_rules}- Reply with only the SQL in a ```sql block.

Examples:
Q: Revenue by year with growth % vs the previous year
```sql
SELECT strftime('%Y', order_date) AS year, ROUND(SUM(revenue), 2) AS revenue_eur,
  ROUND(100.0 * (SUM(revenue) - LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date)))
    / LAG(SUM(revenue)) OVER (ORDER BY strftime('%Y', order_date)), 1) AS growth_pct
FROM sales_lines GROUP BY year ORDER BY year;
```
Q: Top 3 countries by revenue last year
```sql
SELECT country, ROUND(SUM(revenue), 2) AS revenue_eur
FROM sales_lines WHERE strftime('%Y', order_date) = '{last_year}'
GROUP BY country ORDER BY revenue_eur DESC LIMIT 3;
```
Q: Gross margin % by product category this year
```sql
SELECT category, ROUND(100.0 * SUM(gross_margin) / SUM(revenue), 1) AS gross_margin_pct
FROM sales_lines WHERE strftime('%Y', order_date) = '{year}'
GROUP BY category ORDER BY gross_margin_pct DESC;
```
Q: Average satisfaction by ticket category
```sql
SELECT category, ROUND(AVG(csat_score), 2) AS avg_csat, COUNT(*) AS tickets
FROM support_tickets WHERE csat_score IS NOT NULL
GROUP BY category ORDER BY avg_csat DESC;
```"""

ANSWER_SYSTEM = """You are a data analyst at {company}. The user already sees the full result table.
Write ONE to THREE sentences that directly answer the question. No bullet lists, no headings.
- NEVER calculate anything yourself: no sums, totals, differences, averages or percentages.
  Only quote numbers that appear in the result or in the computed facts.
- Do not compare with other years, earlier answers or anything else that is not in the result.
- Write money as EUR with thousands separators, e.g. EUR 1,234,567.
- If the result is empty, say no matching data was found."""

# Each rule targets one failure class found in the v1 error analysis (see README).
RULES_V2 = """- sales_lines has one row per order LINE and only sold orders (no cancelled or returned ones).
  Count orders, order statuses, channels per order and shipping times from the orders table;
  count customers from customers. In sales_lines count orders with COUNT(DISTINCT order_id).
- Durations: julianday(end) - julianday(start) gives days; multiply by 24 for hours. Never subtract date strings.
- Date ranges: order_date BETWEEN 'YYYY-MM-DD' AND 'YYYY-MM-DD'. Quarter: (CAST(strftime('%m', order_date) AS INTEGER) + 2) / 3.
- Only filter by a year or period when the question names one.
"""

ANSWER_SYSTEM_V2 = ANSWER_SYSTEM.replace(
    "\n- If the result is empty, say no matching data was found.", ""
)
NO_DATA = "No matching data was found."
VERSIONS = ("v1", "v2", "v3")
DEFAULT_VERSION = "v2"

# Columns whose total is meaningful (money, counts); summing a percentage or an average is not.
_ADDITIVE = re.compile(
    r"revenue|margin_eur|cost|eur$|count|orders|tickets|quantity|units|customers", re.I
)


def sql_system(version: str = DEFAULT_VERSION) -> str:
    """v1: the initial prompt, before the error analysis. v2: v1 plus RULES_V2. v3: v2 plus the
    views of seed.V3_VIEWS in the schema (orders with every status and days_to_ship, tickets with
    hours_to_resolve); the rules stay, so v3 against v2 measures the views alone."""
    first, last = db.date_range()
    year = int(last[:4])
    return SQL_SYSTEM.format(
        company=COMPANY,
        first=first,
        last=last,
        schema=db.schema_prompt(v3_views=version == "v3"),
        year=year,
        last_year=year - 1,
        extra_rules=RULES_V2 if version in ("v2", "v3") else "",
    )


EMPTY_REPAIR = (
    "That query ran but returned no rows. If a filter value may not match how it is stored "
    "(spelling, case, abbreviation) or a join or condition is too strict, return a corrected query. "
    "If no rows is the right answer, return the same query. Reply with the SQL in a ```sql block."
)


def write_and_run(
    llm: LLMClient,
    question: str,
    history: list[dict] | None = None,
    max_attempts: int = MAX_SQL_ATTEMPTS,
    version: str = DEFAULT_VERSION,
    *,
    system: str | None = None,
    run=None,
    repair_empty: bool = False,
) -> dict:
    """Generates SQL and runs it, retrying with the database error. Never raises on bad SQL.

    history: earlier turns as [{"question": ..., "sql": ...}] so follow-ups ("and in 2025?") work.
    system, run: another prompt and another database (run(sql) -> result, raising db.QueryError);
      the default is the company database and the v1/v2 prompt.
    repair_empty: when the final query runs but returns no rows, ask the model once more. A
      database error cannot flag a query that runs and finds nothing, which is a common symptom of a
      wrong filter value. The repaired query replaces the original only if it runs; the original is
      kept in "before_repair" so both outcomes can be scored.
    """
    run = run or (lambda q: db.run_query(q))
    convo = [{"role": "system", "content": system if system is not None else sql_system(version)}]
    for turn in (history or [])[-3:]:
        convo += [
            {"role": "user", "content": turn["question"]},
            {"role": "assistant", "content": f"```sql\n{turn['sql']}\n```"},
        ]
    convo.append({"role": "user", "content": question})

    attempts, result, sql, reply = [], None, "", None
    for _ in range(max_attempts):
        reply = llm.complete(convo, max_tokens=320)
        sql = extract_sql(reply["text"])
        attempt = _attempt(sql, reply)
        attempts.append(attempt)
        try:
            sql = db.validate(sql)
            attempt["sql"] = sql
            result = run(sql)
            break
        except db.QueryError as e:
            attempt["error"] = str(e)
            convo += [
                {"role": "assistant", "content": reply["text"]},
                {
                    "role": "user",
                    "content": f"That query failed with this SQLite error:\n{e}\n"
                    "Return a corrected query in a ```sql block.",
                },
            ]
    out = {"sql": sql, "result": result, "attempts": attempts}
    if repair_empty and result is not None and _is_empty(result):
        out["before_repair"] = {"sql": sql, "result": result}
        convo += [
            {"role": "assistant", "content": reply["text"]},
            {"role": "user", "content": EMPTY_REPAIR},
        ]
        reply = llm.complete(convo, max_tokens=320)
        repair = _attempt(extract_sql(reply["text"]), reply)
        try:
            repair["sql"] = db.validate(repair["sql"])
            new = run(repair["sql"])
            out.update(sql=repair["sql"], result=new)
        except db.QueryError as e:
            repair["error"] = str(e)
        out["repair"] = repair
    return out


def _attempt(sql: str, reply: dict) -> dict:
    return {
        "sql": sql,
        "error": None,
        "llm_seconds": reply["seconds"],
        "prompt_tokens": reply["prompt_tokens"],
        "completion_tokens": reply["completion_tokens"],
    }


def explain(
    llm: LLMClient, question: str, sql: str, result: dict, version: str = DEFAULT_VERSION
) -> dict:
    """One to three sentences about the result, plus the numbers in them that could not be traced.

    v2 and v3: an empty (or all-NULL) result is answered in code, without the model, and a one-row
    result is shown as "column: value" lines. In v1 the 3B model often read a one-row table such as
    "num_orders / 2598" as empty and replied that no data was found.
    """
    result = db.rounded(result)  # what the model reads and the number check compares against
    if version != "v1" and _is_empty(result):
        return {"answer": NO_DATA, "llm_seconds": 0.0, "unverified": []}
    facts = computed_facts(result, sql)
    one_row = version != "v1" and len(result["rows"]) == 1
    table = _as_lines(result) if one_row else _as_csv(result, limit=40)
    system = ANSWER_SYSTEM if version == "v1" else ANSWER_SYSTEM_V2
    reply = llm.complete(
        [
            {"role": "system", "content": system.format(company=COMPANY)},
            {
                "role": "user",
                "content": f"Question: {question}\n\n"
                f"Result ({len(result['rows'])} rows{', truncated' if result['truncated'] else ''}):\n"
                f"{table}" + (f"\nComputed facts:\n{facts}" if facts else ""),
            },
        ],
        max_tokens=160,
    )
    return {
        "answer": reply["text"].strip(),
        "llm_seconds": reply["seconds"],
        "unverified": unverified_numbers(reply["text"], result, facts, question),
    }


def ask(
    llm: LLMClient, question: str, history: list[dict] | None = None, version: str = DEFAULT_VERSION
) -> dict:
    """Answer one question: write and run SQL, then explain the result in words. The result rows
    are returned unrounded; the explanation is written from the rows rounded as for scoring."""
    started = time.monotonic()
    out = write_and_run(
        llm, question, history, version=version, run=lambda q: db.run_query(q, raw=True)
    )
    if out["result"] is None:
        out.update(
            answer="I couldn't write a working query for that. Try rephrasing the question.",
            unverified=[],
        )
    else:
        out.update(explain(llm, question, out["sql"], out["result"], version))
    out["total_seconds"] = round(time.monotonic() - started, 1)
    return out


def computed_facts(result: dict, sql: str = "") -> str:
    """Totals, minimum and maximum worked out in code, so the model never has to do arithmetic.
    No sums for top-N queries: a sum over a LIMITed subset reads like an overall total."""
    rows, cols = result["rows"], result["columns"]
    subset = result["truncated"] or re.search(r"\bLIMIT\b", sql, re.I) is not None
    if len(rows) < 2:
        return ""
    facts = []
    label = 0 if rows and not isinstance(rows[0][0], (int, float)) else None
    for ci, col in enumerate(cols):
        values = [
            (r[ci], r)
            for r in rows
            if isinstance(r[ci], (int, float)) and not isinstance(r[ci], bool)
        ]
        if ci == label or len(values) < 2:
            continue
        if _ADDITIVE.search(col) and not subset:
            facts.append(
                f"- sum of {col} over the {len(rows)} rows shown (not an overall total): "
                f"{round(sum(v for v, _ in values), 2):,}"
            )
        hi = max(values, key=lambda x: x[0])
        lo = min(values, key=lambda x: x[0])
        name = (lambda r: f" ({r[label]})") if label is not None else (lambda r: "")
        facts.append(
            f"- highest {col}: {hi[0]:,}{name(hi[1])}; lowest {col}: {lo[0]:,}{name(lo[1])}"
        )
    return "\n".join(facts)


_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")
_SCALED = re.compile(
    r"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)\s*(million|mn|billion|bn|thousand|k)\b", re.I
)
_SCALE = {"million": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3, "k": 1e3}


def numbers_in(text: str) -> list[tuple[str, float, float, bool]]:
    """Every number written in a sentence as (text, value, scale, plain), e.g. "EUR 9.2 million"
    -> ("9.2 million", 9.2, 1e6, False) and "2,598 orders" -> ("2,598", 2598.0, 1.0, True)."""
    out = []
    for raw, unit in _SCALED.findall(text):
        value = _to_float(raw)
        if value is not None:
            out.append((f"{raw} {unit}", value, _SCALE[unit.lower()], False))
    for raw in _NUMBER.findall(_SCALED.sub(" ", text)):
        value = _to_float(raw)
        if value is not None:
            out.append((raw, value, 1.0, True))
    return out


def readings(v: float) -> list[float]:
    """Ways a result value may be written: as is, as a percent of a fraction, without its sign
    ("fell by 1.4 %" for -1.43)."""
    return [float(v), float(v) * 100, abs(float(v)), abs(float(v)) * 100]


def written_as(text: str, value: float, scale: float, known: float) -> bool:
    """Is `known` what the sentence shows, at the precision it is written with? "9.2 million"
    is 9,225,600.55; "1,288,656.87" is not 1,287,656.87, and "0.3" is not 0.2.

    The comparison is decimal-exact: `known` (as Python prints it) is rounded to the written
    number of decimals, half up or half to even, and must equal the written digits. `value` is
    the written number as a float, kept for the callers; the digits in `text` decide."""
    digits = text.split()[0].replace(",", "")
    decimals = len(digits.split(".")[1]) if "." in digits else 0
    try:
        shown = Decimal(digits)
        exact = Decimal(repr(float(known))) / Decimal(repr(float(scale)))
    except (InvalidOperation, ValueError):
        return False
    if not exact.is_finite():
        return False
    step = Decimal(1).scaleb(-decimals)
    return any(exact.quantize(step, rounding=r) == shown for r in (ROUND_HALF_UP, ROUND_HALF_EVEN))


def unverified_numbers(answer: str, result: dict, facts: str, question: str) -> list[str]:
    """Figures in the model's sentence that appear neither in the query result nor in the computed
    facts nor in the question. Integers up to 12 and year-like integers are not checked (counts
    like "top 5", months and years), so this catches copying errors, not a wrong query."""
    known: list[float] = []
    for row in result["rows"]:
        for v in row:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                known += readings(v)
            elif isinstance(v, str):
                known += [_to_float(n) for n in _NUMBER.findall(v)]
    known += [_to_float(n) for n in _NUMBER.findall(facts + " " + question)]
    flagged = []
    for text, value, scale, plain in numbers_in(answer):
        if plain and value.is_integer() and (abs(value) <= 12 or 1990 <= value <= 2100):
            continue
        if not any(k is not None and written_as(text, value, scale, k) for k in known):
            flagged.append(text)
    return flagged


def _to_float(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def extract_sql(text: str) -> str:
    """Return the SQL in the first fenced code block of a reply, or the whole reply if unfenced."""
    m = re.search(r"```(?:sql|sqlite)?\s*(.*?)(?:```|$)", text, re.S | re.I)
    return (m.group(1) if m else text).strip()


def _is_empty(result: dict) -> bool:
    return not result["rows"] or all(v is None for row in result["rows"] for v in row)


def _as_lines(result: dict) -> str:
    return (
        "\n".join(f"{c}: {v}" for c, v in zip(result["columns"], result["rows"][0], strict=False))
        + "\n"
    )


def _as_csv(result: dict, limit: int) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(result["columns"])
    w.writerows(result["rows"][:limit])
    if len(result["rows"]) > limit:
        buf.write(f"... ({len(result['rows']) - limit} more rows not shown)\n")
    return buf.getvalue()
