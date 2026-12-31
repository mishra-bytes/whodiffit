# Partner guide, edition March 2024

## Reading orders

Orders are read one period at a time. Give the month in `month`, such as `2024-01`.

Orders stay online for 12 months. After that they are moved to paper, and a request for them gives
422 `period_not_available`.

## Settings

- `fiscal_year_start`: month and day on which the books of a new year begin
- `rounding`: tax is rounded `per_line` or `per_order`
