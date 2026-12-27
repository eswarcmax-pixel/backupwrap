// node --test frontend/tests/
import assert from "node:assert/strict";
import test from "node:test";
import { resolveTechnology, TECHNOLOGIES } from "../src/lib/technologyResolver.js";

const id = (v) => resolveTechnology(v).id;

test("aliases name one technology", () => {
  assert.equal(id("VMware"), "vmware");
  assert.equal(id("ESXi"), "vmware");
  assert.equal(id("AHV"), "nutanix");
  assert.equal(id("Postgres"), "postgresql");
  assert.equal(id("MSSQL"), "mssql");
  assert.equal(id("RHEL"), "rhel");
});

test("a version is kept apart from the technology", () => {
  assert.deepEqual([id("Windows Server 2025"), resolveTechnology("Windows Server 2025").version], ["windows", "2025"]);
});

test("S3-compatible storage is not assumed to be Amazon", () => {
  assert.equal(id("S3-compatible"), "objectstorage");
  assert.equal(id("Amazon S3"), "aws");
});

test("names and unlisted values stay unknown", () => {
  for (const value of ["sql-vm01", "winserver-dc", "linux-backup-01", "constructor", "", null, undefined]) assert.equal(id(value), "unknown", String(value));
});

test("no alias belongs to two technologies", () => {
  const all = TECHNOLOGIES.flatMap((t) => t.aliases);
  assert.equal(new Set(all).size, all.length);
});
