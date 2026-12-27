/** Identity and access: people, groups, roles, policies, approvals, service accounts, sessions, reviews. */
import { Check, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { ago, DataCard, Panel, Person } from "../components/blocks";
import { Drawer, Facts, Heading, Section, Tabs, View } from "../components/kit";
import { can } from "../components/shell";
import { Notice, Pill, useUi, when } from "../components/ui";

const SCOPES = { org: "Whole organization", site: "Site", server: "Backup server", workload: "Workload" };
const BASE = { owner: "Organization Owner", admin: "Administrator", member: "Viewer", none: "No base role" };

/** Run a change, report the result, refresh. */
function useAct(reload) {
  const { toast } = useUi();
  return (path, body, method, done) => api(path, body, method)
    .then((reply) => { if (done) toast(done); reload(); return reply; })
    .catch((e) => { toast(e.message, false); reload(); });
}

const Field = ({ label, children }) => <label className="label block">{label}<span className="mt-1 block">{children}</span></label>;
const Choose = ({ value, onChange, options, ...props }) => (
  <select className="input" value={value} onChange={(e) => onChange(e.target.value)} {...props}>
    {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
  </select>
);
const Guard = ({ need, children }) => {
  const me = useOutletContext();
  return need.some((p) => can(me, p)) ? children : <Notice>You do not have permission to see this.</Notice>;
};

/* ---------------- users and groups ---------------- */

function AssignForm({ principalType, principalId, catalog, onAdd }) {
  const [form, setForm] = useState({ role: "backup_operator", scope_type: "org", scope_id: "", expires: "" });
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const scopes = Object.entries(catalog.scopes[form.scope_type] ?? {});
  return (
    <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => {
      e.preventDefault();
      onAdd({ principal_type: principalType, principal_id: principalId, role: form.role, scope_type: form.scope_type, scope_id: form.scope_id,
        expires_at: form.expires ? new Date(`${form.expires}T23:59:59`).toISOString() : null });
    }}>
      <Field label="Role"><Choose value={form.role} onChange={(role) => set({ role })} options={catalog.roles.map((r) => [r.id, r.name])} /></Field>
      <Field label="Applies to"><Choose value={form.scope_type} onChange={(scope_type) => set({ scope_type, scope_id: "" })} options={Object.entries(SCOPES)} /></Field>
      {form.scope_type !== "org" && <Field label={SCOPES[form.scope_type]}><Choose required value={form.scope_id} onChange={(scope_id) => set({ scope_id })} options={[["", "Choose…"], ...scopes]} /></Field>}
      <Field label="Until (optional)"><input type="date" className="input" value={form.expires} onChange={(e) => set({ expires: e.target.value })} /></Field>
      <button className="btn btn-primary">Assign</button>
    </form>
  );
}

function Assignments({ rows, onRemove }) {
  if (!rows.length) return <p className="muted text-[13px]">No role assignments.</p>;
  return (
    <table className="table">
      <thead><tr><th>Role</th><th>Applies to</th><th>Expires</th><th /></tr></thead>
      <tbody>{rows.map((a) => (
        <tr key={a.id}><td>{a.role_name}</td><td>{a.scope_type === "org" ? "Whole organization" : `${SCOPES[a.scope_type]}: ${a.scope_name}`}</td>
          <td>{a.expires_at ? <span className={a.expired ? "text-bad" : ""}>{a.expired ? "Expired " : ""}{when(a.expires_at)}</span> : "Never"}</td>
          <td className="text-right"><button className="btn-icon" aria-label={`Remove ${a.role_name}`} onClick={() => onRemove(a)}><Trash2 className="size-4" /></button></td></tr>
      ))}</tbody>
    </table>
  );
}

function UserDrawer({ member, data, catalog, act, onClose }) {
  const me = useOutletContext();
  const [form, setForm] = useState({ role: member.role, status: member.status, department: member.department, team: member.team, clearance: member.clearance });
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const own = member.email === me.email;
  const manage = can(me, "users.manage") && !own;
  const rows = data.assignments.filter((a) => a.principal_type === "user" && a.principal_id === member.id);
  const groups = data.groups.filter((g) => g.members.includes(member.id));
  return (
    <Drawer title={member.name} subtitle={<><span>{member.email}</span><Pill state={member.status === "active" ? "success" : "disabled"} label={member.status === "active" ? "Active" : "Suspended"} /></>} onClose={onClose}>
      {own && <Notice>You cannot change your own access. Another administrator has to.</Notice>}
      <Section title="Membership">
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); act(`/iam/users/${member.id}`, { ...form, clearance: Number(form.clearance) }, "PUT", "Saved."); }}>
          <Field label="Base role"><Choose disabled={!manage} value={form.role} onChange={(role) => set({ role })} options={Object.entries(BASE)} /></Field>
          <Field label="Status"><Choose disabled={!manage} value={form.status} onChange={(status) => set({ status })} options={[["active", "Active"], ["suspended", "Suspended: ends sessions and queued work"]]} /></Field>
          <Field label="Department"><input disabled={!manage} className="input" maxLength={60} value={form.department} onChange={(e) => set({ department: e.target.value })} /></Field>
          <Field label="Team"><input disabled={!manage} className="input" maxLength={60} value={form.team} onChange={(e) => set({ team: e.target.value })} /></Field>
          <Field label="Clearance (0 to 10)"><input disabled={!manage} className="input" type="number" min={0} max={10} value={form.clearance} onChange={(e) => set({ clearance: e.target.value })} /></Field>
          {manage && <div className="flex items-end justify-end"><button className="btn btn-primary">Save</button></div>}
        </form>
      </Section>
      <Section title="Role assignments">
        <Assignments rows={rows} onRemove={(a) => act(`/iam/assignments/${a.id}`, {}, "DELETE", "Removed.")} />
        {manage && <div className="mt-3"><AssignForm principalType="user" principalId={member.id} catalog={catalog} onAdd={(body) => act("/iam/assignments", body, "POST", "Role assigned.")} /></div>}
      </Section>
      <Section title="Account">
        <Facts items={[["Groups", groups.map((g) => g.name).join(", ") || "None"], ["Two-factor", member.two_factor ? "On" : "Off"],
          ["Last sign-in", member.last_sign_in ? when(member.last_sign_in) : "None recorded"], ["Last activity", member.last_seen ? when(member.last_seen) : "No open session"], ["Member since", when(member.created_at)]]} />
      </Section>
      {can(me, "access.view") && <Section title="Effective access"><Simulator catalog={catalog} memberId={member.id} /></Section>}
    </Drawer>
  );
}

