-- Allow 'monte_carlo' stress test records in validation_runs.run_type
ALTER TABLE public.validation_runs
    DROP CONSTRAINT IF EXISTS validation_runs_run_type_check;

ALTER TABLE public.validation_runs
    ADD CONSTRAINT validation_runs_run_type_check
    CHECK (run_type IN ('backtest', 'walk_forward', 'monte_carlo'));
