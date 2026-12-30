-- The live progress stream asks once a second, for each open tab, which jobs were created or
-- finished in the last minutes, and the queue page asks for the newest ones. Finished jobs are
-- kept, so without these every such question reads the whole history.
create index jobs_created_idx on jobs (created_at desc);
create index jobs_finished_idx on jobs (finished_at desc) where finished_at is not null;
