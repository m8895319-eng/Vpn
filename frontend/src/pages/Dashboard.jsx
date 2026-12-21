import React, { useEffect, useState } from 'react';
import { api, fmtBytes, fmtUptime } from '../api.js';

function Card({ label, value, hint, bar, barPct, barWarn }) {
  return (
    <div className="card">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {barPct != null && (
        <div className={`bar${barWarn ? ' warn' : ''}`}>
          <i style={{ width: `${Math.min(100, barPct)}%` }} />
        </div>
      )}
      {hint && <div className="hint">{hint}</div>}
      {bar}
    </div>
  );
}

export default function Dashboard() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    const load = () =>
      api('/api/dashboard')
        .then((d) => { if (alive) { setData(d); setError(''); } })
        .catch((e) => { if (alive) setError(e.message); });
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  if (error) return <div className="error-box">{error}</div>;
  if (!data) return <div className="empty"><span className="spin" /> Loading metrics…</div>;

  const { system: s, vpn: v } = data;
  const online = v.wg_up;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p className="sub">Live status of your VPN service — refreshes every 5 s</p>
        </div>
        <span className={`badge ${online ? 'ok' : 'err'}`}>
          <span className="dot" /> {online ? 'VPN ONLINE' : 'VPN OFFLINE'}
        </span>
      </div>

      <div className="grid cols-4">
        <Card label="Active users" value={v.active_users}
              hint={`${v.total_users} total registered`} />
        <Card label="Connected devices" value={`${v.connected_devices} / ${v.total_devices}`}
              hint={online ? `peers on ${v.interface}` : 'interface down'} />
        <Card label="VPN endpoint" value={`${v.endpoint || '—'}:${v.listen_port || '—'}`}
              hint={`${v.server_ip} · ${v.subnet}`} />
        <Card label="Uptime" value={fmtUptime(s.uptime_seconds)}
              hint={`host load ${s.load_avg.join(' / ')}`} />
      </div>

      <div className="grid cols-4" style={{ marginTop: 16 }}>
        <Card label="CPU usage" value={`${s.cpu_percent}%`}
              barPct={s.cpu_percent} hint={`${s.cpu_count} cores`} />
        <Card label="Memory" value={`${s.ram_used_percent}%`}
              barPct={s.ram_used_percent} barWarn={s.ram_used_percent > 85}
              hint={`${fmtBytes(s.ram_total - s.ram_available)} of ${fmtBytes(s.ram_total)} used`} />
        <Card label="Disk" value={`${s.disk_used_percent}%`}
              barPct={s.disk_used_percent} barWarn={s.disk_used_percent > 90}
              hint={`${fmtBytes(s.disk_free)} free`} />
        <Card label="DNS (pushed)" value={v.dns.split(',')[0].trim()}
              hint={v.dns} />
      </div>

      <div className="grid cols-2" style={{ marginTop: 16 }}>
        <div className="card">
          <h2>VPN traffic</h2>
          <div className="grid cols-2">
            <div>
              <div className="label">Received (all peers)</div>
              <div className="value">{fmtBytes(v.wg_rx_bytes)}</div>
            </div>
            <div>
              <div className="label">Sent (all peers)</div>
              <div className="value">{fmtBytes(v.wg_tx_bytes)}</div>
            </div>
          </div>
          <div className="hint" style={{ marginTop: 12 }}>
            Host NIC totals: ↓ {fmtBytes(s.iface_rx)} · ↑ {fmtBytes(s.iface_tx)}
          </div>
        </div>
        <div className="card">
          <h2>Server state</h2>
          <div className="table-wrap">
            <table>
              <tbody>
                <tr><td>Interface</td><td className="mono">{v.interface}</td></tr>
                <tr><td>Status</td>
                  <td><span className={`badge ${online ? 'ok' : 'err'}`}>
                    <span className="dot" /> {online ? 'listening' : 'down'}</span></td></tr>
                <tr><td>Listen port</td><td className="mono">{v.listen_port || '—'}</td></tr>
                <tr><td>Peers configured</td><td>{v.peer_count}</td></tr>
                <tr><td>Handshakes active</td><td>{v.connected_devices}</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}