function GroupDrawer({ group, data, catalog, act, onClose }) {
  const rows = data.assignments.filter((a) => a.principal_type === "group" && a.principal_id === group.id);
  const toggle = (id) => act(`/iam/groups/${group.id}/members`, { members: group.members.includes(id) ? group.members.filter((m) => m !== id) : [...group.members, id] }, "PUT");
  return (
    <Drawer title={group.name} subtitle={group.description} onClose={onClose}>
      <Section title="Roles of this group">
        <Assignments rows={rows} onRemove={(a) => act(`/iam/assignments/${a.id}`, {}, "DELETE", "Removed.")} />
        <div className="mt-3"><AssignForm principalType="group" principalId={group.id} catalog={catalog} onAdd={(body) => act("/iam/assignments", body, "POST", "Role assigned.")} /></div>
      </Section>
      <Section title="Members">
        {data.members.map((m) => <label key={m.id} className="flex items-center gap-2 py-1 text-[13px]"><input type="checkbox" checked={group.members.includes(m.id)} onChange={() => toggle(m.id)} />{m.name} <span className="muted">{m.email}</span></label>)}
      </Section>
      <button className="btn btn-danger" onClick={() => act(`/iam/groups/${group.id}`, {}, "DELETE", "Group deleted.").then(onClose)}><Trash2 className="size-4" />Delete group</button>
    </Drawer>
  );
}

function People({ catalog }) {
  const me = useOutletContext();
  const resource = useResource("/iam/users");
  const act = useAct(resource.reload);
  const { toast } = useUi();
  const [tab, setTab] = useState("users");
  const [open, setOpen] = useState();
  const [query, setQuery] = useState("");
  const [link, setLink] = useState("");
  const manage = can(me, "users.manage");
  return (
    <View resource={resource}>{(data) => {
      const shown = data.members.filter((m) => `${m.name} ${m.email}`.toLowerCase().includes(query.toLowerCase()));
      const member = data.members.find((m) => m.id === open);
      const group = data.groups.find((g) => g.id === open);
      const count = (p, id) => data.assignments.filter((a) => a.principal_type === p && a.principal_id === id && !a.expired).length;
      return (
        <div className="space-y-4">
          <Tabs value={tab} onChange={setTab} tabs={[["users", "Users", data.members.length], ["groups", "Groups", data.groups.length], ["invitations", "Invitations", data.invitations.length]]} />
          {tab === "users" && (
            <DataCard title="Users" search={query} onSearch={setQuery} columns={["Person", "Base role", "Extra roles", "Status", "Two-factor", "Last sign-in"]} empty="No users."
              rows={shown.map((m) => (
                <tr key={m.id} className="cursor-pointer" onClick={() => setOpen(m.id)}>
                  <td><button className="cursor-pointer text-left"><Person name={m.name} detail={m.email} /></button></td><td>{BASE[m.role]}</td><td className="tabular-nums">{count("user", m.id)}</td>
                  <td><Pill state={m.status === "active" ? "success" : "disabled"} label={m.status === "active" ? "Active" : "Suspended"} /></td>
                  <td>{m.two_factor ? "On" : "Off"}</td><td className="muted">{m.last_sign_in ? ago(m.last_sign_in) : "None recorded"}</td>
                </tr>
              ))} />
          )}
          {tab === "groups" && (
            <>
              {manage && (
                <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; act("/iam/groups", { name: f.elements.group.value }, "POST", "Group created.").then(() => f.reset()); }}>
                  <Field label="New group"><input name="group" className="input" required maxLength={60} placeholder="Night shift" /></Field>
                  <button className="btn btn-primary"><Plus className="size-4" />Create</button>
                </form>
              )}
              <DataCard title="Groups" columns={["Group", "Members", "Roles", ""]} empty="No groups yet."
                rows={data.groups.map((g) => <tr key={g.id}><td className="font-medium">{g.name}</td><td className="tabular-nums">{g.members.length}</td><td className="tabular-nums">{count("group", g.id)}</td>
                  <td className="text-right">{manage && <button className="btn btn-sm" onClick={() => setOpen(g.id)}>Manage</button>}</td></tr>)} />
            </>
          )}
          {tab === "invitations" && (
            <>
              {manage && (
                <Panel title="Invite someone" hint="Creates a one-time link you send them. It expires in 7 days.">
                  <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => {
                    e.preventDefault();
                    const f = e.currentTarget;
                    api("/team/invitations", { email: f.elements.email.value, role: f.elements.role.value }).then((r) => { setLink(r.link); f.reset(); resource.reload(); }).catch((x) => toast(x.message, false));
                  }}>
                    <Field label="Email"><input name="email" type="email" required className="input" /></Field>
                    <Field label="Base role"><select name="role" className="input"><option value="member">{BASE.member}</option><option value="admin">{BASE.admin}</option><option value="none">No base role (assign scoped roles after they join)</option></select></Field>
                    <button className="btn btn-primary">Create invitation link</button>
                  </form>
                  {link && <code className="mt-3 block rounded-md border border-line bg-raised p-3 text-xs break-all select-all">{link}</code>}
                </Panel>
              )}
              <DataCard title="Open invitations" columns={["Email", "Base role", "Expires", ""]} empty="None."
                rows={data.invitations.map((i) => <tr key={i.id}><td>{i.email}</td><td>{BASE[i.role]}</td><td className={i.expired ? "text-bad" : "muted"}>{i.expired ? "Expired" : when(i.expires_at)}</td>
                  <td className="text-right">{manage && <button className="btn btn-sm" onClick={() => act(`/iam/invitations/${i.id}`, {}, "DELETE", "Cancelled.")}>Cancel</button>}</td></tr>)} />
            </>
          )}
          {member && <UserDrawer key={member.id} member={member} data={data} catalog={catalog} act={act} onClose={() => setOpen()} />}
          {group && manage && <GroupDrawer group={group} data={data} catalog={catalog} act={act} onClose={() => setOpen()} />}
        </div>
      );
    }}</View>
  );
}

