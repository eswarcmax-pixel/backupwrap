-- Whether what was read came from one of BackupWrap's simulators or sample data, not a vendor product.
alter table server add column if not exists simulator boolean not null default false;
