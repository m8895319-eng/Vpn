import React, { useEffect, useState, createContext, useContext, useCallback } from 'react';
import { Routes, Route, NavLink, useNavigate, Navigate, useLocation } from 'react-router-dom';
import { getToken, setToken, api } from './api.js';
import Login from './pages/Login.jsx';
import Dashboard from './pages/Dashboard.jsx';
import Users from './pages/Users.jsx';
import UserDetail from './pages/UserDetail.jsx';
import Servers from './pages/Servers.jsx';
import Settings from './pages/Settings.jsx';

const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

function ToastHost({ children }) {
  const [toast, setToast] = useState(null);
  const push = useCallback((msg, kind = 'ok') => {
    setToast({ msg, kind });
    setTimeout(() => setToast(null), 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      {toast && <div className={`toast ${toast.kind}`}>{toast.msg}</div>}
    </ToastCtx.Provider>
  );
}

function Layout({ children }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [me, setMe] = useState(null);

  useEffect(() => {
    if (!getToken()) {
      navigate('/login', { replace: true });
      return;
    }
    api('/api/auth/me').then(setMe).catch(() => {});
  }, [navigate, location.pathname]);

  const logout = async () => {
    try { await api('/api/auth/logout', { method: 'POST' }); } catch {}
    setToken(null);
    navigate('/login');
  };

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <span className="logo">W</span> WireGate VPN
        </div>
        <NavLink to="/" end className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>📊 Dashboard</NavLink>
        <NavLink to="/users" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>👥 Users</NavLink>
        <NavLink to="/servers" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>🌐 Servers</NavLink>
        <NavLink to="/settings" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>⚙️ Settings</NavLink>
        <div className="spacer" />
        <div className="user">
          {me ? <>👤 {me.username}</> : '…'}<br />
          <a href="#logout" onClick={(e) => { e.preventDefault(); logout(); }}>Sign out</a>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}

export default function App() {
  return (
    <ToastHost>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<Layout><Dashboard /></Layout>} />
        <Route path="/users" element={<Layout><Users /></Layout>} />
        <Route path="/users/:id" element={<Layout><UserDetail /></Layout>} />
        <Route path="/servers" element={<Layout><Servers /></Layout>} />
        <Route path="/settings" element={<Layout><Settings /></Layout>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </ToastHost>
  );
}