export function Users() {
  const catalog = useResource("/iam/catalog");
  return (
    <Guard need={["users.manage", "access.view"]}>
      <div className="space-y-4">
        <Heading title="Users & Groups" note="Who belongs to the organization and which roles they hold, where." />
        <View resource={catalog}>{(c) => <People catalog={c} />}</View>
      </div>
    </Guard>
  );
}

/* ---------------- roles and permissions ---------------- */

export function Roles() {
  const me = useOutletContext();
  const resource = useResource("/iam/catalog");
  const act = useAct(resource.reload);
  const [adding, setAdding] = useState(false);
  const [chosen, setChosen] = useState([]);
  return (
    <Guard need={["users.manage", "access.view"]}>
      <View resource={resource}>{(c) => (
        <>
          <Heading title="Roles & Permissions" note="A role is a set of permissions. It does nothing until assigned to a person, group or service account.">
            {can(me, "roles.manage") && <button className="btn btn-primary" onClick={() => { setChosen([]); setAdding(true); }}><Plus className="size-4" />New role</button>}
          </Heading>
          <DataCard title="Roles" columns={["Role", "Description", "Permissions", ""]} empty="No roles."
            rows={c.roles.map((r) => <tr key={r.id}><td className="font-medium whitespace-nowrap">{r.name}{!r.builtin && <span className="muted ml-2 text-xs">custom</span>}</td><td className="muted">{r.description}</td><td className="tabular-nums">{r.permissions.length}</td>
              <td className="text-right">{!r.builtin && can(me, "roles.manage") && <button className="btn-icon" aria-label={`Delete ${r.name}`} onClick={() => act(`/iam/roles/${r.id}`, {}, "DELETE", "Role deleted.")}><Trash2 className="size-4" /></button>}</td></tr>)} />
          <Panel title="Permission matrix" flush>
            <div className="max-h-[70vh] overflow-auto">
              <table className="table">
                <thead className="sticky top-0 z-10"><tr><th>Permission</th>{c.roles.map((r) => <th key={r.id} className="!px-1 align-bottom"><span className="inline-block rotate-180 [writing-mode:vertical-rl]">{r.name}</span></th>)}</tr></thead>
                <tbody>
                  {c.modules.flatMap((m) => [
                    <tr key={m.name}><td colSpan={c.roles.length + 1} className="label bg-raised uppercase">{m.name}</td></tr>,
                    ...m.permissions.map((p) => <tr key={p.key}><td className="whitespace-nowrap" title={p.key}>{p.text}</td>
                      {c.roles.map((r) => <td key={r.id} className="!px-1 text-center">{r.permissions.includes(p.key) ? <Check className="mx-auto size-4 text-ok" aria-label={`${r.name} has it`} /> : <span className="muted" aria-label="No">·</span>}</td>)}</tr>),
                  ])}
                </tbody>
              </table>
            </div>
          </Panel>
          <Panel title="Reserved permissions" hint="BackupWrap has no operation behind these, so no built-in role grants them and none can be put in a custom role.">
            <ul className="grid gap-1 text-[13px] sm:grid-cols-2">{c.reserved.map((p) => <li key={p.key}>{p.text} <code className="muted text-xs">{p.key}</code></li>)}</ul>
          </Panel>
          {adding && (
            <Drawer title="New role" subtitle="Only permissions you hold yourself can be included." onClose={() => setAdding(false)}>
              <form className="space-y-4" onSubmit={(e) => {
                e.preventDefault();
                const f = e.currentTarget;
                act("/iam/roles", { name: f.elements.role.value, description: f.elements.about.value, permissions: chosen }, "POST", "Role created.").then((r) => r && setAdding(false));
              }}>
                <Field label="Name"><input name="role" required maxLength={60} className="input" /></Field>
                <Field label="Description"><input name="about" maxLength={200} className="input" /></Field>
                {c.modules.map((m) => (
                  <fieldset key={m.name}><legend className="label mb-1 uppercase">{m.name}</legend>
                    {m.permissions.map((p) => <label key={p.key} className={`flex items-center gap-2 py-0.5 text-[13px] ${c.mine.includes(p.key) ? "" : "opacity-50"}`}>
                      <input type="checkbox" disabled={!c.mine.includes(p.key)} checked={chosen.includes(p.key)} onChange={(e) => setChosen(e.target.checked ? [...chosen, p.key] : chosen.filter((x) => x !== p.key))} />{p.text}</label>)}
                  </fieldset>
                ))}
                <button className="btn btn-primary" disabled={!chosen.length}>Create role</button>
              </form>
            </Drawer>
          )}
        </>
      )}</View>
    </Guard>
  );
}

