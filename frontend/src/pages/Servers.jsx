import React, { useEffect, useState } from 'react';
import { api, fmtDate } from '../api.js';
import { useToast } from '../App.jsx';

const EMPTY = { name: '', host: '', port: 51820, country: '', city: '', is_primary: false };

export default function Servers() {
  const [servers, setServers] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState(null); // id or null
  const [show, setShow] = useState(false);
  const [error, setError] = useState('');
  const toast = useToast();

  const load = () => api('/api/servers').then(setServers).catch((e) => toast(e.message, 'err'));
  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  const openEdit = (s) => {
    setEditing(s.id);
    setForm({ name: s.name, host: s.host, port: s.port, country: s.country || '', city: s.city || '', is_primary: s.is_primary });
    setShow(true);
  };

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    const body = {
      name: form.name.trim(),
      host: form.host.trim(),
      port: Number(form.port) || 51820,
      country: form.country.trim() || null,
      city: form.city.trim() || null,
      is_primary: !!form.is_primary,
    };
    try {
      if (editing) await api(`/api/servers/${editing}`, { method: 'PATCH', body });
      else await api('/api/servers', { method: 'POST', body });
      setShow(false); setEditing(null); setForm(EMPTY);
      toast(editing ? 'Server updated' : 'Server registered');
      load();
    } catch (err) { setError(err.message); }
  };

  const remove = async (s) => {
    if (!window.confirm(`Remove server “${s.name}” from the list?`)) return;
    try { await api(`/api/servers/${s.id}`, { method: 'DELETE' }); toast('Server removed'); load(); }
    catch (e) { toast(e.message, 'err'); }
  };

  const statusBadge = (s) => {
    if (s.status === 'online') return <span className="badge ok"><span className="dot" /> online</span>;
    if (s.status === 'offline') return <span className="badge err"><span className="dot" /> offline</span>;
    if (s.status === 'error') return <span className="badge err"><span className="dot" /> error</span>;
    return <span className="badge warn"><span className="dot" /> registered</span>;
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Servers</h1>
          <p className="sub">VPN endpoints offered to clients — the primary node is used for generated configs</p>
        </div>
        <button className="btn primary" onClick={() => { setEditing(null); setForm(EMPTY); setShow(true); }}>
          + Add server
        </button>
      </div>

      <div className="grid cols-3">
        {!servers ? <div className="empty"><span className="spin" /></div> : servers.map((s) => (
          <div className="card" key={s.id}>
            <div className="row between">
              <h2 style={{ margin: 0 }}>{s.name}</h2>
              {s.is_primary && <span className="badge ok">primary</span>}
            </div>
            <p className="mono" style={{ margin: '8px 0' }}>{s.host}:{s.port}</p>
            <div className="row">
              {statusBadge(s)}
              {s.country && <span className="badge">🌍 {s.country}{s.city ? ` · ${s.city}` : ''}</span>}
            </div>
            <div className="hint" style={{ marginTop: 10 }}>
              {s.local
                ? <>peers connected: <b>{s.connected_peers ?? '—'}</b> / {s.peer_count ?? '—'}<br />interface {s.interface} · {s.server_ip}</>
                : 'remote node — status not probed from this panel'}
            </div>
            <div className="hint">added {fmtDate(s.created_at)}</div>
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn sm" onClick={() => openEdit(s)}>Edit</button>
              <button className="btn sm danger" onClick={() => remove(s)}>Remove</button>
            </div>
          </div>
        ))}
        {servers && servers.length === 0 && (
          <div className="card empty">No servers registered yet.</div>
        )}
      </div>

      {show && (
        <div className="modal-backdrop" onClick={() => setShow(false)}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
            <button type="button" className="close" onClick={() => setShow(false)}>×</button>
            <h2>{editing ? 'Edit server' : 'Add server'}</h2>
            <label>Name *</label>
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
                   placeholder="Frankfurt" required autoFocus />
            <label>Public host / IP *</label>
            <input value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })}
                   placeholder="de.vpn.example.com" required />
            <div className="form-row">
              <div>
                <label>WireGuard port</label>
                <input type="number" min="1" max="65535" value={form.port}
                       onChange={(e) => setForm({ ...form, port: e.target.value })} />
              </div>
              <div>
                <label>Country</label>
                <input value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })}
                       placeholder="DE" />
              </div>
            </div>
            <label>City</label>
            <input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })}
                   placeholder="Frankfurt" />
            <label style={{ display: 'flex', gap: 8, alignItems: 'center', textTransform: 'none' }}>
              <input type="checkbox" style={{ width: 'auto' }} checked={form.is_primary}
                     onChange={(e) => setForm({ ...form, is_primary: e.target.checked })} />
              Use as primary endpoint for generated configs
            </label>
            {error && <div className="error-box">{error}</div>}
            <div className="footer">
              <button type="button" className="btn ghost" onClick={() => setShow(false)}>Cancel</button>
              <button className="btn primary">{editing ? 'Save' : 'Add'}</button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
