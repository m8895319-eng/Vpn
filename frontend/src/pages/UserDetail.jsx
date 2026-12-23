import React, { useEffect, useState, useCallback } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { api, downloadFile, fmtDate, fmtAgo, fmtBytes } from '../api.js';
import { useToast } from '../App.jsx';

function DeviceModal({ device, onClose, onChanged }) {
  const [qr, setQr] = useState('');
  const [conf, setConf] = useState('');
  const [happQr, setHappQr] = useState('');
  const [happLink, setHappLink] = useState('');
  const [tab, setTab] = useState('qr');
  const [error, setError] = useState('');
  const toast = useToast();

  useEffect(() => {
    api(`/api/devices/${device.id}/qr`).then((d) => setQr(d.png_base64)).catch((e) => setError(e.message));
    api(`/api/devices/${device.id}/config`).then(setConf).catch(() => {});
    api(`/api/devices/${device.id}/vless-qr`)
      .then((d) => { setHappQr(d.png_base64); setHappLink(d.link); })
      .catch(() => {});
  }, [device.id]);

  const dl = async () => {
    try {
      await downloadFile(`/api/devices/${device.id}/config`, `device-${device.id}.conf`);
      toast('Config downloaded');
    } catch (e) { toast(e.message, 'err'); }
  };

  const copyHapp = async () => {
    if (!happLink) return;
    try {
      await navigator.clipboard.writeText(happLink);
      toast('Happ link copied — paste it in Happ with +');
    } catch (e) { toast(`Copy failed: ${e.message}`, 'err'); }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 560 }} onClick={(e) => e.stopPropagation()}>
        <button type="button" className="close" onClick={onClose}>×</button>
        <h2>{device.name}</h2>
        <p className="mono">{device.assigned_ip} · {device.platform} · added {fmtDate(device.created_at)}</p>
        <div className="row" style={{ marginTop: 8 }}>
          <button className={`btn sm ${tab === 'qr' ? 'primary' : ''}`} onClick={() => setTab('qr')}>QR code</button>
          <button className={`btn sm ${tab === 'conf' ? 'primary' : ''}`} onClick={() => setTab('conf')}>Config file</button>
          <button className={`btn sm ${tab === 'happ' ? 'primary' : ''}`} onClick={() => setTab('happ')}>Happ / VLESS</button>
          <button className="btn sm success" onClick={dl}>Download .conf</button>
          <button className="btn sm" onClick={copyHapp} disabled={!happLink}>Copy Happ link</button>
        </div>
        {error && <div className="error-box">{error}</div>}
        {tab === 'qr' && qr && <img className="qr-img" src={qr} alt="WireGuard config QR" />}
        {tab === 'qr' && qr && <p style={{ textAlign: 'center' }}>Scan with the WireGuard app (iOS / Android)</p>}
        {tab === 'conf' && <div className="conf-preview">{conf}</div>}
        {tab === 'happ' && happQr && <img className="qr-img" src={happQr} alt="Happ VLESS QR" />}
        {tab === 'happ' && happQr && <p style={{ textAlign: 'center' }}>Scan with Happ → + → QR, or use “Copy Happ link”</p>}
        {tab === 'happ' && happLink && <div className="conf-preview">{happLink}</div>}
      </div>
    </div>
  );
}

