import { useState } from "react";
import { api } from "../api";
import { Section } from "../components/kit";
import { Notice, useUi, when } from "../components/ui";

const size = (bytes) => (bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`);

/** Commvault: look through a subclient's backups and restore chosen items into a new folder on the same client. */
export function CommvaultFiles({ agent_id, component_id }) {
  const { toast, confirm } = useUi();
  const [folder, setFolder] = useState(null);
  const [trail, setTrail] = useState([]);
  const [chosen, setChosen] = useState([]);
  const [destination, setDestination] = useState("");
  const [busy, setBusy] = useState(false);
  const work = async (job) => { setBusy(true); try { await job(); } catch (e) { toast(e.message, "error"); } finally { setBusy(false); } };
  const show = async (path, next) => { setFolder(await api("/files/commvault/browse", { agent_id, component_id, path })); setTrail(next); };
  async function restore() {
    if (!await confirm({ title: `Restore ${chosen.length} item(s) into ${destination}?`, body: "Into that folder on the same client. Existing files are not overwritten. Another person must approve.", action: "Request restore", danger: true })) return;
    work(async () => toast((await api("/files/commvault/restore", { agent_id, component_id, paths: chosen, destination })).message, "success"));
  }
  return (
    <Section title="Backed-up files">
      {!folder ? <button className="btn" disabled={busy} onClick={() => work(() => show("", [""]))}>Browse backup</button> : (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-sm" disabled={busy || trail.length < 2} onClick={() => work(() => show(trail[trail.length - 2], trail.slice(0, -1)))}>Up</button>
            <code className="grow text-xs">{folder.path || "Top"}</code>
            <button className="btn btn-sm" disabled={busy} onClick={() => { setFolder(null); setChosen([]); }}>Close</button>
          </div>
          <div className="panel overflow-x-auto"><table className="table"><tbody>
            {folder.items.map((item) => (
              <tr key={item.location}>
                <td className="w-8"><input type="checkbox" aria-label={`Select ${item.name}`} checked={chosen.includes(item.location)} onChange={(e) => setChosen(e.target.checked ? [...chosen, item.location] : chosen.filter((p) => p !== item.location))} /></td>
                <td>{item.type === "Folder" ? <button className="link" disabled={busy} onClick={() => work(() => show(item.location, [...trail, item.location]))}>{item.name}</button> : item.name}</td>
                <td className="muted">{item.type}</td><td className="muted">{item.type === "File" && item.size != null ? size(item.size) : ""}</td>
              </tr>
            ))}
            {!folder.items.length && <tr><td className="muted">Empty.</td></tr>}
          </tbody></table></div>
          <div className="flex flex-wrap items-center gap-2">
            <input className="input !w-80" aria-label="Restore into folder" placeholder="Restore into folder, e.g. /restore/today" value={destination} onChange={(e) => setDestination(e.target.value)} />
            <button className="btn btn-sm" disabled={busy || !chosen.length || destination.trim().length < 2} onClick={restore}>Restore {chosen.length || ""}</button>
          </div>
        </div>
      )}
    </Section>
  );
}

/** Mount the point, look through it, and put chosen items back beside what is there. */
export function FileRestore({ asset, point }) {
  const { toast, confirm } = useUi();
  const [session, setSession] = useState(null);
  const [folder, setFolder] = useState(null);
  const [trail, setTrail] = useState([]);
  const [chosen, setChosen] = useState([]);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  if (!asset.agent_id || asset.source !== "veeam") return null;
  const work = async (job) => { setBusy(true); try { await job(); } catch (e) { toast(e.message, "error"); } finally { setBusy(false); } };
  const show = async (id, path, skip = 0) => setFolder(await api(`/files/${id}/browse`, { path, skip }));
  const open = () => work(async () => { const made = await api("/files", { agent_id: asset.agent_id, point_id: point.point_id, reason }); setSession(made); setTrail([""]); setChosen([]); await show(made.id, ""); });
  const enter = (path) => work(async () => { await show(session.id, path); setTrail([...trail, path]); });
  const up = () => work(async () => { await show(session.id, trail[trail.length - 2]); setTrail(trail.slice(0, -1)); });
  const close = () => work(async () => { await api(`/files/${session.id}`, undefined, "DELETE"); setSession(null); setFolder(null); });
  async function restore() {
    if (!await confirm({ title: `Restore ${chosen.length} item(s) to ${asset.name}?`, body: "They are put back in their original place. Existing files are kept, not overwritten. Another person must approve.", action: "Request restore", danger: true })) return;
    work(async () => { const reply = await api(`/files/${session.id}/restore`, { paths: chosen }); toast(reply.message, reply.confirmed ? "success" : "error"); });
  }
  const full = (item) => item.location || item.name;

  return (
    <Section title="Files">
      {!session ? (
        <div className="max-w-xl space-y-2">
          <p className="muted text-[13px]">Windows machines on a direct Veeam connection. Database and application items are restored with Veeam Explorers; Veeam's API cannot start those.</p>
          <input className="input" aria-label="Reason for opening the files" placeholder="Why you are looking at these files" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn" disabled={busy || reason.trim().length < 3} onClick={open}>Browse files</button>
        </div>
      ) : (
        <div className="space-y-2">
          {session.marked && <Notice>This point is marked by malware detection. You can look, but files are not restored from it.</Notice>}
          <p className="muted text-[13px]">Mounted from {when(point.created)}. It closes by itself after 30 minutes without activity. What you open is recorded.</p>
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-sm" disabled={busy || trail.length < 2} onClick={up}>Up</button>
            <code className="grow text-xs">{folder?.path || "Drives"}</code>
            <button className="btn btn-sm" disabled={busy || !chosen.length || session.marked} onClick={restore}>Restore {chosen.length || ""}</button>
            <button className="btn btn-sm" disabled={busy} onClick={close}>Close</button>
          </div>
          <div className="panel overflow-x-auto"><table className="table"><tbody>
            {folder?.items.map((item) => {
              const path = full(item);
              const opens = item.type === "Drive" || item.type === "Folder";
              return (
                <tr key={path}>
                  <td className="w-8"><input type="checkbox" aria-label={`Select ${item.name}`} disabled={item.type === "Drive"} checked={chosen.includes(path)} onChange={(e) => setChosen(e.target.checked ? [...chosen, path] : chosen.filter((p) => p !== path))} /></td>
                  <td>{opens ? <button className="link" disabled={busy} onClick={() => enter(path)}>{item.name}</button> : item.name}</td>
                  <td className="muted">{item.type}</td><td className="muted">{item.type === "File" ? size(item.size) : ""}</td><td className="muted">{item.modified ? when(item.modified) : ""}</td>
                </tr>
              );
            })}
            {!folder?.items.length && <tr><td className="muted">Empty.</td></tr>}
          </tbody></table></div>
          {folder?.total > folder?.items.length && <p className="muted text-xs">Showing {folder.items.length} of {folder.total}.</p>}
        </div>
      )}
    </Section>
  );
}