/* ---------------- policies ---------------- */

function Simulator({ catalog, memberId }) {
  const users = useResource("/iam/users");
  const [form, setForm] = useState({ principal_id: memberId ?? "", permission: "jobs.start", resource_type: "org", resource_id: "", mfa: true, network: "" });
  const [result, setResult] = useState();
  const set = (patch) => { setForm((f) => ({ ...f, ...patch })); setResult(); };
  const permissions = [...catalog.modules.flatMap((m) => m.permissions), ...catalog.reserved].map((p) => [p.key, p.key]);
  return (
    <div className="space-y-3">
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); api("/iam/simulate", form).then(setResult).catch((x) => setResult({ allowed: false, reason: x.message, matched: [], granted_by: [] })); }}>
        {!memberId && <Field label="Person"><Choose required value={form.principal_id} onChange={(principal_id) => set({ principal_id })} options={[["", "Choose…"], ...(users.data?.members ?? []).map((m) => [m.id, m.email])]} /></Field>}
        <Field label="Permission"><Choose value={form.permission} onChange={(permission) => set({ permission })} options={permissions} /></Field>
        <Field label="On"><Choose value={form.resource_type} onChange={(resource_type) => set({ resource_type, resource_id: "" })} options={[["org", "Whole organization"], ["server", "A backup server"], ["workload", "A workload"]]} /></Field>
        {form.resource_type !== "org" && <Field label="Resource"><Choose required value={form.resource_id} onChange={(resource_id) => set({ resource_id })} options={[["", "Choose…"], ...Object.entries(catalog.scopes[form.resource_type])]} /></Field>}
        <label className="flex items-center gap-2 pb-2 text-[13px]"><input type="checkbox" checked={form.mfa} onChange={(e) => set({ mfa: e.target.checked })} />Signed in with two-factor</label>
        <Field label="From address (optional)"><input className="input" value={form.network} onChange={(e) => set({ network: e.target.value })} placeholder="10.0.0.5" /></Field>
        <button className="btn">Check</button>
      </form>
      {result && (
        <div className="rounded-md border border-line bg-raised p-3 text-[13px]" role="status">
          <Pill state={result.allowed ? "success" : "failed"} label={result.allowed ? (result.approvals ? "Allowed after approval" : "Allowed") : "Denied"} />
          <p className="mt-2">{result.reason}</p>
          {result.granted_by.map((g, i) => <p key={i} className="muted text-xs">Granted by {g.role} ({g.scope}, {g.via})</p>)}
          {result.matched.map((m) => <p key={m.id} className="muted text-xs">Policy “{m.name}” ({m.effect.replace("_", " ")})</p>)}
        </div>
      )}
    </div>
  );
}

const EFFECT = { deny: "Deny", allow: "Allow only when", require_approval: "Require approval" };
const OPERATOR = { eq: "equals", neq: "does not equal", in: "is one of", not_in: "is none of", contains: "contains", lte: "is at most", gte: "is at least", within: "is within hours", in_network: "is in network" };
const text = (c) => `${c.attribute} ${OPERATOR[c.op]} ${c.op === "within" ? `${c.value.window} ${c.value.tz}` : Array.isArray(c.value) ? c.value.join(", ") : c.value}`;

/** One condition as typed, turned into what the server validates. */
function parse({ attribute, op, value }) {
  if (["in", "not_in", "in_network"].includes(op)) return { attribute, op, value: value.split(",").map((v) => v.trim()).filter(Boolean) };
  if (op === "within") return { attribute, op, value: { window: value.trim(), tz: Intl.DateTimeFormat().resolvedOptions().timeZone } };
  if (["lte", "gte"].includes(op)) return { attribute, op, value: Number(value) };
  return { attribute, op, value: value === "true" ? true : value === "false" ? false : value };
}

