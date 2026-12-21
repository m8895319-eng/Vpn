import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, fmtDate } from '../api.js';
import { useToast } from '../App.jsx';

export default function Users() {
  const [users, setUsers] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ name: '', email: '', device_limit: 3, device_name: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const toast = useToast();
  const navigate = useNavigate();

  const load = () => api('/api/users').then(setUsers).catch((e) => toast(e.message, 'err'));
  useEffect(() => { load(); }, []);

  const create = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try {
      const body = {
        name: form.name.trim(),
        email: form.email.trim() || null,
        device_limit: Number(form.device_limit) || 3,
        device_name: form.device_name.trim() || null,
      };
      const u = await api('/api/users', { method: 'POST', body });
      setShowCreate(false);
      setForm({ name: '', email: '', device_limit: 3, device_name: '' });
      toast(`User “${u.name}” created`);
      navigate(`/users/${u.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const setStatus = async (u, status) => {
    try {
      await api(`/api/users/${u.id}`, { method: 'PATCH', body: { status } });
      toast(`User ${status === 'blocked' ? 'blocked' : 'activated'}`);
      load();
    } catch (err) { toast(err.message, 'err'); }
  };

  const remove = async (u) => {
    if (!window.confirm(`Delete user “${u.name}” and ALL their devices/configs? This cannot be undone.`)) return;
    try {
      await api(`/api/users/${u.id}`, { method: 'DELETE' });
      toast('User deleted');
      load();
    } catch (err) { toast(err.message, 'err'); }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Users</h1>
          <p className="sub">Manage VPN clients, their devices and access</p>
        </div>
        <button className="btn primary" onClick={() => setShowCreate(true)}>+ Add user</button>
      </div>

      <div className="card table-wrap">
        {!users ? <div className="empty"><span className="spin" /></div>
         : users.length === 0 ? <div className="empty">No users yet — create your first one.</div>
         : (
          <table>
            <thead>
              <tr>
                <th>Name</th><th>Status</th><th>Devices</th><th>Created</th><th></th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>
                    <Link to={`/users/${u.id}`}><b>{u.name}</b></Link>
                    {u.email && <div className="muted" style={{ fontSize: 12 }}>{u.email}</div>}
                  </td>
                  <td>
                    <span className={`badge ${u.status === 'active' ? 'ok' : 'err'}`}>
                      <span className="dot" /> {u.status}
                    </span>
                  </td>
                  <td>{u.devices.length} / {u.device_limit}</td>
                  <td className="muted">{fmtDate(u.created_at)}</td>
                  <td>
                    <div className="actions">
                      <button className="btn sm" onClick={() => navigate(`/users/${u.id}`)}>Manage</button>
                      <button className="btn sm" onClick={() => setStatus(u, u.status === 'active' ? 'blocked' : 'active')}>
                        {u.status === 'active' ? 'Block' : 'Unblock'}
                      </button>
                      <button className="btn sm danger" onClick={() => remove(u)}>Delete</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && (
        <div className="modal-backdrop" onClick={() => setShowCreate(false)}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={create}>
            <button type="button" className="close" onClick={() => setShowCreate(false)}>×</button>
            <h2>New user</h2>
            <p>Create a VPN client account and optionally its first device.</p>
            <label>Name *</label>
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
                   placeholder="Alice" required autoFocus />
            <label>Email (optional)</label>
            <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })}
                   placeholder="alice@example.com" />
            <div className="form-row">
              <div>
                <label>Device limit</label>
                <input type="number" min="1" max="64" value={form.device_limit}
                       onChange={(e) => setForm({ ...form, device_limit: e.target.value })} />
              </div>
              <div>
                <label>First device name</label>
                <input value={form.device_name} onChange={(e) => setForm({ ...form, device_name: e.target.value })}
                       placeholder="iPhone 15" />
              </div>
            </div>
            {error && <div className="error-box">{error}</div>}
            <div className="footer">
              <button type="button" className="btn ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button className="btn primary" disabled={busy}>{busy ? 'Creating…' : 'Create'}</button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
