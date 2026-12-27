-- Infrastructure operations are their own mode: allowing jobs or configuration does not allow them.
alter table bw.connection add column if not exists allow_infrastructure boolean not null default false;