function PolicyForm({ policy, catalog, groups, onDone, act }) {
  const d = policy?.document;
  const [name, setName] = useState(policy?.name ?? "");
  const [effect, setEffect] = useState(d?.effect ?? "deny");
  const [description, setDescription] = useState(d?.description ?? "");
  const [permissions, setPermissions] = useState(d?.permissions ?? []);
  const [roles, setRoles] = useState(d?.principals.roles ?? []);
  const [members, setGroups] = useState(d?.principals.groups ?? []);
  const [conditions, setConditions] = useState((d?.conditions ?? []).map((c) => ({ ...c, value: c.op === "within" ? c.value.window : Array.isArray(c.value) ? c.value.join(", ") : String(c.value) })));
  const [approvals, setApprovals] = useState(d?.approvals ?? 1);
  const flip = (list, set, key) => set(list.includes(key) ? list.filter((x) => x !== key) : [...list, key]);
  const change = (i, patch) => setConditions(conditions.map((c, n) => (n === i ? { ...c, ...patch } : c)));
  const save = (e) => {
    e.preventDefault();
    const document = { effect, description, permissions, principals: { roles, groups: members, users: d?.principals.users ?? [] }, conditions: conditions.map(parse), approvals: Number(approvals) };
    act(policy ? `/iam/policies/${policy.id}` : "/iam/policies", policy ? { name, document, version: policy.version } : { name, document }, policy ? "PUT" : "POST", "Saved as a draft. Activate it to enforce it.").then((r) => r && onDone());
  };
  const modules = [...new Set(catalog.modules.flatMap((m) => m.permissions.map((p) => p.key.split(".")[0])))];
  return (
    <form onSubmit={save} className="space-y-4">
      <Field label="Name"><input className="input" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Description"><input className="input" maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      <Field label="Effect"><Choose value={effect} onChange={setEffect} options={Object.entries(EFFECT)} /></Field>
      <p className="muted text-xs">Policies only restrict. Access always starts from a role; a policy can take it away, limit when it applies, or ask for approval. Deny wins.</p>
      {effect === "require_approval" && <Field label="Approvals needed"><Choose value={approvals} onChange={setApprovals} options={[[1, "One approver"], [2, "Two approvers"]]} /></Field>}
      <fieldset><legend className="label mb-1">Permissions</legend>
        <div className="max-h-56 space-y-2 overflow-y-auto rounded-md border border-line-strong p-3">
          {modules.map((m) => (
            <div key={m} className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <label className="flex w-40 items-center gap-2 text-[13px] font-medium"><input type="checkbox" checked={permissions.includes(`${m}.*`)} onChange={() => flip(permissions, setPermissions, `${m}.*`)} />all {m.replace("_", " ")}</label>
              {catalog.modules.flatMap((x) => x.permissions).filter((p) => p.key.startsWith(`${m}.`)).map((p) => <label key={p.key} className="flex items-center gap-1.5 text-xs"><input type="checkbox" disabled={permissions.includes(`${m}.*`)} checked={permissions.includes(p.key)} onChange={() => flip(permissions, setPermissions, p.key)} />{p.key.split(".")[1]}</label>)}
            </div>
          ))}
        </div>
      </fieldset>
      <fieldset><legend className="label mb-1">Applies to (nothing ticked means everyone)</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
          {catalog.roles.map((r) => <label key={r.id} className="flex items-center gap-1.5"><input type="checkbox" checked={roles.includes(r.id)} onChange={() => flip(roles, setRoles, r.id)} />{r.name}</label>)}
          {groups.map((g) => <label key={g.id} className="flex items-center gap-1.5"><input type="checkbox" checked={members.includes(g.id)} onChange={() => flip(members, setGroups, g.id)} />group {g.name}</label>)}
        </div>
      </fieldset>
      <fieldset className="space-y-2"><legend className="label mb-1">Conditions (all must be true)</legend>
        {conditions.map((c, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <div className="w-52"><Choose aria-label="Attribute" value={c.attribute} onChange={(attribute) => change(i, { attribute })} options={catalog.attributes.map((a) => [a, a])} /></div>
            <div className="w-40"><Choose aria-label="Operator" value={c.op} onChange={(op) => change(i, { op })} options={catalog.operators.map((o) => [o, OPERATOR[o]])} /></div>
            <input aria-label="Value" className="input min-w-32 flex-1" required value={c.value} onChange={(e) => change(i, { value: e.target.value })} placeholder={c.op === "within" ? "22:00-06:00" : c.op === "in_network" ? "10.0.0.0/8" : "production"} />
            <button type="button" className="btn-icon" aria-label="Remove condition" onClick={() => setConditions(conditions.filter((_, n) => n !== i))}><X className="size-4" /></button>
          </div>
        ))}
        <button type="button" className="btn btn-sm" onClick={() => setConditions([...conditions, { attribute: "resource.environment", op: "eq", value: "" }])}><Plus className="size-3" />Add condition</button>
      </fieldset>
      <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onDone}>Cancel</button><button className="btn btn-primary" disabled={!permissions.length}>Save draft</button></div>
    </form>
  );
}

