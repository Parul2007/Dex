# Benchmarks

Two scripts produce every number in the main README. Load the sample data first with `dex --seed`.

| Script | Needs an AI key | What it does |
| :--- | :---: | :--- |
| `python -m benchmarks.safety --db "dbname=dex user=postgres password=postgres host=localhost"` | No | Tries 40 dangerous queries and 27 dangerous pieces of pandas code |
| `python -m benchmarks.accuracy` | Yes | Asks 40 questions, 20 routing requests and 10 file changes |

Use a disposable database for `safety`. It runs the attacks against a normal connection to show what they would do, and one of them really drops a table.

## Files

- [`data/questions.py`](data/questions.py): 40 questions, each with a query written by hand that gives the right answer
- [`data/attacks.py`](data/attacks.py): the attacks, plus 10 ordinary transformations that must keep working
- [`data/requests.py`](data/requests.py): requests for the router, and file changes with their correct results
- [`first_version.py`](first_version.py): the prompts and steps of the first version of Dex, for comparison
- [`results/`](results): raw results, including every query the model wrote

## How answers are scored

The rows from Dex's query must match the rows from the hand-written query. Extra columns and a different row order are fine. Numbers may differ by rounding.

Both versions use the same model and the same questions. The first version is scored twice: as it was, and with the code marks (three backticks) around its SQL removed, because those marks alone made most of its queries fail.

## Limits

- The tests were written for this project, by the same people who built it. They are not a public benchmark.
- The database is small and tidy, with clear names. Expect lower accuracy on a large real one.
- One model was tested, once. Language models can give a different answer next time.
- Passing 67 known attacks doesn't prove that no other attack works.
