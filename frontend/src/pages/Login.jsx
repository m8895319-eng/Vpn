import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { login, getToken } from '../api.js';

export default function Login() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  if (getToken()) return null;

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      await login(username.trim(), password);
      navigate('/', { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="card login-card" onSubmit={submit}>
        <div className="brand"><span className="logo">W</span> WireGate VPN</div>
        <p style={{ textAlign: 'center', marginTop: 0 }}>Administrator control panel</p>
        <label>Username</label>
        <input value={username} onChange={(e) => setUsername(e.target.value)}
               autoComplete="username" required autoFocus />
        <label>Password</label>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
               autoComplete="current-password" required />
        {error && <div className="error-box">{error}</div>}
        <button className="btn primary" style={{ width: '100%', marginTop: 16 }} disabled={busy}>
          {busy ? <span className="spin" /> : 'Sign in'}
        </button>
      </form>
    </div>
  );
}