function ResourceAttributes({ catalog, act }) {
  const [form, setForm] = useState({ resource_type: "server", resource_id: "", environment: "", tags: "" });
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  return (
    <Panel title="Resource attributes" hint="Label servers and workloads so conditions can refer to them. Saving replaces the resource's labels.">
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); act("/iam/resource-attributes", { ...form, tags: form.tags.split(",") }, "PUT", "Saved."); }}>
        <Field label="Kind"><Choose value={form.resource_type} onChange={(resource_type) => set({ resource_type, resource_id: "" })} options={[["server", "Backup server"], ["workload", "Workload"]]} /></Field>
        <Field label="Resource"><Choose required value={form.resource_id} onChange={(resource_id) => set({ resource_id })} options={[["", "Choose…"], ...Object.entries(catalog.scopes[form.resource_type])]} /></Field>
        <Field label="Environment"><input className="input" maxLength={40} value={form.environment} onChange={(e) => set({ environment: e.target.value })} placeholder="production" /></Field>
        <Field label="Tags (comma separated)"><input className="input" value={form.tags} onChange={(e) => set({ tags: e.target.value })} /></Field>
        <button className="btn">Save labels</button>
      </form>
    </Panel>
  );
}

export function Policies() {
  const me = useOutletContext();
  const resource = useResource("/iam/policies");
  const catalog = useResource("/iam/catalog");
  const users = useResource("/iam/users");
  const act = useAct(resource.reload);
  const [editing, setEditing] = useState();
  const manage = can(me, "access.manage");
  return (
    <Guard need={["access.view"]}>
      <View resource={resource}>{({ policies }) => (
        <>
          <Heading title="Access Policies" note="Conditions that restrict what roles allow.">
            {manage && catalog.data && <button className="btn btn-primary" onClick={() => setEditing({})}><Plus className="size-4" />New policy</button>}
          </Heading>
          {!policies.length && <p className="muted">No policies. Roles alone decide access.</p>}
          {policies.map((p) => (
            <Panel key={p.id} title={p.name} hint={p.document.description}
              aside={<Pill state={p.status === "active" ? "success" : p.status === "draft" ? "warning" : "disabled"} label={`${p.status} · v${p.version}`} />}>
              <p className="text-[13px]"><strong>{EFFECT[p.document.effect]}</strong> {p.document.permissions.join(", ")}{p.document.conditions.length > 0 && <> when {p.document.conditions.map(text).join(" and ")}</>}</p>
              {p.warnings.map((w) => <div key={w} className="mt-2"><Notice>{w}</Notice></div>)}
              <details className="muted mt-2 text-xs"><summary className="cursor-pointer">History</summary>
                {p.history.map((h) => <p key={h.version}>v{h.version} written by {h.author}, {when(h.at)}{h.activated_by && `; activated by ${h.activated_by}, ${when(h.activated_at)}`}</p>)}</details>
              <div className="mt-3 flex flex-wrap gap-2">
                {can(me, "access.activate") && <button className={`btn btn-sm ${p.status === "active" ? "" : "btn-primary"}`} onClick={() => act(`/iam/policies/${p.id}/status`, { status: p.status === "active" ? "disabled" : "active", version: p.version }, "POST")}>{p.status === "active" ? "Disable" : "Activate"}</button>}
                {manage && p.status !== "active" && <><button className="btn btn-sm" onClick={() => setEditing(p)}>Edit</button><button className="btn btn-sm btn-danger" onClick={() => act(`/iam/policies/${p.id}`, {}, "DELETE", "Policy deleted.")}>Delete</button></>}
              </div>
            </Panel>
          ))}
          {catalog.data && <Panel title="Decision simulator" hint="Shows what would be decided. It changes nothing."><Simulator catalog={catalog.data} /></Panel>}
          {manage && catalog.data && <ResourceAttributes catalog={catalog.data} act={act} />}
          {editing && catalog.data && (
            <Drawer title={editing.id ? "Edit policy" : "New policy"} onClose={() => setEditing()}>
              <PolicyForm policy={editing.id ? editing : null} catalog={catalog.data} groups={users.data?.groups ?? []} act={act} onDone={() => setEditing()} />
            </Drawer>
          )}
        </>
      )}</View>
    </Guard>
  );
}

/* ---------------- approvals ---------------- */

const APPROVAL = { pending: ["warning", "Pending"], approved: ["running", "Approved"], executed: ["success", "Approved and run"], rejected: ["failed", "Rejected"], failed: ["failed", "Approved, not run"], cancelled: ["disabled", "Cancelled"], expired: ["disabled", "Expired"] };

export function Approvals() {
  const resource = useResource("/approvals", 10);
  const act = useAct(resource.reload);
  return (
    <View resource={resource}>{({ approvals, can_decide }) => (
      <>
        <Heading title="Approval Requests" note="Operations a policy holds until someone else agrees. A request runs exactly what it shows, once." />
        {!approvals.length && <p className="muted">No requests.</p>}
        {approvals.map((a) => (
          <Panel key={a.id} title={a.summary} hint={`Asked by ${a.requester}, ${when(a.created_at)}. Expires ${when(a.expires_at)}.`} aside={<Pill state={APPROVAL[a.status][0]} label={APPROVAL[a.status][1]} />}>
            <Facts items={[["Justification", a.justification || "Not given yet"], ["Change ticket", a.ticket], ["Approvals needed", a.steps], ["Outcome", a.result]]} />
            {a.decisions.map((d) => <p key={d.approver} className="mt-1 text-[13px]">{d.approved ? "Approved" : "Rejected"} by {d.approver}, {when(d.at)}{d.comment && `: ${d.comment}`}</p>)}
            {a.status === "pending" && a.mine && !a.decisions.length && (
              <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget.elements; act(`/approvals/${a.id}`, { justification: f.why.value, ticket: f.ticket.value }, "PUT", "Saved."); }}>
                <div className="min-w-64 flex-1"><Field label="Why is this needed?"><input name="why" className="input" required minLength={5} maxLength={1000} defaultValue={a.justification} /></Field></div>
                <Field label="Change ticket"><input name="ticket" className="input" maxLength={80} defaultValue={a.ticket} /></Field>
                <button className="btn">Save</button>
                <button type="button" className="btn btn-danger" onClick={() => act(`/approvals/${a.id}/cancel`, {}, "POST", "Cancelled.")}>Withdraw</button>
              </form>
            )}
            {a.status === "pending" && !a.mine && can_decide && (
              <div className="mt-3 flex gap-2">
                <button className="btn btn-primary" disabled={!a.justification} onClick={() => act(`/approvals/${a.id}/decide`, { approve: true }, "POST")}><Check className="size-4" />Approve</button>
                <button className="btn btn-danger" onClick={() => act(`/approvals/${a.id}/decide`, { approve: false }, "POST", "Rejected.")}><X className="size-4" />Reject</button>
              </div>
            )}
          </Panel>
        ))}
      </>
    )}</View>
  );
}

