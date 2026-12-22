import React, { useEffect, useState } from 'react';
import { api, fmtDate, fmtBytes } from '../api.js';
import { useToast } from '../App.jsx';

export default function Settings() {
  const [settings, setSettings] = useState(null);
  const [form, setForm] = useState({});
  const [pw, setPw] = useState({ current_password: '', new_password: '' });
  const [backups, setBackups] = useState([]);
  const [audit, setAudit] = useState([]);
  const [msg, setMsg] = useState('');
  const [pwMsg, setPwMsg] = useState('');
  const toast = useToast();

  const load = async () => {
    try {
      const s = await api('/api/settings');
      setSettings(s);
      setForm({
        wg_port: s.wg_port,
        wg_dns: s.wg_dns,
        wg_mtu: s.wg_mtu,
        public_endpoint: s.public_endpoint || '',
        device_keepalive: s.device_keepalive,
      });
      setBackups(await api('/api/backups'));
      setAudit(await api('/api/audit?limit=30'));
    } catch (e) { toast(e.message, 'err'); }
  };
  useEffect(() => { load(); }, []);

  const save = async (e) => {
    e.preventDefault();
    setMsg('');
    try {
      const r = await api('/api/settings', {
        method: 'PUT',
        body: {
          wg_port: Number(form.wg_port),
          wg_dns: form.wg_dns,
          wg_mtu: Number(form.wg_mtu),
          public_endpoint: form.public_endpoint || null,
          device_keepalive: Number(form.device_keepalive),
        },
      });
      setMsg(r.ok
        ? `Saved. Applied live: ${r.applied.length ? r.applied.join(', ') : 'stored for next apply'}`
        : `Stored, but live apply failed: ${r.error}`);
      load();
    } catch (err) { setMsg(`Error: ${err.message}`); }
  };

  const changePw = async (e) => {
    e.preventDefault();
    setPwMsg('');
    try {
      await api('/api/auth/password', { method: 'POST', body: pw });
      setPwMsg('Password changed. All existing sessions were revoked — sign in again.');
      setPw({ current_password: '', new_password: '' });
    } catch (err) { setPwMsg(`Error: ${err.message}`); }
  };

  const doBackup = async () => {
    try {
      const r = await api('/api/backups', { method: 'POST' });
      toast(`Backup created: ${r.name}`);
      setBackups(await api('/api/backups'));
    } catch (e) { toast(e.message, 'err'); }
  };

  if (!settings) return <div className="empty"><span className="spin" /></div>;

  const subUrl = settings.happ_subscription_token
    ? `${window.location.origin}/api/subscription/${settings.happ_subscription_token}`
    : '';
  const copySub = async () => {
    if (!subUrl) return;
    try {
      await navigator.clipboard.writeText(subUrl);
      toast('Subscription URL copied — paste it in Happ → + → import');
    } catch (e) { toast(`Copy failed: ${e.message}`, 'err'); }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <p className="sub">DNS, ports, security and maintenance</p>
        </div>
      </div>

      <div className="grid cols-2">
        <form className="card" onSubmit={save}>
          <h2>VPN parameters</h2>
          <div className="form-row">
            <div>
              <label>WireGuard port</label>
              <input type="number" min="1" max="65535" value={form.wg_port ?? ''}
                     onChange={(e) => setForm({ ...form, wg_port: e.target.value })} />
            </div>
            <div>
              <label>MTU</label>
              <input type="number" min="576" max="9000" value={form.wg_mtu ?? ''}
                     onChange={(e) => setForm({ ...form, wg_mtu: e.target.value })} />
            </div>
          </div>
          <label>DNS servers (comma separated, pushed to clients)</label>
          <input value={form.wg_dns ?? ''} onChange={(e) => setForm({ ...form, wg_dns: e.target.value })}
                 placeholder="1.1.1.1, 9.9.9.9" />
          <label>Public endpoint (IP or DNS clients connect to)</label>
          <input value={form.public_endpoint ?? ''} onChange={(e) => setForm({ ...form, public_endpoint: e.target.value })}
                 placeholder="vpn.example.com" />
          <label>Client keepalive (seconds)</label>
          <input type="number" min="0" max="3600" value={form.device_keepalive ?? ''}
                 onChange={(e) => setForm({ ...form, device_keepalive: e.target.value })} />
          <div className="hint" style={{ marginTop: 10 }}>
            Interface <b>{settings.wg_interface}</b> · server IP <b>{settings.server_ip}</b> ·
            login limit {settings.login_rate_limit}/15min · API limit {settings.api_rate_limit}/min
          </div>
          {msg && <div className={msg.startsWith('Error') ? 'error-box' : 'ok-box'}>{msg}</div>}
          <div className="row" style={{ marginTop: 14 }}>
            <button className="btn primary">Save settings</button>
          </div>
        </form>

        <div className="grid" style={{ gap: 16 }}>
          <form className="card" onSubmit={changePw}>
            <h2>Admin password</h2>
            <label>Current password</label>
            <input type="password" value={pw.current_password} autoComplete="current-password"
                   onChange={(e) => setPw({ ...pw, current_password: e.target.value })} required />
            <label>New password (min 8 chars)</label>
            <input type="password" value={pw.new_password} autoComplete="new-password"
                   onChange={(e) => setPw({ ...pw, new_password: e.target.value })}
                   minLength={8} required />
            {pwMsg && <div className={pwMsg.startsWith('Error') ? 'error-box' : 'ok-box'}>{pwMsg}</div>}
            <div className="row" style={{ marginTop: 14 }}>
              <button className="btn">Change password</button>
            </div>
          </form>

          <div className="card">
            <div className="row between">
              <h2 style={{ margin: 0 }}>Happ subscription</h2>
              <button className="btn sm" onClick={copySub} disabled={!subUrl}>Copy URL</button>
            </div>
            <p className="hint">
              One <b>vless://</b> link per active device — paste into Happ → + → import.
              Regenerating keys or blocking a device updates it automatically.
            </p>
            <div className="conf-preview" style={{ marginTop: 8 }}>{subUrl || '—'}</div>
          </div>

          <div className="card">
            <div className="row between">
              <h2 style={{ margin: 0 }}>Backups</h2>
              <button className="btn sm success" onClick={doBackup}>Create backup</button>
            </div>
            <p className="hint">Database + WireGuard keys (encrypted archive, 0600)</p>
            <div className="table-wrap">
              <table>
                <tbody>
                  {backups.length === 0 && <tr><td className="muted">No backups yet</td></tr>}
                  {backups.slice(0, 5).map((b) => (
                    <tr key={b.name}>
                      <td className="mono">{b.name}</td>
                      <td className="muted">{fmtBytes(b.size)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      <div className="card section">
        <h2>Recent activity (audit log)</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th></tr>
            </thead>
            <tbody>
              {audit.map((a) => (
                <tr key={a.id}>
                  <td className="muted">{fmtDate(a.created_at)}</td>
                  <td>{a.actor}</td>
                  <td className="mono">{a.action}</td>
                  <td className="muted">{a.target || '—'}</td>
                </tr>
              ))}
              {audit.length === 0 && <tr><td colSpan="4" className="muted">Empty</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