export default function UserDetail() {
  const { id } = useParams();
  const [user, setUser] = useState(null);
  const [showAdd, setShowAdd] = useState(false);
  const [devName, setDevName] = useState('');
  const [platform, setPlatform] = useState('generic');
  const [active, setActive] = useState(null);
  const [error, setError] = useState('');
  const toast = useToast();
  const navigate = useNavigate();

  const load = useCallback(() => {
    api(`/api/users/${id}`).then(setUser).catch((e) => toast(e.message, 'err'));
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const addDevice = async (e) => {
    e.preventDefault();
    setError('');
    try {
      await api(`/api/users/${id}/devices`, {
        method: 'POST', body: { name: devName.trim(), platform },
      });
      setShowAdd(false); setDevName('');
      toast('Device created — keys generated');
      load();
    } catch (err) { setError(err.message); }
  };

  const devAction = async (fn, msg) => {
    try { await fn(); toast(msg); load(); } catch (e) { toast(e.message, 'err'); }
  };

  const removeUser = async () => {
    if (!window.confirm('Delete this user and ALL their devices?')) return;
    try {
      await api(`/api/users/${id}`, { method: 'DELETE' });
      toast('User deleted');
      navigate('/users');
    } catch (e) { toast(e.message, 'err'); }
  };

  if (!user) return <div className="empty"><span className="spin" /></div>;

  return (
    <>
      <div className="page-head">
        <div>
          <Link to="/users" className="muted">← Users</Link>
          <h1 style={{ marginTop: 6 }}>{user.name}</h1>
          <p className="sub">
            created {fmtDate(user.created_at)} ·{' '}
            <span className={`badge ${user.status === 'active' ? 'ok' : 'err'}`}>
              <span className="dot" /> {user.status}
            </span>
          </p>
        </div>
        <div className="row">
          <button className="btn" onClick={() =>
            api(`/api/users/${id}`, { method: 'PATCH', body: { status: user.status === 'active' ? 'blocked' : 'active' } })
              .then(() => { toast(user.status === 'active' ? 'User blocked' : 'User activated'); load(); })
              .catch((e) => toast(e.message, 'err'))
          }>
            {user.status === 'active' ? 'Block user' : 'Unblock user'}
          </button>
          <button className="btn danger" onClick={removeUser}>Delete user</button>
        </div>
      </div>

      <div className="grid cols-3">
        <div className="card">
          <div className="label">Devices</div>
          <div className="value">{user.devices.length} / {user.device_limit}</div>
          <div className="hint">active devices allowed</div>
        </div>
        <div className="card">
          <div className="label">Email</div>
          <div className="value" style={{ fontSize: 16 }}>{user.email || '—'}</div>
          <div className="hint">{user.note || 'no note'}</div>
        </div>
        <div className="card">
          <div className="label">Access</div>
          <div className="value" style={{ fontSize: 16 }}>{user.status === 'active' ? 'Allowed' : 'Blocked'}</div>
          <div className="hint">blocking revokes all device tunnels</div>
        </div>
      </div>

      <div className="section page-head">
        <div>
          <h2>Devices</h2>
          <p className="sub">Every device has its own keypair, IP and config — keys are never reused</p>
        </div>
        <button className="btn primary" onClick={() => setShowAdd(true)}
                disabled={user.devices.length >= user.device_limit}>
          + Add device
        </button>
      </div>

      <div className="card table-wrap">
        {user.devices.length === 0 ? <div className="empty">No devices yet.</div> : (
          <table>
            <thead>
              <tr>
                <th>Device</th><th>IP</th><th>Status</th><th>Last handshake</th>
                <th>Traffic</th><th></th>
              </tr>
            </thead>
            <tbody>
              {user.devices.map((d) => (
                <tr key={d.id}>
                  <td><b>{d.name}</b><div className="muted" style={{ fontSize: 12 }}>{d.platform}</div></td>
                  <td className="mono">{d.assigned_ip}</td>
                  <td>
                    <span className={`badge ${d.status === 'active' ? 'ok' : 'err'}`}>
                      <span className="dot" /> {d.status}
                    </span>
                  </td>
                  <td className="muted">{fmtAgo(d.last_handshake)}</td>
                  <td className="muted">↓ {fmtBytes(d.rx_bytes)} · ↑ {fmtBytes(d.tx_bytes)}</td>
                  <td>
                    <div className="actions">
                      <button className="btn sm" onClick={() => setActive(d)}>Config / QR</button>
                      <button className="btn sm" onClick={() => devAction(
                        () => api(`/api/devices/${d.id}/regenerate`, { method: 'POST' }),
                        'Keys regenerated — old config is now invalid',
                      )}>New keys</button>
                      <button className="btn sm" onClick={() => devAction(
                        () => api(`/api/devices/${d.id}/${d.status === 'active' ? 'block' : 'unblock'}`, { method: 'POST' }),
                        d.status === 'active' ? 'Device blocked' : 'Device unblocked',
                      )}>{d.status === 'active' ? 'Block' : 'Unblock'}</button>
                      <button className="btn sm danger" onClick={() => {
                        if (!window.confirm(`Delete device “${d.name}”?`)) return;
                        devAction(() => api(`/api/devices/${d.id}`, { method: 'DELETE' }), 'Device deleted');
                      }}>Delete</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showAdd && (
        <div className="modal-backdrop" onClick={() => setShowAdd(false)}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={addDevice}>
            <button type="button" className="close" onClick={() => setShowAdd(false)}>×</button>
            <h2>Add device</h2>
            <p>A fresh keypair and IP address will be generated.</p>
            <label>Device name *</label>
            <input value={devName} onChange={(e) => setDevName(e.target.value)}
                   placeholder="Windows laptop" required autoFocus />
            <label>Platform</label>
            <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
              <option value="generic">Generic / other</option>
              <option value="windows">Windows</option>
              <option value="macos">macOS</option>
              <option value="linux">Linux</option>
              <option value="android">Android</option>
              <option value="ios">iOS</option>
            </select>
            {error && <div className="error-box">{error}</div>}
            <div className="footer">
              <button type="button" className="btn ghost" onClick={() => setShowAdd(false)}>Cancel</button>
              <button className="btn primary">Create device</button>
            </div>
          </form>
        </div>
      )}

      {active && <DeviceModal device={active} onClose={() => setActive(null)} onChanged={load} />}
    </>
  );
}