/* ---------------- service accounts ---------------- */

export function Services() {
  const resource = useResource("/iam/service-accounts");
  const catalog = useResource("/iam/catalog");
  const act = useAct(resource.reload);
  const [token, setToken] = useState("");
  const [open, setOpen] = useState();
  return (
    <Guard need={["service_accounts.manage"]}>
      <View resource={resource}>{({ accounts }) => {
        const account = accounts.find((a) => a.id === open);
        return (
          <>
            <Heading title="Service Accounts" note="Credentials for programs. They hold only the roles assigned to them." />
            <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; act("/iam/service-accounts", { name: f.elements.account.value, days: Number(f.elements.days.value) }, "POST").then((r) => { if (r) { setToken(r.token); f.reset(); } }); }}>
              <Field label="Name"><input name="account" className="input" required maxLength={60} placeholder="reporting-export" /></Field>
              <Field label="Valid for (days)"><input name="days" type="number" min={1} max={365} defaultValue={90} className="input" /></Field>
              <button className="btn btn-primary"><Plus className="size-4" />Create</button>
            </form>
            {token && <Panel title="Copy this secret now" hint="It is shown once and only its hash is stored." aside={<button className="btn btn-sm" onClick={() => setToken("")}>Done</button>}>
              <code className="block rounded-md border border-line bg-raised p-3 text-xs break-all select-all">{token}</code>
              <p className="muted mt-2 text-xs">Send it as <code>Authorization: Bearer …</code> to the BackupWrap API.</p></Panel>}
            <DataCard title="Accounts" columns={["Name", "Roles", "Status", "Expires", "Last used", ""]} empty="No service accounts."
              rows={accounts.map((a) => {
                const expired = a.expires_at && new Date(a.expires_at) < new Date();
                return <tr key={a.id}><td className="font-medium">{a.name}</td><td>{a.assignments.map((x) => `${x.role_name} (${x.scope_name})`).join(", ") || "None: it can do nothing"}</td>
                  <td><Pill state={a.revoked_at || expired ? "disabled" : "success"} label={a.revoked_at ? "Revoked" : expired ? "Expired" : "Active"} /></td>
                  <td className="muted">{a.expires_at ? when(a.expires_at) : "—"}</td><td className="muted">{a.last_used ? `${ago(a.last_used)} from ${a.last_ip}` : "Never"}</td>
                  <td className="text-right whitespace-nowrap"><button className="btn btn-sm" onClick={() => setOpen(a.id)}>Roles</button>{" "}
                    <button className="btn btn-sm" onClick={() => act(`/iam/service-accounts/${a.id}/rotate`, { name: a.name }, "POST").then((r) => r && setToken(r.token))}>Rotate</button>{" "}
                    {!a.revoked_at && <button className="btn btn-sm btn-danger" onClick={() => act(`/iam/service-accounts/${a.id}`, {}, "DELETE", "Revoked.")}>Revoke</button>}</td></tr>;
              })} />
            {account && catalog.data && (
              <Drawer title={account.name} subtitle="Roles of this service account" onClose={() => setOpen()}>
                <Assignments rows={account.assignments} onRemove={(a) => act(`/iam/assignments/${a.id}`, {}, "DELETE", "Removed.")} />
                <AssignForm principalType="service" principalId={account.id} catalog={catalog.data} onAdd={(body) => act("/iam/assignments", body, "POST", "Role assigned.")} />
              </Drawer>
            )}
          </>
        );
      }}</View>
    </Guard>
  );
}

/* ---------------- sessions ---------------- */

export function SessionTable({ rows, onEnd }) {
  return (
    <table className="table">
      <thead><tr><th>Person</th><th>Signed in</th><th>Last active</th><th>Address</th><th>Browser</th><th>Two-factor</th><th /></tr></thead>
      <tbody>{rows.map((s) => (
        <tr key={s.id}><td>{s.email}</td><td className="muted whitespace-nowrap">{when(s.created_at)}</td><td className="muted">{ago(s.last_seen)}</td><td>{s.ip || "—"}</td>
          <td className="muted max-w-56 truncate" title={s.agent}>{s.agent || "—"}</td><td>{s.mfa ? "Yes" : "No"}</td>
          <td className="text-right">{s.current ? <span className="muted text-xs">This session</span> : <button className="btn btn-sm" onClick={() => onEnd(s)}>End</button>}</td></tr>
      ))}</tbody>
    </table>
  );
}

export function Sessions() {
  const resource = useResource("/iam/sessions", 30);
  const act = useAct(resource.reload);
  return (
    <Guard need={["sessions.manage"]}>
      <View resource={resource}>{({ sessions }) => (
        <>
          <Heading title="Active Sessions" note="Everyone signed in to this organization now." />
          <Panel title="Sessions" flush><div className="overflow-x-auto"><SessionTable rows={sessions} onEnd={(s) => act(`/iam/sessions/${s.id}`, {}, "DELETE", "Session ended.")} /></div></Panel>
        </>
      )}</View>
    </Guard>
  );
}

/* ---------------- access reviews ---------------- */

export function Reviews() {
  const me = useOutletContext();
  const resource = useResource("/iam/reviews");
  const act = useAct(resource.reload);
  const manage = can(me, "access.manage");
  return (
    <Guard need={["access.view"]}>
      <View resource={resource}>{({ reviews }) => (
        <>
          <Heading title="Access Reviews" note="A list of who holds what, to confirm or remove line by line.">
            {manage && <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; act("/iam/reviews", { name: f.elements.review.value }, "POST", "Review started.").then(() => f.reset()); }}>
              <input name="review" className="input" required maxLength={80} placeholder="Q1 review" aria-label="Review name" /><button className="btn btn-primary">Start review</button></form>}
          </Heading>
          {!reviews.length && <p className="muted">No reviews yet.</p>}
          {reviews.map((r) => {
            const open = r.items.filter((i) => !i.decision).length;
            return (
              <Panel key={r.id} title={r.name} hint={`Started by ${r.created_by}, ${when(r.created_at)}`} flush
                aside={r.completed_at ? <Pill state="success" label={`Completed ${when(r.completed_at)}`} /> : manage && <button className="btn btn-sm" disabled={open > 0} onClick={() => act(`/iam/reviews/${r.id}/complete`, {}, "POST", "Review completed.")}>Complete ({open} open)</button>}>
                <div className="overflow-x-auto"><table className="table">
                  <thead><tr><th>Holder</th><th>Access</th><th>Decision</th></tr></thead>
                  <tbody>{r.items.map((i) => <tr key={i.id}><td>{i.principal}</td><td>{i.detail}</td>
                    <td>{i.decision ? <span className="muted text-xs">{i.decision === "keep" ? "Kept" : "Removed"} by {i.decided_by}</span> : manage && !r.completed_at && <span className="flex gap-2">
                      <button className="btn btn-sm" onClick={() => act(`/iam/reviews/${r.id}/items/${i.id}`, { keep: true }, "POST")}>Keep</button>
                      <button className="btn btn-sm btn-danger" onClick={() => act(`/iam/reviews/${r.id}/items/${i.id}`, { keep: false }, "POST", "Removed.")}>Remove</button></span>}</td></tr>)}</tbody>
                </table></div>
              </Panel>
            );
          })}
        </>
      )}</View>
    </Guard>
  );
}

/* ---------------- authentication settings and my access ---------------- */

export function MyAccess() {
  const resource = useResource("/iam/me");
  const act = useAct(resource.reload);
  return (
    <View resource={resource}>{({ assignments, sessions }) => (
      <>
        <Panel title="My access" hint="Why you can do what you can" flush>
          <table className="table"><thead><tr><th>Role</th><th>Applies to</th><th>Through</th><th>Expires</th></tr></thead>
            <tbody>{assignments.map((a, i) => <tr key={i}><td>{a.role}</td><td>{a.scope === "org" ? "Whole organization" : `${SCOPES[a.scope]}: ${a.scope_name}`}</td><td>{a.via}</td><td>{a.expires_at ? when(a.expires_at) : "Never"}</td></tr>)}</tbody></table>
        </Panel>
        <Panel title="My sessions" flush><div className="overflow-x-auto"><SessionTable rows={sessions} onEnd={(s) => act(`/iam/me/sessions/${s.id}`, {}, "DELETE", "Session ended.")} /></div></Panel>
      </>
    )}</View>
  );
}

export function SecuritySettings() {
  const resource = useResource("/iam/settings");
  const act = useAct(resource.reload);
  return (
    <Guard need={["settings.manage"]}>
      <View resource={resource}>{(s) => (
        <>
          <Heading title="Authentication" note="Sign-in requirements for this organization." />
          <Panel title="Sign-in" hint="Local accounts with optional authenticator codes. Single sign-on (OpenID Connect) is set up on the server; see SSO.md. SAML is not available.">
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget.elements; act("/iam/settings", { require_mfa: f.mfa.checked, session_hours: Number(f.hours.value) }, "PUT", "Saved."); }}>
              <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" name="mfa" defaultChecked={s.require_mfa} />Require two-factor sign-in for everyone</label>
              <Field label="End sessions after (hours, at most 168)"><input name="hours" type="number" min={1} max={168} defaultValue={s.session_hours} className="input !w-32" /></Field>
              <button className="btn btn-primary">Save</button>
            </form>
          </Panel>
        </>
      )}</View>
    </Guard>
  );
}
